#!/usr/bin/env python3
"""NFL bridge engine adapter: one pinned, in-process entry for the shared Run it service. PAPER / 0u.

Runs the same engine as the Run it bridge (tools/run_it_bridge_main.py): nflverse schedule check,
D2 drive simulator for game / period / team rows, U1 usage model for player props, then the
experimental card renderer. Differences from the bridge are only what makes a run replayable:

  * freeze_utc is an input, never the wall clock. Every warehouse read is as of that time, and the
    started-game check uses it too. The caller (dispatcher) still owns the live freshness check.
  * the result names the exact warehouse captures visible at freeze_utc (table + sha256) and the
    engine code hashes, so two agents can show they ran identical inputs.
  * the engine code is hashed when this module loads. A run is refused if any of those files has
    changed since, or if the caller's expected_code_sha256 names different code.
  * any failure raises EngineRefused with a code. There is no fallback to another engine:
    models/nfl/runit_nfl.py is never imported here.

execute(doc, wh_dir) -> dict. doc fields (unknown fields are refused):
  games_csv   bridge game board (home, away, market, period, side, line, price_a, price_b, ...)
  props_csv   optional U1 prop board (player, team, market, line, price_over, price_under)
  season, week  ints
  freeze_utc  "YYYY-MM-DDTHH:MM:SSZ"
  hold_teams  optional "NO,MIA" (comma-separated codes; any other format is refused)
  expected_code_sha256  optional: the code_digest this run must match (the caller's pin)
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE_ID = "nfl_bridge_engine.v1"
SIMS, SEED = 5000, 20261213          # the bridge's d2_board settings
HOLD = "PAPER_NOT_CERTIFIED"
FIELDS = {"games_csv", "props_csv", "season", "week", "freeze_utc", "hold_teams", "expected_code_sha256"}
CODE_FILES = (
    "models/nfl/bridge_engine.py", "tools/run_it_bridge_main.py", "tools/run_it_bridge.py",
    "research/nfl_drive_sim/d2_board.py", "research/nfl_drive_sim/drive_sim.py",
    "research/nfl_drive_sim/params.json", "research/nfl_usage_props/usage_props.py",
    "research/nfl_usage_props/cli.py", "research/nfl_usage_props/params.json",
    "research/nfl_experimental_card/render.py", "research/nfl_warehouse/warehouse.py",
)
GAMES_HEADER = ["home", "away", "market", "period", "side", "line", "price_a", "price_b"]
PROPS_HEADER = ["player", "team", "market", "line", "price_over", "price_under"]
FREEZE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
HOLD_RE = re.compile(r"(?:[A-Z]{2,3}(?:,[A-Z]{2,3})*)?")      # same format as the bridge's NFL_HOLD


class EngineRefused(Exception):
    """Refusal with a stable code. The caller holds the run; it must not try another engine."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _path(*parts):
    p = str(ROOT.joinpath(*parts))
    if p not in sys.path:
        sys.path.insert(0, p)


def _load(name, rel):
    """Load a module by path under a private name, so generic names (cli, render) never collide."""
    import importlib.util
    key = "_nfl_bridge_engine_" + name
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, ROOT / rel)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[key] = mod
        spec.loader.exec_module(mod)
    return sys.modules[key]


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def code_hashes():
    return {f: _sha((ROOT / f).read_bytes()) for f in CODE_FILES}


LOADED_CODE = code_hashes()     # what this process runs; modules below load lazily and are then cached


def code_digest(hashes):
    return _sha(canonical(hashes))


def _check_code(expected=None):
    try:
        now = code_hashes()
    except OSError:
        raise EngineRefused("NFL_ENGINE_FILE_MISSING") from None
    if now != LOADED_CODE:
        raise EngineRefused("NFL_ENGINE_CODE_CHANGED")
    if expected is not None and expected != code_digest(LOADED_CODE):
        raise EngineRefused("NFL_ENGINE_PIN_MISMATCH")


