"""Local runner for HB1 + O1 (reads local statcast, writes aggregate results only).
python -m research.proj_challengers.mlb_batter_outs.run_hb1 --statcast-dir DIR --out DIR"""
import argparse, collections, json, math, os

import pickle
from datetime import date

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_pitcher_k import k1
from research.proj_challengers.mlb_batter_outs import hb1

KEEP_PMF_FROM = date(2026, 9, 14)  # MK1 market-test window only


def load(path):
    cols = ["game_pk", "game_date", "game_type", "pitcher", "batter", "events", "inning_topbot", "home_team", "away_team", "at_bat_number"]
    d = pd.read_parquet(path, columns=cols)
    d = d[(d.game_type == "R") & d.events.notna() & (d.events != "truncated_pa")].copy()
    d["fld"] = d.home_team.where(d.inning_topbot == "Top", d.away_team)
    d["bat"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
    d["game_date"] = pd.to_datetime(d.game_date).dt.date
    d["typ"] = d.events.map(hb1.HIT_EVENTS).fillna("O")
    d["outs"] = d.events.map(hb1.outs_on_event)
    return d.sort_values(["game_date", "game_pk", "at_bat_number"])


def run(statcast_dir):
    D = pd.concat([load(os.path.join(statcast_dir, f"mlb_statcast_{y}.parquet")).assign(season=y) for y in (2023, 2024, 2025, 2026)])
    lg = collections.Counter()                      # league PA type counts (all prior dates)
    slot_pa = collections.defaultdict(collections.Counter)
    bat = collections.defaultdict(collections.Counter)   # (season,batter)-> type counts + 'PA','G','H','TBsum'
    pit = collections.defaultdict(collections.Counter)   # (season,pitcher)-> 'BF','H','OUTS'
    starts = collections.defaultdict(list)          # pitcher -> [(season,bf,outs)]
    lgs = collections.Counter()                      # starter BF / outs / n
    HB, OU = [], []
    for day, g in D.groupby("game_date", sort=True):
        season = int(g.season.iloc[0])
        # per game-team structures for this day
        games = []
        for (gpk, bt), gg in g.groupby(["game_pk", "bat"], sort=False):
            order = list(dict.fromkeys(gg.batter.tolist()))[:9]
            opp_sp = gg.pitcher.iloc[0]
            games.append((gpk, bt, gg, order, opp_sp))
        ready = lg["PA"] > 5000 and lgs["n"] > 100
        if ready:
            L = {t: lg[t] / lg["PA"] for t in hb1.TYPES}; Lh = hb1.hit_rate(L)
            for gpk, bt, gg, order, opp_sp in games:
                pc = pit[(season, opp_sp)]
                ph = k1.shrink(pc["H"], pc["BF"], Lh, hb1.M_PIT_H)
                for slot, b in enumerate(order, 1):
                    rows = gg[gg.batter == b]
                    act_h = int((rows.typ != "O").sum()); act_tb = int(rows.typ.map(hb1.TB).sum())
                    pa_dist = dict(slot_pa[slot]) or {4: 1}
                    pc0 = bat[(season - 1, b)]
                    prior = hb1.shrink_rates(pc0, pc0["PA"], L, hb1.M_BAT_PRIOR) if pc0["PA"] else L
                    cur = bat[(season, b)]
                    rates = hb1.shrink_rates(cur, cur["PA"], prior, hb1.M_BAT)
                    adj = hb1.adjust_for_pitcher(rates, ph, Lh)
                    hp, tp = hb1.hits_pmf(pa_dist, adj), hb1.tb_pmf(pa_dist, adj)
                    hp1, tp1 = hb1.hits_pmf(pa_dist, rates), hb1.tb_pmf(pa_dist, rates)
                    if cur["G"]:
                        b0h, b0t = cur["H"] / cur["G"], cur["TBS"] / cur["G"]
                    elif pc0["G"]:
                        b0h, b0t = pc0["H"] / pc0["G"], pc0["TBS"] / pc0["G"]
                    else:
                        mpa = sum(n * w for n, w in pa_dist.items()) / sum(pa_dist.values())
                        b0h, b0t = mpa * Lh, mpa * sum(L[t] * hb1.TB[t] for t in hb1.TYPES)
                    HB.append(dict(season=season, day=day, h=act_h, tb=act_tb,
                                   m_h=k1.mean_of(hp), m_h1=k1.mean_of(hp1), m_h0=b0h,
                                   m_t=k1.mean_of(tp), m_t1=k1.mean_of(tp1), m_t0=b0t,
                                   ph=[k1.p_over(hp, x) for x in hb1.HITS_LADDER], ph1=[k1.p_over(hp1, x) for x in hb1.HITS_LADDER],
                                   ph0=[k1.p_over(k1.poisson_pmf(b0h), x) for x in hb1.HITS_LADDER],
                                   pt=[k1.p_over(tp, x) for x in hb1.TB_LADDER], pt1=[k1.p_over(tp1, x) for x in hb1.TB_LADDER],
                                   pt0=[k1.p_over(k1.poisson_pmf(b0t), x) for x in hb1.TB_LADDER],
                                   gpk=int(gpk), pid=int(b), team=bt,
                                   pmf_h=(hp if day >= KEEP_PMF_FROM else None), pmf_t=(tp if day >= KEEP_PMF_FROM else None)))
                # starting pitcher outs (pitcher of the fielding team = opp_sp)
                rows = gg[gg.pitcher == opp_sp]
                bf, outs = len(rows), int(rows.outs.sum())
                p_prev, p_cur = pit[(season - 1, opp_sp)], pit[(season, opp_sp)]
                lo = lgs["OUTS"] / lgs["BF"]
                prior = k1.shrink(p_prev["OUTS"], p_prev["BF"], lo, hb1.M_OUT_PRIOR) if p_prev["BF"] else lo
                orate = k1.shrink(p_cur["OUTS"], p_cur["BF"], prior, hb1.M_OUT)
                ebf = k1.expected_bf([x[1] for x in starts[opp_sp]], lgs["BF"] / lgs["n"])
                op = hb1.outs_pmf(ebf, orate)
                cs = [x[2] for x in starts[opp_sp] if x[0] == season]; ps = [x[2] for x in starts[opp_sp] if x[0] == season - 1]
                b0 = sum(cs) / len(cs) if cs else (sum(ps) / len(ps) if ps else lgs["OUTS"] / lgs["n"])
                bp = hb1.normal_pmf(b0, hb1.B0_OUTS_SD)
                OU.append(dict(season=season, day=day, o=min(outs, 27), m=k1.mean_of(op), m0=b0, gpk=int(gpk), pid=int(opp_sp),
                               p=[k1.p_over(op, x) for x in hb1.OUTS_LADDER], p0=[k1.p_over(bp, x) for x in hb1.OUTS_LADDER]))
        # update state after the day
        for gpk, bt, gg, order, opp_sp in games:
            for slot, b in enumerate(order, 1):
                rows = gg[gg.batter == b]
                slot_pa[slot][len(rows)] += 1
                c = bat[(season, b)]; c["G"] += 1; c["H"] += int((rows.typ != "O").sum()); c["TBS"] += int(rows.typ.map(hb1.TB).sum())
            for r in gg.itertuples(index=False):
                bat[(season, r.batter)][r.typ] += 1; bat[(season, r.batter)]["PA"] += 1
                lg[r.typ] += 1; lg["PA"] += 1
                pc = pit[(season, r.pitcher)]; pc["BF"] += 1; pc["H"] += int(r.typ != "O"); pc["OUTS"] += int(r.outs)
            rows = gg[gg.pitcher == opp_sp]
            starts[opp_sp].append((season, len(rows), int(rows.outs.sum())))
            lgs["BF"] += len(rows); lgs["OUTS"] += int(rows.outs.sum()); lgs["n"] += 1
    return HB, OU


def summ(R, y, m, m0, p, p0, ladder, extra=None):
    by = collections.defaultdict(list)
    for r in R:
        by[r["day"]].append(r)
    out = dict(n=len(R), mae=round(sum(abs(r[m] - r[y]) for r in R) / len(R), 4), mae_b0=round(sum(abs(r[m0] - r[y]) for r in R) / len(R), 4))
    pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(abs(x[m] - x[y]) - abs(x[m0] - x[y]) for x in L) / len(L))
    out["mae_diff_vs_b0"] = [round(pt, 4), round(lo, 4), round(hi, 4)]
    if extra:
        m1 = extra
        out["mae_b1"] = round(sum(abs(r[m1] - r[y]) for r in R) / len(R), 4)
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(abs(x[m] - x[y]) - abs(x[m1] - x[y]) for x in L) / len(L))
        out["mae_diff_vs_b1"] = [round(pt, 4), round(lo, 4), round(hi, 4)]
    out["ladder"] = {}
    ap, ay = [], []
    for i, line in enumerate(ladder):
        ys = [1 if r[y] > line else 0 for r in R]
        ps, qs = [r[p][i] for r in R], [r[p0][i] for r in R]
        out["ladder"][str(line)] = dict(base=round(sum(ys) / len(ys), 4), ll=round(ek.logloss(ps, ys), 5), ll_b0=round(ek.logloss(qs, ys), 5),
                                        brier=round(ek.brier(ps, ys), 5), brier_b0=round(ek.brier(qs, ys), 5))
        ap += ps; ay += ys
    c = ek.calibration(ap, ay)
    out["calib"] = dict(slope=round(c["slope"], 3), intercept=round(c["intercept"], 3), bins=[(round(a, 3), round(b, 3), n) for a, b, n in c["bins"]])
    return out


