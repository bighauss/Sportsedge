"""WD1 runner (pre-registered). Aggregate output only.
python -m research.proj_challengers.why_dk_wd1.run_wd1 --props P --k1 PKL --hb1 PKL --chadwick DIR \
   --nfl-csv CSV --nfl-players CSV --out DIR"""
import argparse, collections, json, os, pickle, types

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_market_anchor import run_ma1
from research.proj_challengers.mlb_pitcher_k import k1
from research.proj_challengers.why_dk_wd1 import wd1

MA1_CLOSE_CENSUS = {"matched": 4007, "unmatched_or_void": 722, "ambiguous": 98}


def _by(R, k="day"):
    by = collections.defaultdict(list)
    for r in R:
        by[r[k]].append(r)
    return by


def _ci(by, f):
    if len(by) < 5:
        by = {i: [r] for i, r in enumerate(x for v in by.values() for x in v)}
    return [round(v, 5) for v in ek.day_block_bootstrap(by, f)]


def decomp(R, a="p_model", b="p_dk", k="day"):
    ys = [r["y"] for r in R]
    ma, mb = wd1.murphy([r[a] for r in R], ys), wd1.murphy([r[b] for r in R], ys)
    by = _by(R, k)
    drel = lambda L: wd1.murphy([x[a] for x in L], [x["y"] for x in L])["rel"] - wd1.murphy([x[b] for x in L], [x["y"] for x in L])["rel"]
    dres = lambda L: wd1.murphy([x[a] for x in L], [x["y"] for x in L])["res"] - wd1.murphy([x[b] for x in L], [x["y"] for x in L])["res"]
    return dict(n=len(R), model={k_: round(v, 5) for k_, v in ma.items()}, dk={k_: round(v, 5) for k_, v in mb.items()},
                d_rel_model_minus_dk=_ci(by, drel), d_res_model_minus_dk=_ci(by, dres),
                ll_model=round(ek.logloss([r[a] for r in R], ys), 5), ll_dk=round(ek.logloss([r[b] for r in R], ys), 5),
                bias_model=round(sum(r[a] for r in R) / len(R) - sum(ys) / len(R), 4),
                bias_dk=round(sum(r[b] for r in R) / len(R) - sum(ys) / len(R), 4))


def lld(R, a, b, k="day"):
    return _ci(_by(R, k), lambda L: ek.logloss([x[a] for x in L], [x["y"] for x in L]) - ek.logloss([x[b] for x in L], [x["y"] for x in L]))