def visible_captures(wh_dir, freeze_utc):
    """(table, sha256) of the latest capture per table observed strictly before freeze: exactly what
    every warehouse.as_of read in this run can see."""
    log = Path(wh_dir) / "receipts.jsonl"
    if not log.is_file():
        raise EngineRefused("NFL_WAREHOUSE_MISSING")
    cut = datetime.strptime(freeze_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    try:
        best = _latest(log, cut)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise EngineRefused("NFL_WAREHOUSE_RECEIPTS_INVALID") from e
    return sorted((k, v["sha256"]) for k, v in best.items())


def _latest(log, cut):
    best = {}
    for line in log.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        t = datetime.fromisoformat(r["observed_utc"].replace("Z", "+00:00"))
        if t < cut and (r["table"] not in best or r["observed_utc"] > best[r["table"]]["observed_utc"]):
            best[r["table"]] = r
    return best


def _header_ok(text, want):
    try:
        got = [h.strip() for h in next(csv.reader(io.StringIO(text)), [])]     # same parser as the board's
    except csv.Error:
        return False
    return got[:len(want)] == want and len(got) == len(set(got))     # a repeated column would overwrite


def _check_rows(text, code):
    """Every non-blank row has exactly the header's width, so later errors are not the board's shape."""
    try:
        rows = [r for r in csv.reader(io.StringIO(text), strict=True) if any(c.strip() for c in r)]
    except csv.Error:
        raise EngineRefused(code) from None
    if any(len(r) != len(rows[0]) for r in rows):
        raise EngineRefused(code)


def _check(doc):
    if not isinstance(doc, dict):
        raise EngineRefused("NFL_INPUT_NOT_OBJECT")
    extra = set(doc) - FIELDS
    if extra:
        raise EngineRefused("NFL_INPUT_UNKNOWN_FIELD")
    if not isinstance(doc.get("games_csv"), str) or not doc["games_csv"].strip():
        raise EngineRefused("NFL_GAMES_REQUIRED")
    if not _header_ok(doc["games_csv"], GAMES_HEADER):
        raise EngineRefused("NFL_GAMES_HEADER")
    if doc.get("props_csv") is not None and not isinstance(doc["props_csv"], str):
        raise EngineRefused("NFL_PROPS_FORMAT")
    # The started-game filter reads props by position, so a reordered header would price a started game.
    if (doc.get("props_csv") or "").strip() and not _header_ok(doc["props_csv"], PROPS_HEADER):
        raise EngineRefused("NFL_PROPS_HEADER")
    for k in ("season", "week"):
        if isinstance(doc.get(k), bool) or not isinstance(doc.get(k), int):
            raise EngineRefused(f"NFL_{k.upper()}_REQUIRED")
    if not isinstance(doc.get("freeze_utc"), str) or not FREEZE_RE.fullmatch(doc["freeze_utc"]):
        raise EngineRefused("NFL_FREEZE_REQUIRED")
    try:
        datetime.strptime(doc["freeze_utc"], "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise EngineRefused("NFL_FREEZE_REQUIRED") from None
    _check_rows(doc["games_csv"], "NFL_GAMES_FORMAT")
    if (doc.get("props_csv") or "").strip():
        _check_rows(doc["props_csv"], "NFL_PROPS_FORMAT")
    if doc.get("hold_teams") is not None and not (
            isinstance(doc["hold_teams"], str) and HOLD_RE.fullmatch(doc["hold_teams"])):
        raise EngineRefused("NFL_HOLD_TEAMS_FORMAT")


def _schedule(wh_dir, freeze_utc):
    WH = _load("warehouse", "research/nfl_warehouse/warehouse.py")
    got = WH.as_of(wh_dir, "schedules", freeze_utc)
    if got is None:
        raise EngineRefused("NFL_SCHEDULE_MISSING")
    return list(csv.DictReader(io.StringIO(got[1].decode("utf-8-sig"))))


REFUSAL = {"Reject": "NFL_CAPTURE_REJECTED", "NoData": "NFL_NO_DATA"}    # by name: modules load privately


def execute(doc, wh_dir):
    _check(doc)
    _check_code(doc.get("expected_code_sha256"))
    try:
        result = _execute(doc, wh_dir)
    except EngineRefused:
        raise
    except (Exception, SystemExit) as e:    # the board's shape was checked above: this is ours, not the caller's
        raise EngineRefused(REFUSAL.get(type(e).__name__, "NFL_ENGINE_ERROR")) from e
    _check_code()       # nothing changed on disk while the lazy modules were loading
    return result


def _execute(doc, wh_dir):
    freeze, season = doc["freeze_utc"], doc["season"]
    now = datetime.strptime(freeze, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    captures = visible_captures(wh_dir, freeze)
    _path("tools")   # run_it_bridge_main imports run_it_bridge from its own folder
    BM = _load("bridge_main", "tools/run_it_bridge_main.py")   # the bridge's own started-game filter
    games_csv, props_csv, excluded = BM.nfl_drop_started(doc["games_csv"], doc.get("props_csv") or "",
                                                         _schedule(wh_dir, freeze), now)
    if games_csv.count("\n") <= 1:
        raise EngineRefused("NFL_ALL_GAMES_STARTED")

    DB = _load("d2_board", "research/nfl_drive_sim/d2_board.py")
    params = json.loads((ROOT / "research/nfl_drive_sim/params.json").read_text())["params"]
    rows = list(csv.DictReader(io.StringIO(games_csv)))
    base = DB.engine_sims(str(wh_dir), freeze, season, SIMS, SEED, params)
    cache, projections = {}, {}

    def sims_for(home, away):
        if (home, away) not in cache:
            cache[(home, away)] = base(home, away)   # D.NoData propagates to price_board as a skip
            s = cache[(home, away)]
            h = sum(sum(o["pts"][0]) for o in s) / len(s)
            a = sum(sum(o["pts"][1]) for o in s) / len(s)
            projections[f"{away}@{home}"] = [round(a, 3), round(h, 3)]
        return cache[(home, away)]

    priced, skipped = DB.price_board(rows, sims_for)
    d2 = {"label": "PAPER_0U_D2_EXPERIMENTAL", "status": DB.STATUS, "freeze_utc": freeze,
          "rows": priced, "skipped": skipped}

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "d2.json").write_text(json.dumps(d2, indent=1))
        render = ["--d2", str(tdp / "d2.json"), "--top", "60", "--hold-teams", doc.get("hold_teams") or "",
                  "--out", str(tdp / "card.md")]
        props_rows = []
        if props_csv.count("\n") > 1:
            (tdp / "props.csv").write_text(props_csv)
            U1 = _load("u1_cli", "research/nfl_usage_props/cli.py")
            with contextlib.redirect_stdout(io.StringIO()):
                U1.main(["--wh", str(wh_dir), "--season", str(season), "--week", str(doc["week"]),
                         "--freeze-utc", freeze, "--lines", str(tdp / "props.csv"), "--out", str(tdp / "u1.csv")])
            props_rows = list(csv.DictReader(open(tdp / "u1.csv")))
            render = ["--u1", str(tdp / "u1.csv")] + render
        R = _load("render", "research/nfl_experimental_card/render.py")
        with contextlib.redirect_stdout(io.StringIO()):
            R.main(render)
        card = (tdp / "card.md").read_text()

    probabilities = [{k: r.get(k) for k in ("home", "away", "market", "period", "side", "line", "selection",
                                            "params", "p_a", "p_b", "p_push")} for r in priced]
    probabilities += [{"player": r["player"], "team": r["team"], "market": r["u1_market"], "line": r["line"],
                       # U1 leaves these columns out when no prop on the board could be projected
                       "p_over": r.get("p_over"), "p_under": r.get("p_under"), "p_push": r.get("p_push"),
                       "status": r["status"]} for r in props_rows]
    result = {
        "engine": ENGINE_ID, "runner": ENGINE_ID, "hold": HOLD,
        "inputs": {"freeze_utc": freeze, "season": season, "week": doc["week"],
                   "games_sha256": _sha(doc["games_csv"].encode()),
                   "props_sha256": _sha((doc.get("props_csv") or "").encode()),
                   "hold_teams": doc.get("hold_teams") or "", "sims": SIMS, "seed": SEED,
                   "warehouse_captures": captures, "code_sha256": dict(LOADED_CODE), "code_pinned": bool(doc.get("expected_code_sha256")),
                   "code_digest": code_digest(LOADED_CODE)},
        "excluded": excluded,
        "projections": dict(sorted(projections.items())),
        "probabilities": probabilities,
        "skipped": skipped + [{"player": r["player"], "market": r["market"], "reason": r["status"]}
                              for r in props_rows if r["status"] != "PROJECTED"],
        "ranking": [], "card": None, "card_markdown": card,
    }
    result["result_sha256"] = _sha(canonical(result))
    return result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--doc", required=True, help="JSON request (see module docstring)")
    ap.add_argument("--wh", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        try:
            doc = json.loads(Path(a.doc).read_text())
        except (OSError, ValueError):
            raise EngineRefused("NFL_INPUT_NOT_JSON") from None
        res = execute(doc, a.wh)
    except EngineRefused as e:
        why = f" ({type(e.__cause__).__name__}: {e.__cause__})" if e.__cause__ else ""
        print(f"NFL_ENGINE_REFUSED {e.code}{why}", file=sys.stderr)
        return 2
    Path(a.out).write_text(json.dumps(res, indent=1, sort_keys=True))
    print(res["result_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
