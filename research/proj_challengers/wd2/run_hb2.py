"""WD2 C (HB2) runner. Aggregate output only. PAPER / 0u / NON_COUNTED.
python -m research.proj_challengers.wd2.run_hb2 --statcast-dir DIR --props P --chadwick DIR --out DIR"""
import argparse, collections, json, math, os, pickle, tempfile, types
from datetime import date, timedelta

import numpy as np
import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_pitcher_k import k1
from research.proj_challengers.mlb_batter_outs import hb1
from research.proj_challengers.wd2 import hb2

POST = {"F", "D", "L", "W"}
WINDOW_FROM = date(2026, 9, 14)


def load(path):
    cols = ["game_pk", "game_date", "game_type", "pitcher", "batter", "events", "inning_topbot", "home_team", "away_team", "at_bat_number", "stand", "p_throws"]
    d = pd.read_parquet(path, columns=cols)
    d = d[d.game_type.isin({"R"} | POST)].copy()
    d["fld"] = d.home_team.where(d.inning_topbot == "Top", d.away_team)
    d["bat"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
    d["game_date"] = pd.to_datetime(d.game_date).dt.date
    first = d.sort_values("at_bat_number").groupby(["game_pk", "fld"]).pitcher.first().rename("starter").reset_index()
    pc = d.groupby(["game_pk", "game_date", "fld", "pitcher"]).size().rename("pitches").reset_index().merge(first, on=["game_pk", "fld"])
    bp = pc[pc.pitcher != pc.starter].groupby(["fld", "game_date"]).pitches.sum()
    e = d[d.events.notna() & (d.events != "truncated_pa")].copy()
    e["typ"] = e.events.map(hb1.HIT_EVENTS).fillna("O")
    e = e.merge(first.rename(columns={"fld": "fld"}), on=["game_pk", "fld"])
    return e.sort_values(["game_date", "game_pk", "at_bat_number"]), bp


def run(statcast_dir):
    parts = [load(os.path.join(statcast_dir, f"mlb_statcast_{y}.parquet")) for y in (2023, 2024, 2025, 2026)]
    D = pd.concat([p[0].assign(season=y) for p, y in zip(parts, (2023, 2024, 2025, 2026))])
    BP = collections.defaultdict(float)
    for p in parts:
        for (t, dd), v in p[1].items():
            BP[(t, dd)] += float(v)
    lg = collections.Counter(); slot_pa = collections.defaultdict(collections.Counter)
    bat = collections.defaultdict(collections.Counter); pit = collections.defaultdict(collections.Counter)
    starts = collections.defaultdict(list); lgs = collections.Counter()
    rel = collections.defaultdict(collections.Counter); lrel = collections.Counter()
    park = collections.defaultdict(collections.Counter)
    plat = collections.defaultdict(collections.Counter)      # (batter, hand) -> H, PA ; (batter,'ALL')
    side = collections.defaultdict(collections.Counter)      # (batter, hand) -> stand counts
    lsplit = collections.defaultdict(collections.Counter)    # (stand, hand) -> H, PA ; (stand,'ALL')
    fat = dict(n=0, mean=0.0, m2=0.0)
    rows = []
    for day, g in D.groupby("game_date", sort=True):
        season = int(g.season.iloc[0])
        games = []
        for (gpk, bt), gg in g.groupby(["game_pk", "bat"], sort=False):
            games.append((gpk, bt, gg, list(dict.fromkeys(gg.batter.tolist()))[:9], gg.starter.iloc[0]))
        if lg["PA"] > 5000 and lgs["n"] > 100 and lrel["BF"] > 0 and fat["n"] > 30:
            L = {t: lg[t] / lg["PA"] for t in hb1.TYPES}; Lh = hb1.hit_rate(L)
            Lrel = lrel["H"] / lrel["BF"]
            sdz = math.sqrt(fat["m2"] / (fat["n"] - 1)) or 1.0
            zs = {}
            for gpk, bt, gg, order, opp_sp in games:
                fld = gg.fld.iloc[0]; home = gg.home_team.iloc[0]
                pc = pit[(season, opp_sp)]; ph = k1.shrink(pc["H"], pc["BF"], Lh, hb1.M_PIT_H)
                rc = rel[(season, fld)]; rp = k1.shrink(rc["H"], rc["BF"], Lrel, hb2.M_REL)
                pf = hb2.park_factors(park[home], park[home]["PA"], L)
                tot3 = sum(BP.get((fld, day - timedelta(days=i)), 0.0) for i in (1, 2, 3))
                z = (tot3 - fat["mean"]) / sdz; zs[(gpk, fld)] = tot3
                ebf = k1.expected_bf([x[1] for x in starts[opp_sp]], lgs["BF"] / lgs["n"])
                hand = gg[gg.pitcher == opp_sp].p_throws.iloc[0] if (gg.pitcher == opp_sp).any() else "R"
                for slot, b in enumerate(order, 1):
                    br = gg[gg.batter == b]
                    pa_dist = dict(slot_pa[slot]) or {4: 1}
                    w = np.zeros(hb2.NPA + 1); s_ = sum(pa_dist.values())
                    for n, v in pa_dist.items():
                        w[min(n, hb2.NPA)] += v / s_
                    pc0 = bat[(season - 1, b)]
                    prior = hb1.shrink_rates(pc0, pc0["PA"], L, hb1.M_BAT_PRIOR) if pc0["PA"] else L
                    cur = bat[(season, b)]
                    rates = hb1.shrink_rates(cur, cur["PA"], prior, hb1.M_BAT)
                    r_hb1 = hb2.vec(hb1.adjust_for_pitcher(rates, ph, Lh))
                    r_bp = hb2.vec(hb1.adjust_for_pitcher(rates, rp, Lh))
                    sc = side[(b, hand)] or side[(b, "ALL")]
                    st = max(sc, key=sc.get) if sc else "R"
                    la, lb = lsplit[(st, hand)], lsplit[(st, "ALL")]
                    lgr = (la["H"] / la["PA"]) / (lb["H"] / lb["PA"]) if la["PA"] > 0 and lb["H"] > 0 else 1.0
                    pv, pa_ = plat[(b, hand)], plat[(b, "ALL")]
                    pm = hb2.platoon_mult(pv["H"], pv["PA"], pa_["H"], pa_["PA"], lgr)
                    rows.append(dict(season=season, day=day, gtype=gg.game_type.iloc[0], pid=int(b), slot=slot, ebf=ebf, w=w, z=z,
                                     h=int((br.typ != "O").sum()), tb=int(br.typ.map(hb1.TB).sum()),
                                     r_hb1=r_hb1, r_sp_full=hb2.scale_hits(r_hb1, pf * pm), r_sp_noplat=hb2.scale_hits(r_hb1, pf),
                                     r_sp_nopark=hb2.scale_hits(r_hb1, np.full(4, pm)), r_bp_full=hb2.scale_hits(r_bp, pf), r_bp_nopark=r_bp))
            for tot3 in zs.values():
                fat["n"] += 1; d_ = tot3 - fat["mean"]; fat["mean"] += d_ / fat["n"]; fat["m2"] += d_ * (tot3 - fat["mean"])
        elif lg["PA"] > 0:
            for gpk, bt, gg, order, opp_sp in games:
                fld = gg.fld.iloc[0]
                tot3 = sum(BP.get((fld, day - timedelta(days=i)), 0.0) for i in (1, 2, 3))
                fat["n"] += 1; d_ = tot3 - fat["mean"]; fat["mean"] += d_ / fat["n"]; fat["m2"] += d_ * (tot3 - fat["mean"])
        for gpk, bt, gg, order, opp_sp in games:
            if gg.game_type.iloc[0] != "R":
                continue          # postseason: predicted, never used to update state
            for slot, b in enumerate(order, 1):
                br = gg[gg.batter == b]
                slot_pa[slot][len(br)] += 1
                c = bat[(season, b)]; c["G"] += 1
            for r in gg.itertuples(index=False):
                isH = int(r.typ != "O")
                bat[(season, r.batter)][r.typ] += 1; bat[(season, r.batter)]["PA"] += 1
                lg[r.typ] += 1; lg["PA"] += 1
                pc = pit[(season, r.pitcher)]; pc["BF"] += 1; pc["H"] += isH
                if r.pitcher != r.starter:
                    rel[(season, r.fld)]["BF"] += 1; rel[(season, r.fld)]["H"] += isH; lrel["BF"] += 1; lrel["H"] += isH
                park[r.home_team][r.typ] += 1; park[r.home_team]["PA"] += 1
                for hk in (r.p_throws, "ALL"):
                    plat[(r.batter, hk)]["H"] += isH; plat[(r.batter, hk)]["PA"] += 1
                    side[(r.batter, hk)][r.stand] += 1
                    lsplit[(r.stand, hk)]["H"] += isH; lsplit[(r.stand, hk)]["PA"] += 1
            sr = gg[gg.pitcher == opp_sp]
            starts[opp_sp].append((season, len(sr), 0)); lgs["BF"] += len(sr); lgs["n"] += 1
    return rows


def arrays(R):
    A = {k: np.array([r[k] for r in R]) for k in ("slot", "ebf", "z", "h", "tb")}
    A["w"] = np.stack([r["w"] for r in R])
    for k in ("r_hb1", "r_sp_full", "r_sp_noplat", "r_sp_nopark", "r_bp_full", "r_bp_nopark"):
        A[k] = np.stack([r[k] for r in R])
    A["mask"] = hb2.faces_starter(A["slot"], A["ebf"])
    return A


def variant(A, name, gamma):
    allsp = np.ones_like(A["mask"])
    fm = hb2.fatigue_mult(gamma, A["z"])
    if name == "HB1":
        return hb2.ladder_pmfs(A["w"], allsp, A["r_hb1"], A["r_hb1"])
    if name == "HB2":
        return hb2.ladder_pmfs(A["w"], A["mask"], A["r_sp_full"], hb2.scale_hits(A["r_bp_full"], fm[:, None].repeat(4, 1)))
    if name == "drop_split":
        return hb2.ladder_pmfs(A["w"], allsp, A["r_sp_full"], A["r_sp_full"])
    if name == "drop_platoon":
        return hb2.ladder_pmfs(A["w"], A["mask"], A["r_sp_noplat"], hb2.scale_hits(A["r_bp_full"], fm[:, None].repeat(4, 1)))
    if name == "drop_park":
        return hb2.ladder_pmfs(A["w"], A["mask"], A["r_sp_nopark"], hb2.scale_hits(A["r_bp_nopark"], fm[:, None].repeat(4, 1)))
    if name == "drop_fatigue":
        return hb2.ladder_pmfs(A["w"], A["mask"], A["r_sp_full"], A["r_bp_full"])
    raise KeyError(name)


def lls(A, name, gamma):
    H, T = variant(A, name, gamma)
    return hb2.ladder_ll(H, A["h"], hb1.HITS_LADDER), hb2.ladder_ll(T, A["tb"], hb1.TB_LADDER), H, T


def boot(days, d):
    by = collections.defaultdict(list)
    for dd, v in zip(days, d):
        by[dd].append(v)
    pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(L) / len(L))
    return [round(pt, 5), round(lo, 5), round(hi, 5)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("statcast_dir", "props", "chadwick", "out"):
        ap.add_argument("--" + k.replace("_", "-"), dest=k, required=True)
    a = ap.parse_args(argv)
    R = run(a.statcast_dir)
    res = dict(schema="wd2-hb2-v1", status="PAPER / 0u / NON_COUNTED", n_rows=len(R))
    F = arrays([r for r in R if r["season"] == 2024 and r["gtype"] == "R"])
    obj = {g: float(np.mean(sum(lls(F, "HB2", g)[:2]) / 2)) for g in hb2.GAMMA_GRID}
    gamma = min(obj, key=obj.get)
    res["gamma_fit_2024"] = dict(n=len(F["h"]), gamma=gamma, objective="mean of hits- and TB-ladder log loss", grid={str(k): round(v, 6) for k, v in obj.items()})
    sets = {"2025": lambda r: r["season"] == 2025 and r["gtype"] == "R", "2026": lambda r: r["season"] == 2026 and r["gtype"] == "R",
            "post2026": lambda r: r["season"] == 2026 and r["gtype"] in POST}
    win = {}
    for nm, f in sets.items():
        S = [r for r in R if f(r)]
        A = arrays(S); days = [r["day"] for r in S]
        base = lls(A, "HB1", gamma)
        blk = dict(n=len(S), share_rows_bullpen_by_pa4=round(float((~A["mask"][:, 3]).mean()), 4),
                   ll_hits_HB1=round(float(base[0].mean()), 5), ll_tb_HB1=round(float(base[1].mean()), 5))
        for v in ("HB2", "drop_split", "drop_platoon", "drop_park", "drop_fatigue"):
            x = lls(A, v, gamma)
            blk[v] = dict(ll_hits=round(float(x[0].mean()), 5), ll_tb=round(float(x[1].mean()), 5),
                          hits_minus_HB1=boot(days, x[0] - base[0]), tb_minus_HB1=boot(days, x[1] - base[1]))
            if v == "HB2":
                blk[v]["mean_h_pred_minus_obs"] = round(float((x[2] * np.arange(hb2.CAP + 1)).sum(1).mean() - A["h"].mean()), 4)
        if nm != "post2026":
            hb = lls(A, "HB2", gamma)
            for v in ("drop_split", "drop_platoon", "drop_park", "drop_fatigue"):
                x = lls(A, v, gamma)
                blk[v]["contribution_hits(drop_minus_HB2)"] = boot(days, x[0] - hb[0]); blk[v]["contribution_tb(drop_minus_HB2)"] = boot(days, x[1] - hb[1])
        res[nm] = blk
    for tgt in ("hits", "tb"):
        ok = all(res[y]["HB2"][f"{tgt}_minus_HB1"][2] < 0 for y in ("2025", "2026")) and res["post2026"]["HB2"][f"{tgt}_minus_HB1"][0] < 0
        res[f"verdict_{tgt}"] = "PASS (projection only)" if ok else "REJECT"
    # DK window diagnostic
    from research.proj_challengers.mlb_market_anchor import run_ma1
    import research.proj_challengers.mlb_market_anchor.ma1 as ma1m
    S = [r for r in R if r["day"] >= WINDOW_FROM and r["gtype"] == "R"]
    A = arrays(S)
    orig = ma1m.signal; ma1m.signal = lambda pm_, pdk: pm_
    dk = {}
    try:
        for v in ("HB1", "HB2"):
            H, T = variant(A, v, gamma)
            tmp = tempfile.NamedTemporaryFile(suffix=".pkl", delete=False)
            pickle.dump([dict(pid=r["pid"], day=r["day"], pmf_h=list(map(float, H[i])), pmf_t=list(map(float, T[i])), h=r["h"], tb=r["tb"]) for i, r in enumerate(S)], tmp); tmp.close()
            ktmp = tempfile.NamedTemporaryFile(suffix=".pkl", delete=False); pickle.dump([], ktmp); ktmp.close()
            P, cen = run_ma1.pairs(types.SimpleNamespace(props=a.props, k1=ktmp.name, hb1=tmp.name, chadwick=a.chadwick), "close")
            os.unlink(tmp.name); os.unlink(ktmp.name)
            for mk in ("batter_hits", "batter_total_bases"):
                Q = [p for p in P if p["mk"] == mk]
                for p in Q:
                    p["p_m"] = p["z"]; p["p_b"] = 0.3 * p["z"] + 0.7 * p["p_dk"]
                ys = [p["y"] for p in Q]
                by = collections.defaultdict(list)
                for p in Q:
                    by[p["day"]].append(p)
                blk = dict(n=len(Q), ll_independent=round(ek.logloss([p["p_m"] for p in Q], ys), 5), ll_dk=round(ek.logloss([p["p_dk"] for p in Q], ys), 5),
                           ll_blend_30_70=round(ek.logloss([p["p_b"] for p in Q], ys), 5))
                for m in ("m", "b"):
                    pt, lo, hi = ek.day_block_bootstrap(by, lambda L: ek.logloss([x["p_" + m] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_dk"] for x in L], [x["y"] for x in L]))
                    blk[f"ll_{'independent' if m == 'm' else 'blend'}_minus_dk"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
                top = sorted(Q, key=lambda p: -abs(p["p_m"] - p["p_dk"]))[:max(1, len(Q) // 10)]
                ty = [p["y"] for p in top]
                blk["top_decile_disagreement"] = dict(n=len(top), mean_p_model=round(sum(p["p_m"] for p in top) / len(top), 4), mean_p_dk=round(sum(p["p_dk"] for p in top) / len(top), 4),
                                                      realized_over=round(sum(ty) / len(ty), 4), ll_model_minus_dk=round(ek.logloss([p["p_m"] for p in top], ty) - ek.logloss([p["p_dk"] for p in top], ty), 5))
                nb, pr = 0, 0.0
                for p in Q:
                    e = p["p_m"] - p["p_dk"]
                    if abs(e) >= 0.03:
                        nb += 1; pr += ek.profit(("W" if p["y"] else "L") if e > 0 else ("L" if p["y"] else "W"), p["po"] if e > 0 else p["pu"])
                blk["paper_bets_3pp"] = dict(n=nb, roi=round(pr / nb, 4) if nb else None)
                dk[f"{v}_{mk}"] = blk
    finally:
        ma1m.signal = orig
    res["dk_window_diagnostic"] = dk
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "hb2_results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
