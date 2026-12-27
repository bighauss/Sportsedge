"""Capture free NFL availability sources prospectively. PAPER / 0u research.

Run from anywhere: the module adds its own directory to sys.path so its sibling
imports (score_walkforward_pit, epa_ridge_pit) resolve.
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from math import isfinite
from statistics import mean, median
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_walkforward_pit import create_private_output, private_evidence_path  # noqa: E402
from epa_ridge_pit import utc  # noqa: E402

# Starters tracked (rank 1 only, except QB where rank 1 and 2 both matter).
# nflverse pos_abb values vary by team scheme; edge rushers in 3-4 fronts are OLB.
POSITION_GROUPS = {
    "QB": {"QB"},
    "OL": {"LT", "LG", "C", "RG", "RT"},
    "WR": {"WR", "LWR", "RWR", "SWR"},
    "TE": {"TE"},
    "RB": {"RB"},
    "EDGE": {"LDE", "RDE", "DE", "LOLB", "ROLB", "OLB", "EDGE"},
    "LB": {"ILB", "MLB", "LILB", "RILB", "WLB", "SLB", "LB"},
    "CB": {"LCB", "RCB", "CB"},
    "SLOT_CB": {"NB", "NCB", "SCB", "NICKEL"},
    "S": {"SS", "FS", "S"},
}
POSITIONS = set().union(*POSITION_GROUPS.values())
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def game_types(phase):
    """nflverse game_type values of a report phase. Playoff rows carry the round, not POST."""
    return ["POST", "WC", "DIV", "CON", "SB"] if phase == "post" else [phase.upper()]


def position_group(pos):
    for group, members in POSITION_GROUPS.items():
        if pos in members:
            return group
    return None


def normalize_name(name):
    """'D.J. Moore Jr.' -> 'dj moore'. Accents, punctuation and suffixes dropped."""
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z ]", "", text.casefold().replace("-", " ")).split()
    while words and words[-1] in SUFFIXES:
        words.pop()
    return " ".join(words)


def match_official(players, official):
    """Attach official game status to depth-chart players by normalized name.

    players: list of dicts with player_id and player_name. official: {raw name: status}.
    Returns ({player_id: status}, unmatched_official_names, ambiguous_names). Nothing is
    dropped silently: every official name ends up matched, unmatched or ambiguous."""
    by_norm = defaultdict(list)
    for p in players:
        by_norm[normalize_name(p.get("player_name"))].append(p["player_id"])
    matched, unmatched, ambiguous = {}, [], []
    for raw, status in official.items():
        ids = by_norm.get(normalize_name(raw), [])
        if len(ids) == 1:
            matched[ids[0]] = status
        elif ids:
            ambiguous.append(raw)
        else:
            unmatched.append(raw)
    return matched, sorted(unmatched), sorted(ambiguous)


def resolve_qb(qbs):
    """Pick the expected starter from depth-ranked QBs with statuses.

    Returns (expected_id, starter_id, replacement_id, flag). starter/replacement are
    the pair to price as a scenario. OUT rank-1 -> rank-2 expected. DOUBTFUL rank-1
    -> rank-2 expected with flag STARTER_DOUBTFUL (both kept for the scenario).
    QUESTIONABLE starter, CONFLICT, unrostered or duplicate ranks -> unresolved.
    Only UNREPORTED (no designation) is clear for a replacement."""
    qbs = sorted(qbs, key=lambda p: p["rank"])
    if len(qbs) < 1:
        return None, None, None, "NO_QB_ON_DEPTH"
    ranks = [q["rank"] for q in qbs]
    if len(set(ranks[:2])) < min(2, len(ranks)):
        return None, None, None, "DUPLICATE_QB_RANK"
    top = qbs[0]
    nxt = qbs[1] if len(qbs) > 1 else None
    if any(q["status"] == "CONFLICT" for q in qbs[:2]):
        return None, None, None, "QB_STATUS_CONFLICT"
    if not top["roster_match"]:
        return None, None, None, "QB1_NOT_ON_ROSTER"
    pair = (top["player_id"], nxt["player_id"]) if nxt and nxt["roster_match"] else (top["player_id"], None)
    if top["status"] == "QUESTIONABLE":
        return None, pair[0], pair[1], "QB1_QUESTIONABLE"
    if top["status"] in ("OUT", "DOUBTFUL"):
        if not nxt or not nxt["roster_match"] or nxt["status"] != "UNREPORTED":
            return None, pair[0], pair[1], "QB1_" + top["status"] + "_NO_BACKUP"
        flag = "STARTER_OUT" if top["status"] == "OUT" else "STARTER_DOUBTFUL"
        return nxt["player_id"], pair[0], pair[1], flag
    return top["player_id"], pair[0], pair[1], "STARTER_EXPECTED"


def injured_qbs_off_depth(reports, depth_ids):
    """QBs with an OUT/DOUBTFUL/QUESTIONABLE report who are absent from the depth rows.

    A depth chart that has already dropped an injured starter makes the backup look
    like a healthy rank-1 starter; the resolver cannot see that, so the caller holds."""
    hurt = {"OUT", "DOUBTFUL", "QUESTIONABLE"}
    return sorted({r["gsis_id"] for r in reports
                   if r.get("gsis_id") and r.get("position") == "QB"
                   and (r.get("report_status") or "").upper() in hurt
                   and r["gsis_id"] not in depth_ids})


def to_runner_adjustments(feed, game, side, *, baseline_qb_id=None):
    """Convert a resolved QB scenario only when the base projection is starter-anchored.

    The existing EPA estimate is descriptive research. Both QBs must satisfy the
    existing 150-dropback QB research threshold; no unknown baseline or backup-
    anchored forecast can receive a second adjustment. Receipt shape does not
    authenticate original source bytes. No non-QB adjustment is invented.
    """
    out, notes = [], []
    scen = feed.get("qb_scenario")
    flag = feed.get("qb_flag")
    if flag in ("STARTER_OUT", "STARTER_DOUBTFUL"):
        reason = None
        if not isinstance(scen, dict):
            reason = "QB value unavailable"
        else:
            try:
                qbs = [p for p in feed["players"] if p["position"] == "QB"]
                expected, starter, replacement, resolved_flag = resolve_qb(qbs)
                if (not expected or resolved_flag != flag or expected != feed["expected_qb"]
                        or expected != replacement or starter == replacement):
                    reason = "QB_RESOLVER_MISMATCH"
                elif baseline_qb_id != starter:
                    reason = "QB_BASELINE_NOT_STARTER_ANCHORED"
                elif (side not in ("home", "away") or len(game.split("@")) != 2
                      or game.split("@")[0 if side == "away" else 1] != feed["team"]
                      or scen["team"] != feed["team"] or scen["starter_id"] != starter
                      or scen["replacement_id"] != replacement
                      or utc(scen["asof_utc"]) != utc(feed["asof_utc"])):
                    reason = "QB_SCENARIO_IDENTITY_MISMATCH"
                elif any(type(scen[k]) is not int or scen[k] < 150
                         for k in ("starter_plays", "replacement_plays")):
                    reason = "QB_SAMPLE_INSUFFICIENT"
                else:
                    sources = feed["sources"]
                    if (not {"stats", "completed", "schedule", "depth", "rosters"} <= sources.keys()
                            or not {"official", "injuries"} & sources.keys()
                            or any(not re.fullmatch("[0-9a-f]{64}", r["sha256"])
                                   or utc(r["retrieved_at"]) > utc(feed["asof_utc"])
                                   for r in sources.values())):
                        reason = "QB_SOURCE_RECEIPT_INVALID"
                    else:
                        pts = scen["replacement_minus_starter_points"]
                        if type(pts) not in (int, float) or not isfinite(pts) or abs(pts) > 21:
                            reason = "QB_DELTA_INVALID"
                        else:
                            out.append({"game": game, "side": side, "points": round(pts, 3),
                                        "source": "qb_injury_feed",
                                        "reason": f"{flag}: backup {expected}"})
            except (KeyError, TypeError, ValueError, AttributeError):
                reason = "QB_SCENARIO_INVALID"
        if reason:
            notes.append(f"{game} {side}: {flag}: {reason}; no adjustment emitted")
    notes.append(f"{game} {side}: non-QB adjustment 0 (unvalidated)")
    return out, notes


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
            name = cells[player]
            if name in result:
                raise ValueError("Ambiguous official player name")
            result[name] = cells[status].upper()
        if result:
            return result
    raise ValueError("Official report missing team")


def qb_value(stats, team, starter, replacement, finals, cutoff):
    """EPA per pass play times observed team volume; prior = one typical QB game.

    A QB's EPA is pooled across every team he played for (a traded QB keeps his
    history); only the team-volume multiplier uses this team's games.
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
            "prior_plays": strength, "team_plays_per_game": mean(games.values()),
            "starter_id": starter, "replacement_id": replacement, "team": team, "asof_utc": cutoff}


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
                    & pl.col("game_type").is_in(game_types(phase))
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
    result = {"team": team, "asof_utc": cutoff, "expected_qb": None, "qb_flag": None, "players": [],
              "notes": notes, "non_qb_points": 0, "status": "PAPER / 0u",
              "unmatched_official": [], "ambiguous_official": [],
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
    statuses, reports = {}, None
    if "injuries" in data:
        reports = data["injuries"].filter((pl.col("team") == team) & (pl.col("week") == week)
                    & (pl.col("season") == season) & pl.col("game_type").is_in(game_types(phase)))
        for r in reports.iter_rows(named=True):
            statuses.setdefault(r["gsis_id"], set()).add((r["report_status"] or "").upper())
    rows = [r for r in depth.filter(pl.col("dt") == stamp).iter_rows(named=True)
            if r["pos_abb"] in POSITIONS and (r["pos_abb"] == "QB" or r["pos_rank"] == 1)]
    official, unmatched, ambiguous = match_official(
        [{"player_id": r["gsis_id"], "player_name": r.get("player_name")} for r in rows],
        data.get("official", {}))
    result["unmatched_official"], result["ambiguous_official"] = unmatched, ambiguous
    if unmatched:
        notes.append(f"{len(unmatched)} official names not on tracked depth rows")
    if ambiguous:
        notes.append(f"{len(ambiguous)} ambiguous official names (not applied)")
    for row in rows:
        pid, pos, rank = row["gsis_id"], row["pos_abb"], row["pos_rank"]
        status = set(statuses.get(pid, ()))
        if pid in official:
            status.add(official[pid])
        conflict = len(status) > 1
        if conflict:
            notes.append(f"Conflicting injury status for {pid}")
        result["players"].append({"player_id": pid, "position": pos, "group": position_group(pos),
            "rank": rank, "status": "CONFLICT" if conflict else next(iter(status), "") or "UNREPORTED",
            "roster_match": bool(pid and pid in roster), "depth_source_utc": stamp})
    qbs = [p for p in result["players"] if p["position"] == "QB"]
    expected, starter, replacement, flag = resolve_qb(qbs)
    off_depth = ([] if reports is None or "position" not in reports.columns else
                 injured_qbs_off_depth(reports.iter_rows(named=True), {q["player_id"] for q in qbs}))
    if off_depth and flag == "STARTER_EXPECTED":
        notes.append(f"Injured QB not on depth chart: {', '.join(off_depth)}")
        expected, flag = None, "INJURED_QB_OFF_DEPTH"
    result["expected_qb"], result["qb_flag"] = expected, flag
    if expected is None:
        notes.append(f"Expected QB unresolved ({flag})")
    result["qb_scenario"] = None
    if starter and replacement and starter != replacement and "stats" in data and finals:
        result["qb_scenario"] = qb_value(data["stats"], team, starter, replacement, finals, cutoff)
    if result["qb_scenario"] is None:
        notes.append("QB value unavailable")
    return result


def optional_team_feed(directory, **event):
    """RUN IT boundary: return a zero adjustment and reason on any feed failure."""
    try:
        return team_feed(directory, **event)
    except Exception as exc:
        return {"status": "PAPER / 0u", "expected_qb": None, "qb_flag": None, "qb_scenario": None,
                "players": [], "non_qb_points": 0, "notes": [f"Injury feed unavailable ({exc})"]}


def freeze_week(directory, cutoff):
    """Persist all upcoming scheduled teams, their degradation notes and the
    runit_nfl adjustment rows at one cutoff."""
    import polars as pl
    directory = private_evidence_path(directory)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    def frame(name):
        return pl.read_parquet(io.BytesIO(read_source(directory, manifest["sources"][name], cutoff)))

    teams = dict(frame("teams").select("team_abbr", "team_nick").iter_rows())
    schedule = frame("schedule").filter((pl.col("week") == manifest["week"]) &
                                        pl.col("game_type").is_in(game_types(manifest["phase"])))
    rows, adjustments = [], []
    for event in schedule.iter_rows(named=True):
        start = datetime.fromisoformat(f"{event['gameday']}T{event['gametime']}").replace(
            tzinfo=ZoneInfo("America/New_York"))
        if start <= utc(cutoff):
            continue
        game = f"{event['away_team']}@{event['home_team']}"
        for side, team in (("home", event["home_team"]), ("away", event["away_team"])):
            forecast = optional_team_feed(directory, team=team, nickname=teams.get(team),
                kickoff=start.isoformat(), cutoff=cutoff, season=manifest["season"],
                week=manifest["week"], phase=manifest["phase"])
            adj, adj_notes = to_runner_adjustments(forecast, game, side)
            adjustments.extend(adj)
            rows.append(dict(forecast, game_id=event["game_id"], team=team, game=game, side=side,
                             adjustment_notes=adj_notes,
                             kickoff_utc=start.astimezone(timezone.utc).isoformat()))
    create_private_output(directory / "pregame.json", json.dumps(rows, allow_nan=False).encode())
    create_private_output(directory / "adjustments.json", json.dumps(adjustments, allow_nan=False).encode())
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