def verdict(s25, s26, pooled, ablate=False):
    c1 = s25["mae_diff_vs_b0"][2] < 0 and s26["mae_diff_vs_b0"][2] < 0
    c2 = all(v["ll"] < v["ll_b0"] for v in pooled["ladder"].values())
    c3 = 0.9 <= pooled["calib"]["slope"] <= 1.1
    v = dict(c1=c1, c2=c2, c3=c3, verdict="PASS (projection only; no market evidence)" if c1 and c2 and c3 else "REJECT")
    if ablate:
        v["pitcher_term"] = "KEEP" if pooled["mae_diff_vs_b1"][2] < 0 else "DROP"
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--statcast-dir", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    HB, OU = run(a.statcast_dir)
    res = dict(schema="hb1-o1-results-v1", status="PAPER / 0u / NON_COUNTED")
    for name, R, args, abl in (("hits", HB, ("h", "m_h", "m_h0", "ph", "ph0", hb1.HITS_LADDER, "m_h1"), True),
                               ("tb", HB, ("tb", "m_t", "m_t0", "pt", "pt0", hb1.TB_LADDER, "m_t1"), True),
                               ("outs", OU, ("o", "m", "m0", "p", "p0", hb1.OUTS_LADDER, None), False)):
        blk = {k: summ([r for r in R if r["season"] in ss], *args) for k, ss in (("reported_2024", (2024,)), ("test_2025", (2025,)), ("test_2026", (2026,)), ("test_pooled", (2025, 2026)))}
        blk["verdict"] = verdict(blk["test_2025"], blk["test_2026"], blk["test_pooled"], abl)
        res[name] = blk
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "hb1_o1_results.json"), "w"), indent=1, default=str)
    pickle.dump([r for r in HB if r.get("pmf_h") is not None], open(os.path.join(a.out, "hb1_window_pmfs.pkl"), "wb"))
    for n in ("hits", "tb", "outs"):
        print(n, res[n]["verdict"], {k: {kk: vv for kk, vv in res[n][k].items() if kk in ("n", "mae", "mae_b0", "mae_b1", "mae_diff_vs_b0", "mae_diff_vs_b1")} for k in ("test_2025", "test_2026", "test_pooled")})


if __name__ == "__main__":
    main()
