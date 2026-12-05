"""Challenger P1R-B: P1R with the receptions low-forecast bins split (PREREG_receptions_bins.md).
PAPER / 0u / NON_COUNTED. Research only.

Same arguments as p1_reconstructed.py. Prices the same graded DK rows with P1R and P1R-B and reports
the two preregistered paired comparisons with game-clustered 97.5% intervals.
"""
import argparse, json, random, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline as B  # noqa: E402
import p1_reconstructed as R  # noqa: E402

REC_EDGES_B = (0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.5, 4.5, 6, 1e9)   # fixed in the preregistration
ALPHA = 0.05 / 2


def table_b(Q, pairs, base):
    rec = Q.fit_table({"receptions": pairs["receptions"]}, edges=REC_EDGES_B, train_seasons=list(R.TRAIN))
    stored = rec["stats"]["receptions"]
    if len(stored) != len(REC_EDGES_B) - 1:
        raise SystemExit(f"PREREG_STOP: a receptions bin has < {Q.MIN_BIN} training rows ({sorted(stored)})")
    t = json.loads(json.dumps(base))
    t["edges_by_stat"]["receptions"] = rec["edges_by_stat"]["receptions"]
    t["stats"]["receptions"] = stored
    return t


def row_key(x):
    return (x["game"], B.pname(x["player"]), x["market"], str(x["line"]))


def join_by_key(sa, sb):
    """Pair P1R and P1R-B rows by identity, never by position: unique keys and equal key sets or stop."""
    ka, kb = [row_key(x) for x in sa], [row_key(x) for x in sb]
    if len(set(ka)) != len(ka) or len(set(kb)) != len(kb):
        raise SystemExit("DUPLICATE_ROW_KEY")
    if set(ka) != set(kb):
        raise SystemExit("ROW_SET_DIFFERS")      # the bin change must not change which rows are priced
    pb = {row_key(y): y["p_p1r"] for y in sb}
    return [dict(x, p_b=pb[row_key(x)]) for x in sa]


def boot(rows, a, b, alpha=ALPHA, reps=B.REPS):
    by = defaultdict(list)
    for x in rows:
        by[x["game"]].append(x)
    keys = sorted(by); rng = random.Random(B.SEED); st = []
    for _ in range(reps):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(B._brier(pool, a) - B._brier(pool, b))
    st.sort()
    return [round(st[int(alpha / 2 * reps)], 5), round(st[int((1 - alpha / 2) * reps) - 1], 5)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("--stats-dir", "--games", "--graded", "--p1", "--pricer", "--out"):
        ap.add_argument(k, required=True)
    a = ap.parse_args(argv)
    P = R.load_mod(a.p1, "p1"); Q = R.load_mod(a.pricer, "pricer"); P.HL, P.K = 8.0, 1.0
    rows = R.load_stats(a.stats_dir, P.STATS); H = P.History(rows)
    pairs = R.train_pairs(P, H, rows)
    base = Q.fit_table(pairs, train_seasons=list(R.TRAIN)); chal = table_b(Q, pairs, base)
    graded = [x for x in json.loads(Path(a.graded).read_text()) if x["status"] == "GRADED"]
    weeks = R.week_of(a.games, graded)
    _, census_a, sa = R.price_rows(P, Q, H, rows, base, graded, weeks)
    _, census_b, sb = R.price_rows(P, Q, H, rows, chal, graded, weeks)
    rows2 = join_by_key(sa, sb)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="PREREG_receptions_bins.md", n=len(rows2),
               games=len({x["game"] for x in rows2}), alpha_each=ALPHA,
               brier=dict(p1r_b=round(B._brier(rows2, "p_b"), 5), p1r=round(B._brier(rows2, "p_p1r"), 5),
                          market=round(B._brier(rows2, "p_market"), 5)),
               C1_p1rb_minus_p1r=boot(rows2, "p_b", "p_p1r"), C2_p1rb_minus_market=boot(rows2, "p_b", "p_market"))
    res["C1_pass"] = res["C1_p1rb_minus_p1r"][1] < 0
    res["C2_pass"] = res["C2_p1rb_minus_market"][1] < 0
    rec = [x for x in rows2 if x["market"] == "Receptions"]
    res["secondary_receptions"] = dict(n=len(rec), brier_p1r_b=round(B._brier(rec, "p_b"), 4),
                                       brier_p1r=round(B._brier(rec, "p_p1r"), 4), brier_market=round(B._brier(rec, "p_market"), 4),
                                       mean_p_b=round(sum(x["p_b"] for x in rec) / len(rec), 3), hit=round(sum(x["y"] for x in rec) / len(rec), 3))
    res["secondary_logloss"] = {k: round(B._ll(rows2, k), 4) for k in ("p_b", "p_p1r", "p_market")}
    res["table_sha256"] = dict(p1r=Q.table_sha256(base), p1r_b=Q.table_sha256(chal))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