def terciles(R, a="p_model", k="day"):
    g = sorted(abs(r[a] - r["p_dk"]) for r in R)
    c1, c2 = g[len(g) // 3], g[2 * len(g) // 3]
    out = {"cuts": [round(c1, 4), round(c2, 4)]}
    for name, f in (("low", lambda x: x < c1), ("mid", lambda x: c1 <= x < c2), ("high", lambda x: x >= c2)):
        S = [r for r in R if f(abs(r[a] - r["p_dk"]))]
        out[name] = dict(n=len(S), ll_model_minus_dk=lld(S, a, "p_dk", k))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("props", "k1", "hb1", "chadwick", "nfl_csv", "nfl_players", "out"):
        ap.add_argument("--" + k.replace("_", "-"), dest=k, required=True)
    a = ap.parse_args(argv)
    out = dict(schema="wd1-results-v1", status="PAPER / 0u / NON_COUNTED / DIAGNOSTIC")
    # MLB pairs: patch ma1.signal to carry p_model (signal is a pure function of (p_model, p_dk)) -- no refit of MA1.
    import research.proj_challengers.mlb_market_anchor.ma1 as ma1m
    orig, orig_po = ma1m.signal, k1.p_over

    class _P(float):
        pass

    def _po(pmf, line):
        v = _P(orig_po(pmf, line)); v.gap = k1.mean_of(pmf) - line
        return v
    ma1m.signal = lambda pm, pdk: pm
    k1.p_over = _po
    try:
        ns = types.SimpleNamespace(props=a.props, k1=a.k1, hb1=a.hb1, chadwick=a.chadwick)
        for kind in ("close", "open"):
            P, cen = run_ma1.pairs(ns, kind)
            if kind == "close" and cen != MA1_CLOSE_CENSUS:
                raise SystemExit(f"CENSUS_MISMATCH {cen} != {MA1_CLOSE_CENSUS}")
            for r in P:
                z = r.pop("z"); r["gap"] = z.gap; r["p_model"] = float(z)
            wd1.walk_recal(P)
            blk = dict(census=cen, n_days=len({r["day"] for r in P}))
            for m in ("pitcher_strikeouts", "batter_hits", "batter_total_bases", "pooled"):
                S = P if m == "pooled" else [r for r in P if r["mk"] == m]
                blk[m] = dict(A_decomp=decomp(S), B_recal=dict(
                    ll_recal=round(ek.logloss([r["p_recal"] for r in S], [r["y"] for r in S]), 5),
                    ll_recal_minus_raw=lld(S, "p_recal", "p_model"), ll_recal_minus_dk=lld(S, "p_recal", "p_dk"),
                    n_identity=sum(1 for r in S if r["platt"] == (0.0, 1.0))),
                    C_terciles=terciles(S),
                    D_mean_pmf_minus_dk_line=round(sum(r['gap'] for r in S) / len(S), 4))
            out["mlb_" + kind] = blk
    finally:
        ma1m.signal, k1.p_over = orig, orig_po
    # D: dispersion over all window rows
    K = pickle.load(open(a.k1, "rb")); H = pickle.load(open(a.hb1, "rb"))
    out["D_dispersion_all_rows"] = dict(
        strikeouts=dict(n=len(K), ratio=round(wd1.dispersion_ratio([(r["pmf"], r["k"]) for r in K]), 4)),
        hits=dict(n=len(H), ratio=round(wd1.dispersion_ratio([(r["pmf_h"], r["h"]) for r in H]), 4)),
        total_bases=dict(n=len(H), ratio=round(wd1.dispersion_ratio([(r["pmf_t"], r["tb"]) for r in H]), 4)))
    # NFL: capture NP2 Test-B pairs via summarize hook (no refit; NP2 unchanged)
    from research.proj_challengers.nfl_props_np2 import run_np2 as rn
    import pandas as pd
    cap = []
    orig_s = rn.summarize
    rn.summarize = lambda R, k, names=("np2", "p1"): (cap.append(list(R)) or orig_s(R, k, names))
    try:
        rows = rn.P1.load(a.nfl_csv)
        gd = {(r.player_id, int(r.season), int(r.week)): r.gameday for r in pd.read_csv(a.nfl_csv, usecols=["player_id", "season", "week", "gameday"]).itertuples()}
        full = dict(pd.read_csv(a.nfl_players, usecols=["gsis_id", "display_name"]).dropna().itertuples(index=False))
        for g in rows:
            g["gameday"] = gd.get((g["player_id"], g["season"], g["week"])); g["full_name"] = full.get(g["player_id"])
        p1 = rn.R1.run_p1(rows)
        rat2, rat1, _ = rn.ratio_lists(rows, p1)
        rn.test_b(rows, p1, rat2, rat1, a.props)
    finally:
        rn.summarize = orig_s
    N = cap[0] if cap else []
    for r in N:
        r["p_model"] = r["p_np2"]; r["day"] = str(r["wk"])
    if N:
        out["nfl_close_np2_pairbootstrap"] = dict(
            n_week_blocks=len({r["day"] for r in N}), A_decomp=decomp([dict(r, day=i) for i, r in enumerate(N)]),
            C_terciles=terciles([dict(r, day=i) for i, r in enumerate(N)]))
    os.makedirs(a.out, exist_ok=True)
    json.dump(out, open(os.path.join(a.out, "wd1_results.json"), "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
