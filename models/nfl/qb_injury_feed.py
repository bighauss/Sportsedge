"""Capture free NFL availability sources prospectively. PAPER / 0u research."""
import argparse
import hashlib
import io
import json
from collections import defaultdict
from math import isfinite
from statistics import mean, median
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from score_walkforward_pit import create_private_output, private_evidence_path
from epa_ridge_pit import utc


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def capture(directory, season, week, phase="reg"):
    """Freeze each response independently. A failed source leaves a card note."""
    import nflreadpy as nfl

    if phase not in ("reg", "pre", "post") or not 1 <= week <= 22:
        raise ValueError("Invalid report week or phase")
    directory = private_evidence_path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    url = f"https://www.nfl.com/injuries/league/{season}/{phase}{week}"

    def official():
        with urlopen(url, timeout=20) as response:
            return response.read(), response.headers.get("Last-Modified")

    def parquet(loader):
        frame = loader(season)
        if frame.is_empty():
            raise ValueError("Empty nflverse release")
        buffer = io.BytesIO()
        frame.write_parquet(buffer)
        return buffer.getvalue(), None

    def completed_games(year):
        import polars as pl
        plays = nfl.load_pbp(year)
        return plays.filter(pl.col("game_seconds_remaining").eq(0) & pl.col("desc").str.to_uppercase().str.contains(r"^END (OF )?GAME[.]?$")).select("game_id").unique()

    sources = {"depth": nfl.load_depth_charts, "rosters": nfl.load_rosters,
               "injuries": nfl.load_injuries, "stats": nfl.load_player_stats,
               "completed": completed_games, "schedule": nfl.load_schedules, "teams": lambda _: nfl.load_teams()}
    manifest = {"season": season, "week": week, "phase": phase, "url": url,
                "sources": {}, "notes": []}
    for name in [*sources, "official"]:
        try:
            payload, modified = official() if name == "official" else parquet(sources[name])
            retrieved = now()
            path = name + (".html" if name == "official" else ".parquet")
            create_private_output(directory / path, payload)
            manifest["sources"][name] = {
                "path": path, "retrieved_at": retrieved, "http_last_modified": modified,
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        except Exception as exc:
            manifest["notes"].append(f"{name} unavailable ({type(exc).__name__})")
    create_private_output(directory / "manifest.json", json.dumps(manifest, indent=2).encode())
    return manifest


def read_source(directory, receipt, cutoff):
    """Never admit data newly downloaded after a historical forecast."""
    if utc(receipt["retrieved_at"]) > utc(cutoff):
        raise ValueError("Capture after forecast")
    payload = (Path(directory) / receipt["path"]).read_bytes()
    if hashlib.sha256(payload).hexdigest() != receipt["sha256"]:
        raise ValueError("Capture hash mismatch")
    return payload


def official_status(payload, nickname):
    from bs4 import BeautifulSoup

    page = BeautifulSoup(payload, "html.parser")
    for table in page.find_all("table"):
        title = table.find_previous(class_="d3-o-section-sub-title")
        if not title or title.get_text(strip=True) != nickname:
            continue
        headers = [cell.get_text(strip=True) for cell in table.select("thead th")]
        player, status = headers.index("Player"), headers.index("Game Status")
        result = {}
        for row in table.select("tbody tr"):
            cells = [c.get_text(strip=True) for c in row.find_all("td")]
            name = cells[player].casefold()
            if name in result:
                raise ValueError("Ambiguous official player name")
            result[name] = cells[status].upper()
        if result:
            return result
    raise ValueError("Official report missing team")


def qb_value(stats, team, starter, replacement, finals, cutoff):
    """EPA per pass play times observed team volume; prior = one typical QB game.

    finals maps game ID to the verified final timestamp. Caller has already
    verified that the stats snapshot itself was observed before cutoff.
    """
    games, players = defaultdict(int), defaultdict(lambda: [0, 0.0])
    counts, seen = [], set()
    for row in stats.iter_rows(named=True):
        game, player = row["game_id"], row["player_id"]
        if game not in finals or utc(finals[game]) >= utc(cutoff) or row["position"] != "QB":
            continue
        key = (game, player)
        if key in seen:
            raise ValueError("Duplicate QB game")
        seen.add(key)
        plays = row["attempts"] + row["sacks_suffered"]
        epa = row["passing_epa"]
        if plays <= 0 or epa is None or not isfinite(epa):
            continue
        counts.append(plays)
        players[player][0] += plays
        players[player][1] += epa
        if row["team"] == team:
            games[game] += plays
    if not games or not counts:
        return None
    prior = sum(value[1] for value in players.values()) / sum(counts)
    strength = median(counts)

    def rate(player):
        n, epa = players[player]
        return (epa + strength * prior) / (n + strength)

    return {"replacement_minus_starter_points": (rate(replacement) - rate(starter)) * mean(games.values()),
            "starter_plays": players[starter][0], "replacement_plays": players[replacement][0],
            "prior_plays": strength, "team_plays_per_game": mean(games.values())}


def team_feed(directory, *, team, nickname, cutoff, kickoff, season, week, phase="reg", finals=None):
    """Current dated depth-chart schema. Unknown sources leave explicit notes."""
    import polars as pl

    if utc(cutoff) >= utc(kickoff):
        raise ValueError("Forecast must precede kickoff")
    directory = private_evidence_path(directory)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if (manifest["season"], manifest["week"], manifest["phase"]) != (season, week, phase):
        raise ValueError("Wrong report period")
    notes = list(manifest["notes"])
    data = {}
    for name, receipt in manifest["sources"].items():
        try:
            raw = read_source(directory, receipt, cutoff)
            data[name] = (official_status(raw, nickname) if name == "official"
                          else pl.read_parquet(io.BytesIO(raw)))
        except Exception as exc:
            notes.append(f"{name} excluded ({type(exc).__name__})")
    if "teams" in data:
        nicknames = set(data["teams"].filter(pl.col("team_abbr") == team)["team_nick"])
    else:
        nicknames = set()
    if nickname not in nicknames and "official" in data:
        del data["official"]
        notes.append("Official nickname missing or mismatched")
    if "schedule" in data:
        schedule = data["schedule"]
        events = schedule.filter((pl.col("season") == season) & (pl.col("week") == week)
                    & (pl.col("game_type") == phase.upper())
                    & ((pl.col("home_team") == team) | (pl.col("away_team") == team)))
        if events.height != 1:
            raise ValueError("Event identity missing or ambiguous")
        event = events.to_dicts()[0]
        scheduled = datetime.fromisoformat(f"{event['gameday']}T{event['gametime']}").replace(
            tzinfo=ZoneInfo("America/New_York"))
        if scheduled != utc(kickoff):
            raise ValueError("Kickoff mismatch")
        if finals is None and "completed" in data:
            # A completed score present in a pregame snapshot proves finality by
            # observation time, without inventing an exact final-whistle time.
            seen = max(manifest["sources"][k]["retrieved_at"] for k in ("completed", "schedule"))
            completed = set(data["completed"]["game_id"])
            finals = {g["game_id"]: seen for g in schedule.iter_rows(named=True)
                      if g["home_score"] is not None and g["away_score"] is not None
                      and g["game_id"] in completed and g["game_id"] != event["game_id"]}
    result = {"team": team, "asof_utc": cutoff, "expected_qb": None, "players": [],
              "notes": notes, "non_qb_points": 0, "status": "PAPER / 0u",
              "sources": {k: manifest["sources"][k] for k in data}}
    if not {"depth", "rosters", "schedule"} <= data.keys():
        notes.append("Depth, roster or verified schedule unavailable")
        return result
    depth = data["depth"]
    if not {"dt", "pos_abb", "pos_rank", "gsis_id"} <= set(depth.columns):
        notes.append("Dated depth chart unavailable")
        return result
    depth = depth.filter(pl.col("team") == team)
    eligible = [stamp for stamp in depth["dt"].drop_nulls().unique() if utc(stamp) <= utc(cutoff)]
    if not eligible:
        notes.append("No pregame depth chart")
        return result
    stamp = max(eligible, key=utc)
    roster = set(data["rosters"].filter(pl.col("team") == team)["gsis_id"].drop_nulls())
    statuses = {}
    if "injuries" in data:
        reports = data["injuries"].filter((pl.col("team") == team) & (pl.col("week") == week)
                    & (pl.col("season") == season) & (pl.col("game_type") == phase.upper()))
        for r in reports.iter_rows(named=True):
            statuses.setdefault(r["gsis_id"], set()).add((r["report_status"] or "").upper())
    positions = {"QB", "WR", "RB", "LCB", "RCB", "LDE", "RDE", "LT", "RT", "C", "LG", "RG"}
    for row in depth.filter(pl.col("dt") == stamp).iter_rows(named=True):
        pid, pos, rank = row["gsis_id"], row["pos_abb"], row["pos_rank"]
        if pos not in positions or (pos != "QB" and rank != 1):
            continue
        status = set(statuses.get(pid, ()))
        official = data.get("official", {}).get(row["player_name"].casefold())
        if official is not None:
            status.add(official)
        conflict = len(status) > 1
        if conflict:
            notes.append(f"Conflicting injury status for {pid}")
        verified = bool(pid and pid in roster)
        result["players"].append({"player_id": pid, "position": pos, "rank": rank,
            "status": "CONFLICT" if conflict else next(iter(status), "") or "UNREPORTED",
            "roster_match": verified, "depth_source_utc": stamp})
    qbs = sorted((p for p in result["players"] if p["position"] == "QB"),
                 key=lambda p: p["rank"])
    for qb in qbs:
        if qb["status"] == "OUT":
            continue
        if (qb["roster_match"] and qb["status"] not in ("CONFLICT", "DOUBTFUL")
                and sum(p["rank"] == qb["rank"] for p in qbs) == 1):
            result["expected_qb"] = qb["player_id"]
        break
    if result["expected_qb"] is None:
        notes.append("Expected QB unresolved")
    result["qb_scenario"] = None
    if (len(qbs) >= 2 and qbs[0]["rank"] == 1 and qbs[1]["rank"] == 2
            and sum(q["rank"] == 2 for q in qbs) == 1 and all(q["roster_match"] for q in qbs[:2])
            and qbs[0]["player_id"] != qbs[1]["player_id"] and "stats" in data and finals):
        result["qb_scenario"] = qb_value(data["stats"], team, qbs[0]["player_id"],
                                         qbs[1]["player_id"], finals, cutoff)
    if result["qb_scenario"] is None:
        notes.append("QB value unavailable")
    return result


def optional_team_feed(directory, **event):
    """RUN IT boundary: return a zero adjustment and reason on any feed failure."""
    try:
        return team_feed(directory, **event)
    except Exception as exc:
        return {"status": "PAPER / 0u", "expected_qb": None, "qb_scenario": None,
                "players": [], "non_qb_points": 0, "notes": [f"Injury feed unavailable ({exc})"]}


def freeze_week(directory, cutoff):
    """Persist all upcoming scheduled teams and their degradation notes at one cutoff."""
    import polars as pl
    directory = private_evidence_path(directory)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    def frame(name):
        return pl.read_parquet(io.BytesIO(read_source(directory, manifest["sources"][name], cutoff)))

    teams = dict(frame("teams").select("team_abbr", "team_nick").iter_rows())
    schedule = frame("schedule").filter((pl.col("week") == manifest["week"]) &
                                        (pl.col("game_type") == manifest["phase"].upper()))
    rows = []
    for event in schedule.iter_rows(named=True):
        start = datetime.fromisoformat(f"{event['gameday']}T{event['gametime']}").replace(
            tzinfo=ZoneInfo("America/New_York"))
        if start <= utc(cutoff):
            continue
        for team in (event["home_team"], event["away_team"]):
            forecast = optional_team_feed(directory, team=team, nickname=teams.get(team),
                kickoff=start.isoformat(), cutoff=cutoff, season=manifest["season"],
                week=manifest["week"], phase=manifest["phase"])
            rows.append(dict(forecast, game_id=event["game_id"], team=team,
                             kickoff_utc=start.astimezone(timezone.utc).isoformat()))
    create_private_output(directory / "pregame.json", json.dumps(rows, allow_nan=False).encode())
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    parser.add_argument("season", type=int)
    parser.add_argument("week", type=int)
    parser.add_argument("--phase", choices=("reg", "pre", "post"), default="reg")
    args = parser.parse_args()
    manifest = capture(**vars(args))
    print(json.dumps(manifest, indent=2))
    try:
        print(f"Frozen upcoming team forecasts: {len(freeze_week(args.directory, now()))}")
    except Exception as exc:
        print(f"Weekly freeze unavailable ({exc})")
