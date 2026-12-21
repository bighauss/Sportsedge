#!/usr/bin/env python3
"""D2-EOH: experimental NFL drive simulator that ends a half when a drive runs out the clock. PAPER / 0u.

Frozen D2 (drive_sim.py, params.json) keeps playing after an EOH ("end of half") drive when that
drive's sampled time is shorter than the time left, so a half can hold extra possessions. This file
loads its own private copy of drive_sim.py and changes one thing: an EOH drive uses all the time left.
That is the same as PR #774's `break` after EOH. The frozen files are not edited, and nothing that
prices the NFL card imports this file.

It forecasts every not-yet-started game of one week with frozen D2, D2-EOH and D2-EOH-CLOCK (same warehouse, freeze, sims,
seed and parameters), and prices the board's rows if one is given. A missing DK line never drops a game. Test plan: docs/research/NFL_D2_EOH_PREREG_20261221.md.
Output carries DK prices if the board did: keep it private.
"""
import argparse
import csv
import hashlib
import importlib.util
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
# Second candidate: the same fix with clock_scale refitted the way 1.065 was (zero mean total bias on
# 2021-2024 games, 300 sims a game). Fixed before any forward game; see the test plan.
EOH_CLOCK_SCALE = 1.042
SIMS, SEED = 20000, 20261213        # fixed by the test plan, not options: nobody can pick a favourable run
LABEL = "D2_EOH_EXPERIMENTAL_UNPROMOTED"


def _private(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def engines():
    """(frozen board module, challenger board module). Neither shares state with the other."""
    frozen, eoh = _private("_d2_board_frozen", "d2_board.py"), _private("_d2_board_eoh", "d2_board.py")
    frozen.D, eoh.D = _private("_drive_sim_frozen", "drive_sim.py"), _private("_drive_sim_eoh", "drive_sim.py")
    drive = eoh.D._drive

    def ends_half(ctx, rng, o, k, team, state, t_left):
        cat, off_pts, def_pts, el = drive(ctx, rng, o, k, team, state, t_left)
        return cat, off_pts, def_pts, (t_left if cat == "EOH" else el)
    eoh.D._drive = ends_half
    return frozen, eoh


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _now():
    return datetime.now(timezone.utc)


def week_games(wh, freeze_utc, season, week, D, now):
    """([(home, away)], [missed]) for the week. A game is forecast only if it kicks off after both the freeze
    and the real clock, so a run cannot be backdated. nflverse gametime is US Eastern."""
    got = D.WH.as_of(wh, "schedules", freeze_utc)
    if got is None:
        raise D.NoData("NO_DATA: schedules")
    freeze = datetime.fromisoformat(freeze_utc.replace("Z", "+00:00"))
    if freeze > now:
        raise SystemExit("EOH_FREEZE_IN_FUTURE")
    out, missed = [], []
    for r in csv.DictReader(io.StringIO(got[1].decode("utf-8-sig"))):
        if (r["season"], r["week"]) == (str(season), str(week)):
            name = f"{r['away_team']}@{r['home_team']}"
            try:
                kick = datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
            except ValueError:
                missed.append({"game": name, "reason": "KICKOFF_TIME_MISSING"})
                continue
            if kick > now:
                out.append((r["home_team"], r["away_team"]))
            else:
                missed.append({"game": name, "reason": "ALREADY_STARTED"})
    if not out:
        raise D.NoData(f"NO_DATA: no unplayed week {week} games")
    return out, missed


def run(board, wh, freeze_utc, season, week):
    now = _now()
    raw, params_raw = Path(board).read_bytes() if board else b"", (HERE / "params.json").read_bytes()
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    params = json.loads(params_raw)["params"]
    out, used = {}, {}
    frozen, eoh = engines()
    for name, B, p in (("frozen_d2", frozen, params), ("d2_eoh", eoh, params),
                       ("d2_eoh_clock", eoh, dict(params, clock_scale=EOH_CLOCK_SCALE))):
        as_of = B.D.WH.as_of

        def recorded(wh_dir, table, t, as_of=as_of):
            got = as_of(wh_dir, table, t)
            if got is not None:
                used[table] = _sha(got[1])
            return got
        B.D.WH.as_of = recorded
        games, missed = week_games(wh, freeze_utc, season, week, B.D, now)
        sims_for = B.engine_sims(wh, freeze_utc, season, SIMS, SEED, p)
        points = {}

        def scheduled(home, away):
            pair = tuple(B.TEAM_ALIAS.get(t.strip().upper(), t.strip().upper()) for t in (home, away))
            if pair not in games:
                raise B.D.NoData(f"NO_DATA: {away}@{home} is not an unplayed week {week} game")
            return sims_for(home, away)
        priced, skipped = B.price_board([dict(r) for r in rows], scheduled)
        for home, away in games:
            s = sims_for(home, away)
            points[f"{away}@{home}"] = {
                "home": sum(sum(o["pts"][0]) for o in s) / len(s), "away": sum(sum(o["pts"][1]) for o in s) / len(s)}
        B.D.WH.as_of = as_of
        out[name] = {"rows": priced, "skipped": skipped, "projected_points": points}
    return {"label": LABEL, "paper": "PAPER / 0u, never a card or a stake",
            "created_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "missed": missed,
            "inputs": {"board_sha256": _sha(raw) if board else None, "params_sha256": _sha(params_raw),
                       "drive_sim_sha256": _sha((HERE / "drive_sim.py").read_bytes()),
                       "d2_board_sha256": _sha((HERE / "d2_board.py").read_bytes()),
                       "challenger_sha256": _sha(Path(__file__).read_bytes()),
                       "freeze_utc": freeze_utc, "season": season, "week": week, "eoh_clock_scale": EOH_CLOCK_SCALE, "sims": SIMS, "seed": SEED,
                       "warehouse_sha256": dict(sorted(used.items()))}, **out}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    for f in ("--wh", "--freeze-utc", "--out"):
        ap.add_argument(f, required=True)
    ap.add_argument("--board", help="d2_board CSV of DraftKings rows; without it only points are forecast")
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--season", type=int, required=True)
    a = ap.parse_args(argv)
    doc = run(a.board, a.wh, a.freeze_utc, a.season, a.week)
    with open(a.out, "x") as fh:        # a frozen forecast is never overwritten
        json.dump(doc, fh, indent=1)
    print(f"{LABEL}: {len(doc['d2_eoh']['projected_points'])} games ({len(doc['missed'])} missed), frozen {len(doc['frozen_d2']['rows'])} rows, eoh {len(doc['d2_eoh']['rows'])} rows")


if __name__ == "__main__":
    main()
