"""N2-CLV: does frozen N2's disagreement with DK predict DK's later price move? (PREREG_n2_clv.md) PAPER / 0u.

Pairs the SAME prop (game_id, player, market, line) priced in an earlier and a later N2 enrollment window, both rows
PASSED_GATE_PENDING_RECEIPT or ENROLLED, both captured before kickoff, later capture strictly after the earlier.
  move = p_later - p_early   (DK no-vig over probability, POWER_V1 as in the enrollment records)
  OLS:  move = a + b_rev * (0.5 - p_early) + b_model * (p_model - p_early)
Primary: b_model for N2 (p_n2) > 0, one-sided α = 0.05, game-clustered bootstrap (2,000 reps, seed 20261206).
Control: the same fit with P1R-B (p_b). Line changes between windows are counted, not paired.

  pair --local EARLY_LOCAL.json --local LATER_LOCAL.json [...] --out RESULT.json   (LOCAL files hold prices: local only;
  commit only RESULT.json, which has aggregates and coefficients)
"""
import argparse, collections, datetime as dt, json, random
from pathlib import Path

SEED, REPS, OK = 20261206, 2000, {"PASSED_GATE_PENDING_RECEIPT", "ENROLLED"}
STOP_PAIRS, STOP_GAMES = 300, 30


def t(s):
    x = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if x.tzinfo is None:
        raise ValueError("naive time")
    return x


def ols(rows, key):
    import numpy as np
    X = np.array([[1.0, 0.5 - r["p0"], r[key] - r["p0"]] for r in rows]); y = np.array([r["p1"] - r["p0"] for r in rows])
    return np.linalg.lstsq(X, y, rcond=None)[0]


def pairs(files):
    recs = []
    for f in files:
        d = json.loads(Path(f).read_text())
        for r in d["rows"]:
            if r.get("status") in OK and r.get("p_market") is not None:
                recs.append(r)
    by = collections.defaultdict(list)
    for r in recs:
        by[(r["game_id"], r["player"], r["market"])].append(r)
    out, cen = [], collections.Counter()
    for k, rs in by.items():
        rs = sorted(rs, key=lambda r: t(r["capture_utc"]))
        for a, b in zip(rs, rs[1:]):
            if not (t(a["capture_utc"]) < t(b["capture_utc"]) < t(b["kickoff_utc"])):
                cen["NOT_ORDERED_PREKICK"] += 1; continue
            if float(a["line"]) != float(b["line"]):
                cen["LINE_CHANGED"] += 1; continue
            out.append(dict(game=a["game_id"], p0=a["p_market"], p1=b["p_market"], n2=a["p_n2"], pb=a["p_b"]))
            cen["PAIRED"] += 1
    return out, cen


def boot(rows, key):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by)
    if len(keys) < 5 or len(rows) < 10:
        return dict(ci=None, status="WITHHELD_UNDER_5_GAMES_OR_10_PAIRS", games=len(keys))
    rng, st = random.Random(SEED), []
    for _ in range(REPS):
        z = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(float(ols(z, key)[2]))
    st.sort()
    return dict(one_sided_lower_95=round(st[int(REPS * 0.05)], 4), ci90=[round(st[int(REPS * 0.05)], 4), round(st[int(REPS * 0.95) - 1], 4)],
                games=len(keys), status="CONFIRMATORY_SIZE" if len(keys) >= STOP_GAMES and len(rows) >= STOP_PAIRS
                else "EXPLORATORY_BELOW_STOPPING_RULE")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair"); p.add_argument("--local", action="append", required=True); p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows, cen = pairs(a.local)
    res = dict(status="RESEARCH_ONLY_PAPER_0U", census=dict(cen), n_pairs=len(rows), games=len({r["game"] for r in rows}))
    if len(rows) >= 10:
        for name, key in (("N2", "n2"), ("P1R_B_control", "pb")):
            b = ols(rows, key)
            res[name] = dict(a=round(float(b[0]), 5), b_rev=round(float(b[1]), 4), b_model=round(float(b[2]), 4), boot=boot(rows, key))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
