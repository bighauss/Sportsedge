"""One NFL prop window in one call. PAPER / 0u.

  Muse's two-sided capture -> P2S-1 intake -> frozen runner on (game lines + two-sided Over rungs)
  -> validated card, experimental card and leans (runit outputs) -> p2s_paired.jsonl (frozen row vs
  P2S-1 challenger row, same rung). The output folder holds DK prices: keep it private (0700/0600).

CLI: python research/nfl_props_two_sided/p2s_window.py --games BOARD.json --props CAPTURE.csv
       --history games.csv --asof-utc T --out NEW_DIR
"""
import argparse
import copy
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "nfl"))
import p2s_intake as I     # noqa: E402
import runit_ledger as L   # noqa: E402
import runit_nfl as R      # noqa: E402


def kickoffs_from_history(history_csv, asof_utc):
    import csv
    asof = datetime.fromisoformat(asof_utc.replace("Z", "+00:00"))
    if asof.tzinfo is None:
        asof = asof.replace(tzinfo=ZoneInfo("UTC"))
    out = {}
    for r in csv.DictReader(open(history_csv)):
        if not r.get("gametime") or r.get("away_score", "") != "":
            continue
        t = datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
        # Rusty Bill repair R1 (Dec 25 2026): compare the kickoff instant itself
        # to as-of. The old filter compared the Eastern gameday string to a UTC
        # date slice, returning games that had already kicked off (score not yet
        # in the history file) as future kickoffs — the same defect family as
        # the Dec 25 evening-inputs Eastern-date fix in the NFL game runner.
        if t <= asof:
            continue
        out.setdefault(f"{r['away_team']}@{r['home_team']}",
                       t.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out


def _write(path, raw):
    path.write_bytes(raw)
    path.chmod(0o600)


def window(board, props_raw, base, kickoffs, asof_utc, out):
    out = Path(out)
    intake = I.intake(props_raw, kickoffs)
    b = copy.deepcopy(board)
    b["props"] = intake["board_props"]                       # two-sided file replaces ladder rungs
    b.setdefault("abbr", {})
    for g in b.get("games", []):
        for t in (g["away"], g["home"]):
            b["abbr"].setdefault(t, t)
    res = R.run(b, base, [], asof_utc=asof_utc)
    R.write_outputs(out, res, {})
    os.chmod(out, 0o700)
    for p in out.iterdir():
        p.chmod(0o600)
    totals = {f"{g['away']}@{g['home']}": g["total"] for g in b.get("games", [])}
    fc = {gm: (v["away_pts"], v["home_pts"]) for gm, v in res["forecast_audit"]["final"].items()}
    lines = []
    for p, x in zip(intake["paired"], intake["board_props"]):
        gm = p["game"]
        if gm not in fc or gm not in totals:
            lines.append({"pair": p, "status": "GAME_NOT_PROJECTED"}); continue
        frozen = L.prop_row(x, gm, fc[gm], totals[gm])
        I_row = I.p2s_prop_row(x, gm, fc[gm], totals[gm], p["pm_2sided"])
        lines.append({"pair": p, "frozen": frozen, "challenger": I_row, "status": "PAIRED"})
    _write(out / "p2s_paired.jsonl", "".join(json.dumps(l, sort_keys=True, default=str) + "\n" for l in lines).encode())
    summary = {"asof_utc": asof_utc, "props_sha256": hashlib.sha256(props_raw).hexdigest(),
               "board_games_sha256": hashlib.sha256(json.dumps(board.get("games", []), sort_keys=True).encode()).hexdigest(),
               "intake": {"board_props": len(intake["board_props"]), "rejected": len(intake["rejected"]),
                          "rejected_by_reason": _count(r for _, r in intake["rejected"]), "no_model": intake["no_model"]},
               "cards": {"validated": len(res["card"]), "experimental": len(res["experimental_card"]),
                         "leans": len(res["second_opinion"])},
               "status": "PAPER / 0u / NON_COUNTED"}
    _write(out / "window.json", json.dumps(summary, indent=1, sort_keys=True).encode())
    return summary


def _count(it):
    c = {}
    for k in it:
        k = k.split(":")[0]
        c[k] = c.get(k, 0) + 1
    return c


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--games", required=True, help="board JSON with game lines (props ignored)")
    a.add_argument("--props", required=True, help="Muse's two-sided capture CSV")
    a.add_argument("--history", required=True, help="nflverse games.csv")
    a.add_argument("--asof-utc", required=True)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    board = json.loads(Path(x.games).read_text())
    base, notes = R.r2_base_projections(x.history, board.get("games", []), x.asof_utc)
    s = window(board, Path(x.props).read_bytes(), base, kickoffs_from_history(x.history, x.asof_utc), x.asof_utc, x.out)
    s["projection_notes"] = notes
    print(json.dumps(s, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
