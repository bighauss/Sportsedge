#!/usr/bin/env python3
"""NFL bridge engine adapter: one pinned, in-process entry for the shared Run it service. PAPER / 0u.

Runs the same engine as the Run it bridge (tools/run_it_bridge_main.py): nflverse schedule check,
D2 drive simulator for game / period / team rows, U1 usage model for player props, then the
experimental card renderer. Differences from the bridge are only what makes a run replayable:

  * freeze_utc is an input, never the wall clock. Every warehouse read is as of that time, and the
    started-game check uses it too. The caller (dispatcher) still owns the live freshness check.
  * the result names the exact warehouse captures visible at freeze_utc (table + sha256) and the
    engine code hashes, so two agents can show they ran identical inputs.
  * any failure raises EngineRefused with a code. There is no fallback to another engine:
    models/nfl/runit_nfl.py is never imported here.

execute(doc, wh_dir) -> dict. doc fields (unknown fields are refused):
  games_csv   optional bridge game board (home, away, market, period, side, line, price_a, price_b, ...);
              may be absent or header-only for props-only requests
  props_csv   optional U1 prop board (player, team, market, line, price_over, price_under)
  season, week  ints
  freeze_utc  "YYYY-MM-DDTHH:MM:SSZ"
  hold_teams  optional "NO,MIA"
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
FIELDS = {"games_csv", "props_csv", "season", "week", "freeze_utc", "hold_teams"}
CODE_FILES = (
    "models/nfl/bridge_engine.py", "tools/run_it_bridge_main.py",
    "research/nfl_drive_sim/d2_board.py", "research/nfl_drive_sim/drive_sim.py",
    "research/nfl_drive_sim/params.json", "research/nfl_usage_props/usage_props.py",
    "research/nfl_usage_props/cli.py", "research/nfl_usage_props/params.json",
    "research/nfl_experimental_card/render.py", "research/nfl_warehouse/warehouse.py",
)
FREEZE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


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


def visible_captures(wh_dir, freeze_utc):
    """(table, sha256) of the latest capture per table observed strictly before freeze: exactly what
    every warehouse.as_of read in this run can see."""
    log = Path(wh_dir) / "receipts.jsonl"
    if not log.is_file():
        raise EngineRefused("NFL_WAREHOUSE_MISSING")
    cut = datetime.strptime(freeze_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    best = {}
    for line in log.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        t = datetime.fromisoformat(r["observed_utc"].replace("Z", "+00:00"))
        if t < cut and (r["table"] not in best or r["observed_utc"] > best[r["table"]]["observed_utc"]):
            best[r["table"]] = r
    return sorted((k, v["sha256"]) for k, v in best.items())


def _check(doc):
    if not isinstance(doc, dict):
        raise EngineRefused("NFL_INPUT_NOT_OBJECT")
    extra = set(doc) - FIELDS
    if extra:
        raise EngineRefused("NFL_INPUT_UNKNOWN_FIELD")
    games = doc.get("games_csv")
    if games is not None and not isinstance(games, str):
        raise EngineRefused("NFL_GAMES_REQUIRED")
    if doc.get("props_csv") is not None and not isinstance(doc["props_csv"], str):
        raise EngineRefused("NFL_PROPS_FORMAT")
    if not (games or "").strip() and not (doc.get("props_csv") or "").strip():
        raise EngineRefused("NFL_GAMES_REQUIRED")
    for k in ("season", "week"):
        if isinstance(doc.get(k), bool) or not isinstance(doc.get(k), int):
            raise EngineRefused(f"NFL_{k.upper()}_REQUIRED")
    if not isinstance(doc.get("freeze_utc"), str) or not FREEZE_RE.match(doc["freeze_utc"]):
        raise EngineRefused("NFL_FREEZE_REQUIRED")
    if doc.get("hold_teams") is not None and not isinstance(doc["hold_teams"], str):
        raise EngineRefused("NFL_HOLD_TEAMS_FORMAT")


def _schedule(wh_dir, freeze_utc):
    WH = _load("warehouse", "research/nfl_warehouse/warehouse.py")
    got = WH.as_of(wh_dir, "schedules", freeze_utc)
    if got is None:
        raise EngineRefused("NFL_SCHEDULE_MISSING")
    return list(csv.DictReader(io.StringIO(got[1].decode("utf-8-sig"))))


def _admit_props(raw, fixtures, renderer):
    """Filter by pinned ordered fixture/kickoff before U1; retain original record ordinals."""
    if not raw.strip():
        return "", [], []
    reader = csv.DictReader(io.StringIO(raw))
    cols = reader.fieldnames or []
    if len(set(cols)) != len(cols) or not {"player", "team", "market", "line"} <= set(cols):
        raise EngineRefused("NFL_PROPS_FORMAT")
    admitted, excluded = [], []
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    for index, row in enumerate(reader, 1):
        if None in row or any(v is None for v in row.values()):
            reason = "PROP_ROW_FORMAT"
        else:
            _, reason = renderer.pinned_prop_binding(row, fixtures)
        if reason:
            excluded.append({"board": "props_csv", "source_row_index": index, "reason": reason})
            continue
        admitted.append((index, row))
        writer.writerow(row)
    return out.getvalue(), admitted, excluded


def execute(doc, wh_dir):
    _check(doc)
    freeze, season = doc["freeze_utc"], doc["season"]
    now = datetime.strptime(freeze, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    captures = visible_captures(wh_dir, freeze)
    _path("tools")   # run_it_bridge_main imports run_it_bridge from its own folder
    BM = _load("bridge_main", "tools/run_it_bridge_main.py")   # the bridge's own started-game filter
    schedule = _schedule(wh_dir, freeze)
    R = _load("render", "research/nfl_experimental_card/render.py")
    fixtures = R.pinned_prop_fixtures(schedule, season, doc["week"], now)
    raw_games, raw_props = doc.get("games_csv") or "", doc.get("props_csv") or ""
    props_csv, admitted_props, excluded_props = _admit_props(raw_props, fixtures, R)
    rows, excluded = [], []
    if raw_games.strip():
        source = csv.DictReader(io.StringIO(raw_games))
        if (source.fieldnames or [])[:2] != ["home", "away"]:
            raise EngineRefused("NFL_GAMES_FORMAT")
        games_csv, _, excluded = BM.nfl_drop_started(raw_games, "", schedule, now)
        rows = list(csv.DictReader(io.StringIO(games_csv)))
    excluded += excluded_props
    if not rows and not admitted_props:
        raise EngineRefused("NFL_NO_PREGAME_ROWS" if raw_props.strip() else "NFL_ALL_GAMES_STARTED")

    DB = _load("d2_board", "research/nfl_drive_sim/d2_board.py")
    if rows:
        params = json.loads((ROOT / "research/nfl_drive_sim/params.json").read_text())["params"]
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

    priced, skipped = DB.price_board(rows, sims_for) if rows else ([], [])
    d2 = {"label": "PAPER_0U_D2_EXPERIMENTAL", "status": DB.STATUS, "freeze_utc": freeze,
          "rows": priced, "skipped": skipped}

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        props_rows = []
        if admitted_props:
            (tdp / "props.csv").write_text(props_csv)
            U1 = _load("u1_cli", "research/nfl_usage_props/cli.py")
            with contextlib.redirect_stdout(io.StringIO()):
                U1.main(["--wh", str(wh_dir), "--season", str(season), "--week", str(doc["week"]),
                         "--freeze-utc", freeze, "--lines", str(tdp / "props.csv"), "--out", str(tdp / "u1.csv")])
            with (tdp / "u1.csv").open() as f:
                props_rows = list(csv.DictReader(f))
        if len(props_rows) != len(admitted_props) or any(
                any(observed.get(k) != original.get(k) for k in ("player", "team", "game", "market", "line"))
                for observed, (_, original) in zip(props_rows, admitted_props)):
            raise EngineRefused("NFL_PROP_OUTPUT_IDENTITY_MISMATCH")
        dispositions = {}
        card = R.render(props_rows, d2, top=60,
                        hold_teams=[t for t in (doc.get("hold_teams") or "").split(",") if t],
                        dispositions=dispositions,
                        fixtures=fixtures)

    probabilities = [{k: r.get(k) for k in ("home", "away", "market", "period", "side", "line", "selection",
                                            "params", "p_a", "p_b", "p_push")} |
                     {"display_disposition": dispositions["D2"][i]} for i, r in enumerate(priced)]
    probabilities += [{"player": r["player"], "team": r["team"], "market": r["u1_market"], "line": r["line"],
                       "p_over": r.get("p_over"), "p_under": r.get("p_under"), "p_push": r.get("p_push"),
                       "status": r["status"], "game": r.get("game"),
                       "source_row_index": admitted_props[i][0],
                       "display_disposition": dispositions["U1"][i]} for i, r in enumerate(props_rows)]
    result = {
        "engine": ENGINE_ID, "runner": ENGINE_ID, "hold": HOLD,
        "inputs": {"freeze_utc": freeze, "season": season, "week": doc["week"],
                   "games_sha256": _sha(raw_games.encode()),
                   "props_sha256": _sha((doc.get("props_csv") or "").encode()),
                   "hold_teams": doc.get("hold_teams") or "", "sims": SIMS, "seed": SEED,
                   "warehouse_captures": captures, "code_sha256": code_hashes()},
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
        res = execute(json.loads(Path(a.doc).read_text()), a.wh)
    except EngineRefused as e:
        print(f"NFL_ENGINE_REFUSED {e.code}", file=sys.stderr)
        return 2
    Path(a.out).write_text(json.dumps(res, indent=1, sort_keys=True))
    print(res["result_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
