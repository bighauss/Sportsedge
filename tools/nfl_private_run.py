"""One private, audit-only NFL run; no public queue, wagers, or model promotion.

Consumes an exact fixture and digest-bound quote/inactive inputs. Runs the
existing R2, D2 and U1 paths without averaging them. JSON output is private.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from models.nfl import runit_nfl as R2
from research.nfl_drive_sim import d2_board as D2
from research.nfl_usage_props import cli as U1, opportunity_roster as roster, private_pairs
from research.nfl_warehouse import warehouse as W

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import nfl_private_inactive_fixture as inactive
from tools import nfl_private_game_pairs as game_pairs

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 8_000_000


def digest(raw):
    return sha256(raw).hexdigest()


def strict_json(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError("DUPLICATE_JSON_KEY")
            out[k] = v
        return out

    def invalid(_value):
        raise ValueError("NONFINITE_JSON")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def private_path(path):
    real = path.resolve()
    if (path.is_symlink() or real == ROOT or ROOT in real.parents or
            any((p / ".git").is_file() or (p / ".git" / "HEAD").is_file() for p in (real, *real.parents))):
        raise ValueError("PATH_NOT_PRIVATE")
    return real


def artifact(root, receipt):
    name = receipt["file"]
    if not isinstance(name, str) or name in ("", ".", "..") or Path(name).name != name:
        raise ValueError("MANIFEST_FILE_NAME")
    f = private_path(root / name)
    if not f.is_file() or not 0 < f.stat().st_size <= MAX_BYTES:
        raise ValueError("MANIFEST_FILE_MISSING_OR_LARGE")
    raw = f.read_bytes()
    if digest(raw) != receipt["sha256"]:
        raise ValueError("MANIFEST_FILE_HASH")
    return raw


def preflight(wh, request, now):
    if request.get("schema") != "nfl-private-research-run-v1":
        raise ValueError("MANIFEST_SCHEMA")
    model_freeze = W._utc(request["model_freeze_utc"])
    quote_seen = W._utc(request["quote"]["observed_utc"])
    off_seen = W._utc(request["inactives"]["observed_utc"])
    if not model_freeze <= quote_seen <= now or not off_seen <= now:
        raise ValueError("MANIFEST_OBSERVATION_CLOCK")
    if now - quote_seen > timedelta(minutes=90):
        raise ValueError("PUBLIC_QUOTE_STALE")
    sc = W.as_of(wh, "schedules", request["model_freeze_utc"])
    if sc is None or sc[0]["url"] != W.catalog([])["schedules"]:
        raise ValueError("PRE_FREEZE_SCHEDULE_MISSING")
    receipt, raw = sc
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            if r["game_id"] == request["game_id"] and r["game_type"] == "REG"]
    if len(rows) != 1:
        raise ValueError("EXACT_FIXTURE_REQUIRED")
    game = rows[0]
    kickoff = datetime.fromisoformat(f"{game['gameday']}T{game['gametime']}").replace(
        tzinfo=ZoneInfo("America/New_York"))
    if not model_freeze < kickoff or now >= kickoff:
        raise ValueError("FIXTURE_ALREADY_STARTED")
    # R2's existing fit takes a UTC-date prefix. Do not let a fixture cross
    # its training-day boundary in this adapter until that path is versioned.
    if model_freeze.date().isoformat() != game["gameday"]:
        raise ValueError("MODEL_FREEZE_NOT_FIXTURE_CALENDAR_DATE")
    return game, kickoff, receipt, raw


def paired_receipt_clock(receipt, freeze_utc, now, code):
    try:
        seen = W._utc(receipt["observed_utc"])
        valid = W._utc(freeze_utc) <= seen <= now and now - seen <= timedelta(minutes=90)
    except (KeyError, TypeError, AttributeError, ValueError):
        valid = False
    if not valid:
        raise ValueError(code)


def model_source_receipts(wh, freeze_utc, season):
    """Record hashes selected by the same as-of lookup D2 and U1 use."""
    freeze = W._utc(freeze_utc)
    keys = {"schedules"} | {f"{name}_{year}" for year in range(2019, season + 1)
                           for name in ("pbp", "stats_player_week", "snap_counts", "rosters_weekly")}
    selected = {}
    for row in W.receipts(wh):
        key = row["table"]
        if key not in keys or W._utc(row["observed_utc"]) >= freeze:
            continue
        if key not in selected or W._utc(selected[key]["observed_utc"]) < W._utc(row["observed_utc"]):
            selected[key] = {k: row[k] for k in ("observed_utc", "sha256", "url")}
    return selected


def d2_game_prob(draws, row):
    name = row["market"]
    period = "1H" if name.startswith("1H ") else "FG"
    name = name.removeprefix("1H ")
    f = {"Spread": ("spread", "cover", "push"), "Total": ("total", "over", "push"),
         "Moneyline": ("moneyline", "win", "tie"), "ML": ("moneyline", "win", "tie")}.get(name)
    if f is None or row.get("model_p") is None:
        return None
    family, win, push = f
    sel = row["selection"].removeprefix("1H ")
    token = sel.split()[0] if sel.split() else ""
    if family == "total":
        if token not in ("Over", "Under"):
            return None
        side, win = "game", token.lower()
    else:
        away, home = row["game"].split("@")
        if token not in (away, home):
            return None
        side = "away" if token == away else "home"
    line = None if family == "moneyline" else float(sel.split()[-1])
    result = D2.D.price(draws, family, period=period, side=side, line=line)
    return {"p_win": result[win], "p_push": result[push]}


def coverage_census(rows, *, tracker_count, pair_count, full_game_only, game_pair_count=0):
    """Demand exactly one disposition per side, without calling gaps quotes."""
    board, tracker, pair = "DK_PUBLIC_BOARD", "DK_PUBLIC_TRACKER", "DK_BOUND_PAIR"
    gp = "DK_D2_GAME_PAIR"
    sources = {k: [] for k in (board, tracker, pair, gp)}
    for row in rows:
        if (row.get("source") not in sources or row.get("status") not in {"HELD", "PAPER_PRICED", game_pairs.ALT_STATUS}
                or row.get("approved_stake_u") != 0
                or (row["status"] == "HELD" and not row.get("reason"))):
            raise ValueError("COVERAGE_INVALID_DISPOSITION")
        if row["status"] == game_pairs.ALT_STATUS and (
                row["source"] != gp or row.get("capture_kind") != "ALT_RESEARCH"
                or {"odds", "paper_ev", "market_p_novig", "joint_probability"} & row.keys()):
            raise ValueError("COVERAGE_ALT_MARKET_POLICY")
        if row.get("capture_kind") == "ALT_RESEARCH" and row["status"] == "PAPER_PRICED":
            raise ValueError("COVERAGE_ALT_MARKET_POLICY")
        sources[row["source"]].append(row)
    board_rows = sources[board]
    full = {"Spread", "Total", "Moneyline"}
    half = {"1H Spread", "1H Total", "1H ML"}
    expected_missing = 6 if full_game_only else 0
    if (Counter(r["market"] for r in board_rows) != Counter({m: 2 for m in full | half})
            or len({(r["market"], r["selection"]) for r in board_rows}) != 12):
        raise ValueError("COVERAGE_BOARD_SIDES")
    for row in board_rows:
        missing = row.get("reason") == "FIRST_HALF_QUOTE_NOT_CAPTURED"
        if missing != (full_game_only and row["market"] in half) or (missing and row["status"] != "HELD"):
            raise ValueError("COVERAGE_BOARD_CAPTURE")
    if (Counter(r.get("observed_index") for r in sources[tracker]) != Counter(range(1, tracker_count + 1))
            or any(r["status"] != "HELD" for r in sources[tracker])):
        raise ValueError("COVERAGE_TRACKER_SIDES")
    if Counter((r.get("observed_index"), r.get("side")) for r in sources[pair]) != Counter(
            (i, side) for i in range(1, pair_count + 1) for side in ("OVER", "UNDER")):
        raise ValueError("COVERAGE_PAIRED_SIDES")

    if Counter((r.get("observed_index"), r.get("a_or_b")) for r in sources[gp]) != Counter(
            (i, leg) for i in range(1, game_pair_count + 1) for leg in ("A", "B")):
        raise ValueError("COVERAGE_GAME_PAIRED_SIDES")

    census = {}
    for source, group in sources.items():
        missing = expected_missing if source == board else 0
        observed = len(group) - missing
        priced = sum(row["status"] == "PAPER_PRICED" for row in group)
        modeled = sum(row["status"] == game_pairs.ALT_STATUS for row in group)
        census[source] = {"observed_sides": observed, "not_captured": missing,
                          "priced": priced, "held_observed": observed - priced - modeled}
        if modeled:
            census[source]["model_only"] = modeled
    return census


def run(manifest, wh, out, *, draws=5000, seed=20261213):
    if type(draws) is not int or not 1 <= draws <= 20000:
        raise ValueError("DRAW_COUNT")
    now = datetime.now(timezone.utc)
    manifest = private_path(Path(manifest))
    dest = private_path(Path(out))
    if dest.exists():
        raise FileExistsError("CREATE_ONLY_OUTPUT")
    raw_req = manifest.read_bytes()
    request = strict_json(raw_req)
    game, kickoff, srec, schedule_raw = preflight(wh, request, now)
    away, home = game["away_team"], game["home_team"]
    board_raw = artifact(manifest.parent, request["quote"])
    props_raw = artifact(manifest.parent, request["prop_observation"])
    official_raw = artifact(manifest.parent, request["inactives"])
    pair_receipt = request.get("paired_props")
    pair_rows = None
    if pair_receipt is not None:
        if (pair_receipt.get("fixture_id") != game["game_id"] or
                pair_receipt.get("dk_event_id") != request["quote"].get("dk_event_id")):
            raise ValueError("PAIRED_PROP_MANIFEST_FIXTURE")
        paired_receipt_clock(pair_receipt, request["model_freeze_utc"], now, "PAIRED_PROP_RECEIPT_CLOCK")
        pair_rows = strict_json(artifact(manifest.parent, pair_receipt))
        if not isinstance(pair_rows, list):
            raise ValueError("PAIRED_PROP_MANIFEST_SCHEMA")
    game_pair_receipt = request.get("paired_games")
    game_pair_rows = []
    if game_pair_receipt is not None:
        if (game_pair_receipt.get("fixture_id"), game_pair_receipt.get("dk_event_id")) != (
                game["game_id"], request["quote"].get("dk_event_id")):
            raise ValueError("GAME_PAIR_MANIFEST_FIXTURE")
        paired_receipt_clock(game_pair_receipt, request["model_freeze_utc"], now, "GAME_PAIR_RECEIPT_CLOCK")
        game_pair_rows = strict_json(artifact(manifest.parent, game_pair_receipt))
        if not isinstance(game_pair_rows, list):
            raise ValueError("GAME_PAIR_MANIFEST_SCHEMA")
    board = strict_json(board_raw)
    quotes = board.get("games", [])
    if (len(quotes) != 1 or board.get("props") or quotes[0].get("book") != "DK"
            or (quotes[0].get("away"), quotes[0].get("home")) != (away, home)):
        raise ValueError("BOARD_FIXTURE_OR_BOOK")
    track = strict_json(props_raw)
    if not isinstance(track, list) or any(not isinstance(x, dict) for x in track):
        raise ValueError("PROP_OBSERVATION_SCHEMA")
    if request["prop_observation"].get("fixture_id") != game["game_id"]:
        raise ValueError("PROP_OBSERVATION_FIXTURE")
    prop_time = W._utc(request["prop_observation"]["observed_utc"])
    if not W._utc(request["model_freeze_utc"]) <= prop_time <= now or now - prop_time > timedelta(minutes=90):
        raise ValueError("PROP_OBSERVATION_CLOCK")

    _, names, positions = inactive.inputs(schedule_raw, srec, official_raw,
                                          request["inactives"], game["game_id"], now.isoformat())
    freeze, season, week = request["model_freeze_utc"], int(game["season"]), int(game["week"])
    source_manifest = model_source_receipts(wh, freeze, season)
    weekly_roster, roster_proof = roster.for_fixture(wh, game_id=game["game_id"], freeze_utc=freeze)
    bound = roster.bind_inactives(weekly_roster, positions)
    excluded_ids = {p for v in bound.values() for p in v["inactive_ids"]}
    # Never put quote-bearing outputs under a checkout or fill missing quotes.
    # Original raw schedule stays in the private warehouse; the R2 path is
    # bound to the same as-of receipt verified above.
    hx = (Path(wh) / srec["file"]).resolve()
    if digest(hx.read_bytes()) != srec["sha256"]:
        raise ValueError("R2_SCHEDULE_HASH")
    base, notes = R2.r2_base_projections(str(hx), quotes, freeze)
    r2 = R2.run(board, base, asof_utc=freeze)
    params2 = Path(D2.__file__).with_name("params.json").read_bytes()
    s = D2.engine_sims(wh, freeze, season, draws, seed, strict_json(params2))(home, away)
    forecast = {}
    for period in ("FG", "1H", "2H", "Q1", "Q2", "Q3", "Q4"):
        h, a = (sum(D2.D.period_points(x, i, period) for x in s) / len(s) for i in (0, 1))
        forecast[period] = {"away": a, "home": h, "total": h + a}
    params1 = Path(U1.__file__).with_name("params.json").read_bytes()
    params = strict_json(params1)
    hist = U1.U.load_warehouse(wh, freeze, range(2019, season + 1))
    engine = U1.engine_before(hist, season, week, params)
    u1 = U1.all_players(engine, {away, home}, params)
    # U1 still uses historical usage; exclusion is not redistribution.
    u1 = [row for row in u1 if row["player_id"] in weekly_roster[row["team"]]
          and row["player_id"] not in excluded_ids]
    coverage = [{"source": "DK_PUBLIC_BOARD", "market": row["market"], "selection": row["selection"],
                 "r2_status": row["status"], "reason": row["reject_reason"],
                 "odds": row.get("odds"), "r2_p": row.get("model_p"),
                 "d2": d2_game_prob(s, row), "approved_stake_u": 0,
                 "status": "PAPER_PRICED" if row.get("model_p") is not None else "HELD"}
                 for row in r2["rows"]]
    for i, row in enumerate(track, 1):
        coverage.append({"source": "DK_PUBLIC_TRACKER", "market": row.get("market"),
                         "selection": row.get("selection"), "observed_index": i,
                         "status": "HELD", "reason": "NO_VERIFIED_TWO_SIDED_PLAYER_QUOTE",
                         "approved_stake_u": 0})
    if pair_receipt is not None:
        coverage.extend(private_pairs.price(pair_rows, game_id=game["game_id"],
            dk_event_id=pair_receipt["dk_event_id"], observed_utc=pair_receipt["observed_utc"],
            decision_utc=now.isoformat(), kickoff=kickoff, bound_roster=bound,
            engine=engine, params=params))
    if game_pair_receipt is not None:
        coverage.extend(game_pairs.price(game_pair_rows, game_id=game["game_id"],
            dk_event_id=game_pair_receipt["dk_event_id"], observed_utc=game_pair_receipt["observed_utc"],
            decision_utc=now.isoformat(), kickoff=kickoff, home=home, away=away,
            model_freeze_utc=freeze, draws=s, d2=D2.D))
    census = coverage_census(coverage, tracker_count=len(track), pair_count=len(pair_rows or ()),
                             game_pair_count=len(game_pair_rows),
                             full_game_only=quotes[0].get("market_scope") == "FULL_GAME_ONLY")
    if source_manifest != model_source_receipts(wh, freeze, season):
        raise ValueError("MODEL_SOURCE_MANIFEST_CHANGED")
    done = datetime.now(timezone.utc)
    if done >= kickoff:
        raise ValueError("FIXTURE_STARTED_DURING_RUN")
    data = {"status": "PAPER_0U_RESEARCH_ONLY_NO_JOINT_MODEL", "game_id": game["game_id"],
            "model_freeze_utc": freeze, "run_finished_utc": done.isoformat(), "kickoff_utc": kickoff.isoformat(),
            "manifest_sha256": digest(raw_req), "schedule_sha256": srec["sha256"],
            "input_sha256": {k: request[k]["sha256"] for k in ("quote", "prop_observation", "inactives", "paired_props", "paired_games") if k in request},
            "code_sha256": {**R2.code_hashes(), "d2_board.py": digest(Path(D2.__file__).read_bytes()),
                            "drive_sim.py": digest(Path(D2.D.__file__).read_bytes()),
                            "usage_props.py": digest(Path(U1.U.__file__).read_bytes()),
                            "nfl_private_run.py": digest(Path(__file__).read_bytes()),
                            "private_pairs.py": digest(Path(private_pairs.__file__).read_bytes()),
                            "nfl_private_game_pairs.py": digest(Path(game_pairs.__file__).read_bytes())},
            "parameter_sha256": {"d2": digest(params2), "u1": digest(params1)},
            "warehouse_receipts": source_manifest, "roster_proof": roster_proof,
            "official_inactive_count": len(names), "r2": r2["forecast_audit"]["final"], "r2_input_notes": notes,
            "r2_card_count": len(r2["card"]), "d2_draws": len(s), "d2": forecast,
            "u1_status": "HISTORICAL_USAGE_WITH_INACTIVE_EXCLUSIONS_NO_REDISTRIBUTION",
            "u1_projections": u1, "coverage": coverage,
            "coverage_counts": dict(Counter(x["status"] for x in coverage)),
            "coverage_census": census,
            "unobserved_families": (["UNCAPTURED_PERIOD_AND_TEAM_MARKETS"] if game_pair_rows else ["ADDITIONAL_PERIOD_AND_TEAM_MARKETS"])
            + ["PLAYER_SPECIALS", "SGP"],
            "approved_stake_u": 0}
    payload = json.dumps(data, indent=2, allow_nan=False).encode() + b"\n"
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
    return {"artifact_sha256": digest(payload), "coverage": data["coverage_counts"],
            "d2_draws": len(s), "u1_projections": len(u1), "r2_card_count": len(r2["card"]),
            "official_inactives": len(names)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", required=True)
    p.add_argument("--wh", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--draws", type=int, default=5000)
    a = p.parse_args()
    print(json.dumps(run(a.manifest, a.wh, a.out, draws=a.draws), sort_keys=True))
