"""NP2 runner (pre-registered). Aggregate output only.
python -m research.proj_challengers.nfl_props_np2.run_np2 --csv CSV --props PARQUET --players players.csv --out DIR"""
import argparse, collections, json, os

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.nfl_props import np1
from research.proj_challengers.nfl_props import run_np1 as R1
from research.proj_challengers.nfl_props_np2 import np2

P1 = R1.P1
STATS = R1.STATS
TRAIN, TEST = R1.TRAIN, R1.TEST
key = R1.key


def ratio_lists(rows, p1):
    """NP2: eligible TRAIN player-games. P1-orig: slice-2 rule (all >=3-game rows; QB realized attempts >= 15)."""
    r2, r1 = collections.defaultdict(list), collections.defaultdict(list)
    for g in rows:
        if g["season"] not in TRAIN:
            continue
        p = p1.get((g["player_id"], key(g)))
        if p is None or p["n_games"] < 3:
            continue
        for s in STATS:
            if p[s] <= 0:
                continue
            if R1.eligible(g, s):
                r1[s].append(g[s] / p[s])
            if np2.eligible(g["position"], p, s):
                r2[s].append(g[s] / p[s])
    return ({s: np1.ratio_quantiles(r2[s]) for s in STATS}, {s: np1.ratio_quantiles(r1[s]) for s in STATS},
            {s: len(r2[s]) for s in STATS})


