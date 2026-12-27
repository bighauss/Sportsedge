"""Grade U1 forward rows with models/nfl/runit_prop_grade.grade_two_sided and score U1 vs DK no-vig. PAPER / 0u.

python research/nfl_usage_props/grade_cli.py --u1 U1_OUT.csv --plan PLAN.json --nflverse STATS.csv \
    --nflverse-captured-utc T --espn EVENT_ID=SUMMARY.json@CAPTURED_UTC [...] [--snaps SNAPS.csv] --out GRADED_LOCAL.csv --summary SUMMARY.json
PLAN.json: {'AWAY@HOME': {event_id, home_id, away_id, kickoff_utc, nflverse_game_id}} (game keys as in the U1 'game' column).
GRADED_LOCAL.csv holds prices and stays private; SUMMARY.json is aggregate-only (counts, mean log-loss, no prices).
"""
import argparse, csv, json, math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "nfl")); sys.path.insert(0, str(ROOT))
import runit_prop_grade as PG  # noqa: E402


def implied(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def score(rows, results):
    """Per graded OVER/UNDER row: log-loss of U1 (renormalized over/under) and of DK proportional no-vig."""
    n = {"OVER": 0, "UNDER": 0, "PUSH": 0, "held": 0}; ll_u, ll_m = [], []
    for r, g in zip(rows, results):
        if g in ("OVER", "UNDER"):
            n[g] += 1
            po, pu = float(r["p_over"]), float(r["p_under"]); pu1 = po / (po + pu)
            o, u = implied(r["over_price"]), implied(r["under_price"]); pm = o / (o + u)
            y = g == "OVER"
            ll_u.append(-math.log(pu1 if y else 1 - pu1)); ll_m.append(-math.log(pm if y else 1 - pm))
        elif g == "PUSH":
            n["PUSH"] += 1
        else:
            n["held"] += 1
    m = lambda v: round(sum(v) / len(v), 5) if v else None  # noqa: E731
    return {"counts": n, "graded": len(ll_u), "logloss_u1": m(ll_u), "logloss_dk_novig": m(ll_m),
            "u1_minus_dk": (round(m(ll_u) - m(ll_m), 5) if ll_u else None)}


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--u1", required=True); a.add_argument("--plan", required=True)
    a.add_argument("--nflverse", required=True); a.add_argument("--nflverse-captured-utc", required=True)
    a.add_argument("--espn", action="append", default=[]); a.add_argument("--out", required=True)
    a.add_argument("--summary", required=True)
    a.add_argument("--snaps", help="nflverse snap_counts CSV: a player with snaps and no box line settles at 0")
    x = a.parse_args(argv)
    rows = [r for r in csv.DictReader(open(x.u1)) if r.get("status") == "PROJECTED"]
    espn = {}
    for e in x.espn:
        eid, rest = e.split("=", 1); path, cap = rest.rsplit("@", 1)
        espn[eid] = (Path(path).read_bytes(), cap)
    res = PG.grade_two_sided(rows, json.load(open(x.plan)), Path(x.nflverse).read_bytes(), x.nflverse_captured_utc, espn,
                             snaps=Path(x.snaps).read_bytes() if x.snaps else None)
    with open(x.out, "x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) + ["grade"] if rows else ["grade"]); w.writeheader()
        for r, g in zip(rows, res):
            w.writerow(dict(r, grade=g))
    s = dict(status="PAPER / 0u / NOT_ON_CARD", **score(rows, res))
    json.dump(s, open(x.summary, "w"), indent=1); print(json.dumps(s))


if __name__ == "__main__":
    main()