def summarize(R, by_key, names=("np2", "p1")):
    ys = [r["y"] for r in R]
    out = dict(n=len(R), realized_over=round(sum(ys) / len(ys), 4))
    for m in names + (("dk",) if "p_dk" in R[0] else ()):
        ps = [r["p_" + m] for r in R]
        out["mean_p_" + m] = round(sum(ps) / len(ps), 4)
        out["logloss_" + m] = round(ek.logloss(ps, ys), 5)
        out["brier_" + m] = round(ek.brier(ps, ys), 5)
        out["calib_slope_" + m] = round(ek.calibration(ps, ys)["slope"], 3)
    by = collections.defaultdict(list)
    for r in R:
        by[r[by_key]].append(r)
    out["bootstrap_unit"] = by_key
    if len(by) < 5:  # D9: few blocks -> degenerate CI; fall back to pair-level blocks (disclosed in RESULTS)
        by = {i: [r] for i, r in enumerate(R)}
        out["bootstrap_unit"] = "pair (only %d %s blocks)" % (len({r[by_key] for r in R}), by_key)
    def lldiff(a, b):
        return lambda L: ek.logloss([x["p_" + a] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_" + b] for x in L], [x["y"] for x in L])
    pt, lo, hi = ek.day_block_bootstrap(by, lldiff("np2", "p1"))
    out["ll_diff_np2_minus_p1"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
    if "p_dk" in R[0]:
        for m in ("np2", "p1"):
            pt, lo, hi = ek.day_block_bootstrap(by, lldiff(m, "dk"))
            out[f"ll_diff_{m}_minus_dk"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
    return out


def test_a(rows, p1, rat2, rat1):
    res = {}
    for s in STATS:
        R = []
        for g in rows:
            if g["season"] not in TEST:
                continue
            p = p1.get((g["player_id"], key(g)))
            if p is None or not np2.eligible(g["position"], p, s):
                continue
            L = np2.pseudo_line(p[s])
            R.append(dict(wk=key(g), y=1 if g[s] > L else 0, p_np2=np1.p_over(p[s], L, rat2[s]), p_p1=np1.p_over(p[s], L, rat1[s])))
        res[s] = summarize(R, "wk")
        res[s]["mean_gap_np2"] = round(np2.mean_p_gap([r["p_np2"] for r in R], [r["y"] for r in R]), 4)
        res[s]["mean_gap_p1"] = round(np2.mean_p_gap([r["p_p1"] for r in R], [r["y"] for r in R]), 4)
    return res


def test_b(rows, p1, rat2, rat1, props_path):
    d = pd.read_parquet(props_path)
    d = d[(d.source_file == "nfl_graded_props_14d.csv") & (d.sportsbook == "draftkings") & (d.timestamp_kind == "close")]
    d = d[pd.to_datetime(d.timestamp_utc, utc=True) < pd.to_datetime(d.commence_utc, utc=True)]
    d = d.assign(pname=d.player.str.split("|").str[0], mk=d.player.str.split("|").str[1], ev=d.source_event_id.str.split(":").str[0])
    d = d[d.mk.isin(R1.MK)]
    idx = collections.defaultdict(list)
    for g in rows:
        if g["season"] == 2026:
            idx[(R1.norm(g.get("full_name") or g["player_name"]), g["gameday"])].append(g)
    cen, out = collections.Counter(), []
    for (ev, pname, mk), grp in d.groupby(["ev", "pname", "mk"]):
        ov, un = grp[grp.side == "over"], grp[grp.side == "under"]
        if ov.empty or un.empty:
            cen["no_pair"] += 1; continue
        o, u = ov.iloc[-1], un.iloc[-1]
        if o.line != u.line:
            cen["line_mismatch"] += 1; continue
        day = str(o.commence_utc)[:10]
        cands = [g for dd in (day, str((pd.Timestamp(day) - pd.Timedelta(days=1)).date())) for g in idx.get((R1.norm(pname), dd), [])]
        if len(cands) != 1:
            cen["unmatched_or_void" if not cands else "ambiguous"] += 1; continue
        g = cands[0]; s = R1.MK[mk]; p = p1.get((g["player_id"], key(g)))
        if p is None or p["n_games"] < 3:
            cen["no_projection"] += 1; continue
        if g[s] == o.line:
            cen["push"] += 1; continue
        try:
            pnv, _ = ek.novig_pair(o.price_american, u.price_american)
        except ValueError:
            cen["bad_price"] += 1; continue
        out.append(dict(wk=key(g), s=s, elig=np2.eligible(g["position"], p, s), y=1 if g[s] > o.line else 0,
                        p_np2=np1.p_over(p[s], o.line, rat2[s]), p_p1=np1.p_over(p[s], o.line, rat1[s]), p_dk=pnv,
                        po=o.price_american, pu=u.price_american))
        cen["matched"] += 1
    res = dict(census=dict(cen))
    if not out:
        return res
    res["pooled"] = summarize(out, "wk")
    E = [r for r in out if r["elig"]]
    if E:
        res["eligible_subset"] = summarize(E, "wk")
    # SENSITIVITY (added after run 1, not a criterion): Test B has only 2 NFL weeks, so the week-block bootstrap has 2
    # blocks and its CI is degenerate. Pair-level bootstrap (each pair its own block) reported alongside.
    pb = {i: [r] for i, r in enumerate(out)}
    res["sensitivity_pair_bootstrap"] = {}
    for a_, b_ in (("np2", "p1"), ("np2", "dk"), ("p1", "dk")):
        pt, lo, hi = ek.day_block_bootstrap(pb, lambda L: ek.logloss([x["p_" + a_] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_" + b_] for x in L], [x["y"] for x in L]))
        res["sensitivity_pair_bootstrap"][f"ll_diff_{a_}_minus_{b_}"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
    res["n_week_blocks"] = len({r["wk"] for r in out})
    res["by_stat"] = {s: summarize([r for r in out if r["s"] == s], "wk") for s in STATS if any(r["s"] == s for r in out)}
    for m in ("np2", "p1"):
        bets = collections.defaultdict(list)
        for r in out:
            e = r["p_" + m] - r["p_dk"]
            if e >= 0.03:
                bets[r["wk"]].append(ek.profit("W" if r["y"] else "L", r["po"]))
            elif -e >= 0.03:
                bets[r["wk"]].append(ek.profit("L" if r["y"] else "W", r["pu"]))
        nb = sum(len(v) for v in bets.values())
        if nb:
            if len(bets) < 5:  # D9
                bets = {i: [x] for i, x in enumerate(x for v in bets.values() for x in v)}
            pt, lo, hi = ek.day_block_bootstrap(bets, lambda L: sum(L) / len(L))
            res["bets_" + m] = dict(n=nb, n_over=sum(1 for r in out if r["p_" + m] - r["p_dk"] >= 0.03), roi=round(pt, 4), ci=[round(lo, 4), round(hi, 4)])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("csv", "props", "players", "out"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    rows = P1.load(a.csv)
    gd = {(r.player_id, int(r.season), int(r.week)): r.gameday for r in pd.read_csv(a.csv, usecols=["player_id", "season", "week", "gameday"]).itertuples()}
    full = dict(pd.read_csv(a.players, usecols=["gsis_id", "display_name"]).dropna().itertuples(index=False))
    for g in rows:
        g["gameday"] = gd.get((g["player_id"], g["season"], g["week"])); g["full_name"] = full.get(g["player_id"])
    p1 = R1.run_p1(rows)
    rat2, rat1, n_train = ratio_lists(rows, p1)
    A = test_a(rows, p1, rat2, rat1)
    B = test_b(rows, p1, rat2, rat1, a.props)
    fix = (all(A[s]["ll_diff_np2_minus_p1"][2] < 0 and abs(A[s]["mean_gap_np2"]) <= 0.05 for s in STATS)
           and "pooled" in B and B["pooled"]["ll_diff_np2_minus_p1"][2] < 0)
    edge = ("pooled" in B and B["pooled"]["ll_diff_np2_minus_dk"][2] < 0 and B.get("bets_np2", {}).get("n", 0) >= 100
            and B["bets_np2"]["ci"][0] > 0)
    res = dict(schema="np2-results-v1", status="PAPER / 0u / NON_COUNTED", n_train_ratios=n_train, test_a=A, test_b_dk=B,
               verdict_fix="VALIDATED" if fix else "NOT_VALIDATED", verdict_edge_vs_dk="PASS" if edge else "REJECT")
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "np2_results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
