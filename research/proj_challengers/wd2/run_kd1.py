"""WD2 A (K1 ablation) + B (KD1). Aggregate output only.
python -m research.proj_challengers.wd2.run_kd1 --statcast-dir DIR --props P --hb1 PKL --chadwick DIR --out DIR"""
import argparse, collections, json, math, os, pickle, tempfile, types
from datetime import date

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_pitcher_k import k1
from research.proj_challengers.wd2 import kd1

K_EVENTS = {"strikeout", "strikeout_double_play"}
POST = {"F", "D", "L", "W"}
LADDER = (3.5, 4.5, 5.5, 6.5, 7.5)
WINDOW_FROM = date(2026, 9, 14)


def tables(path):
    cols = ["game_pk", "game_date", "game_type", "pitcher", "events", "inning_topbot", "home_team", "away_team", "at_bat_number"]
    d = pd.read_parquet(path, columns=cols)
    d = d[d.game_type.isin({"R"} | POST) & d.events.notna() & (d.events != "truncated_pa")].copy()
    d["fld_team"] = d.home_team.where(d.inning_topbot == "Top", d.away_team)
    d["bat_team"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
    d["k"] = d.events.isin(K_EVENTS).astype(int)
    d["game_date"] = pd.to_datetime(d.game_date).dt.date
    first = d.sort_values("at_bat_number").groupby(["game_pk", "fld_team"]).pitcher.first().rename("starter")
    pg = d.groupby(["game_pk", "game_date", "game_type", "fld_team", "bat_team", "pitcher"]).agg(bf=("k", "size"), k=("k", "sum")).reset_index()
    pg = pg.merge(first.reset_index(), on=["game_pk", "fld_team"])
    pg["is_start"] = pg.pitcher == pg.starter
    return pg


def inputs(statcast_dir):
    """Exactly K1's state machine on regular-season games; postseason starts are predicted but never update state."""
    pg = pd.concat([tables(os.path.join(statcast_dir, f"mlb_statcast_{y}.parquet")).assign(season=y) for y in (2023, 2024, 2025, 2026)])
    pg = pg.sort_values(["game_date", "game_pk"])
    lg = dict(k=0, pa=0, sbf=0, sn=0)
    pit_season = collections.defaultdict(lambda: [0, 0]); opp_season = collections.defaultdict(lambda: [0, 0])
    pit_starts = collections.defaultdict(list)
    recs = []
    for day, g in pg.groupby("game_date", sort=True):
        season = int(g.season.iloc[0])
        if lg["pa"] > 0 and lg["sn"] > 0:
            L = lg["k"] / lg["pa"]; Lbf = lg["sbf"] / lg["sn"]
            for r in g[g.is_start].itertuples(index=False):
                ck, cbf = pit_season[(season, r.pitcher)]
                pk, pbf = pit_season[(season - 1, r.pitcher)]
                prior = k1.pitcher_prior(pk, pbf, L)
                ok, opa = opp_season[(season, r.bat_team)]
                recs.append(dict(season=season, day=day, gtype=r.game_type, k=int(r.k), pid=int(r.pitcher), gpk=int(r.game_pk),
                                 L=L, Lbf=Lbf, prate=k1.pitcher_rate(ck, cbf, prior), prate_noprior=k1.pitcher_rate(ck, cbf, L),
                                 orate=k1.opp_rate(ok, opa, L), ebf=k1.expected_bf([b for (s, b, _) in pit_starts[r.pitcher]], Lbf)))
        for r in g[g.game_type == "R"].itertuples(index=False):
            pit_season[(season, r.pitcher)][0] += r.k; pit_season[(season, r.pitcher)][1] += r.bf
            opp_season[(season, r.bat_team)][0] += r.k; opp_season[(season, r.bat_team)][1] += r.bf
            lg["k"] += r.k; lg["pa"] += r.bf
            if r.is_start:
                pit_starts[r.pitcher].append((season, int(r.bf), int(r.k))); lg["sbf"] += r.bf; lg["sn"] += 1
    return recs


def rate_full(s):
    return kd1.log5(s["prate"], s["orate"], s["L"])


VARIANTS = {
    "V0_full": lambda s: kd1.k_pmf(s["ebf"], rate_full(s)),
    "V1_no_opp": lambda s: kd1.k_pmf(s["ebf"], s["prate"]),
    "V2_no_prev_prior": lambda s: kd1.k_pmf(s["ebf"], kd1.log5(s["prate_noprior"], s["orate"], s["L"])),
    "V3_no_pitcher": lambda s: kd1.k_pmf(s["ebf"], s["orate"]),
    "V4_league_bf": lambda s: kd1.k_pmf(s["Lbf"], rate_full(s)),
    "V5_poisson": lambda s: kd1.poisson_pmf(kd1.mean_of(kd1.k_pmf(s["ebf"], rate_full(s)))),
}


def ladder_ll(pmf, k):
    return sum(-math.log(min(max(kd1.p_over(pmf, x) if k > x else 1 - kd1.p_over(pmf, x), 1e-12), 1)) for x in LADDER) / len(LADDER)


def block(S, a, b):
    by = collections.defaultdict(list)
    for s in S:
        by[s["day"]].append(s)
    out = dict(n=len(S), logscore_a=round(sum(s["ls_" + a] for s in S) / len(S), 5), logscore_b=round(sum(s["ls_" + b] for s in S) / len(S), 5))
    if len(by) >= 5:
        for m in ("ls", "ll"):
            pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(x[f"{m}_{a}"] - x[f"{m}_{b}"] for x in L) / len(L))
            out[f"{m}_diff_{a}_minus_{b}"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("statcast_dir", "props", "hb1", "chadwick", "out"):
        ap.add_argument("--" + k.replace("_", "-"), dest=k, required=True)
    a = ap.parse_args(argv)
    R = inputs(a.statcast_dir)
    res = dict(schema="wd2-kd1-v1", status="PAPER / 0u / NON_COUNTED", n_starts=len(R))
    fit = [s for s in R if s["season"] == 2024 and s["gtype"] == "R"]
    c, sd, phi, sc = kd1.fit_stagewise(fit, rate_full)
    res["kd1_fit_2024"] = dict(n=len(fit), c=c, sd=sd, phi=(None if math.isinf(phi) else phi), mean_logscore=round(sc, 5))
    pm = dict(VARIANTS)
    pm["KD1"] = lambda s: kd1.k_pmf(s["ebf"], min(max(rate_full(s) * c, 1e-4), 0.9999), sd, phi)
    sets = {"2025": lambda s: s["season"] == 2025 and s["gtype"] == "R", "2026": lambda s: s["season"] == 2026 and s["gtype"] == "R",
            "post2026": lambda s: s["season"] == 2026 and s["gtype"] in POST}
    E = [s for s in R if any(f(s) for f in sets.values()) or s["day"] >= WINDOW_FROM]
    for s in E:
        for name, f in pm.items():
            p = f(s)
            s["ls_" + name] = kd1.log_score(p, s["k"]); s["ll_" + name] = ladder_ll(p, s["k"])
            if name in ("V0_full", "KD1"):
                s["mean_" + name] = kd1.mean_of(p); s["var_" + name] = kd1.var_of(p)
                if s["day"] >= WINDOW_FROM and s["gtype"] == "R":
                    s["pmf_" + name] = list(map(float, p))
    for nm, f in sets.items():
        S = [s for s in E if f(s)]
        res[nm] = {name: block(S, name, "V0_full") for name in pm if name != "V0_full"}
        res[nm]["dispersion_ratio"] = {m: round(sum((s["k"] - s["mean_" + m]) ** 2 for s in S) / sum(s["var_" + m] for s in S), 4) for m in ("V0_full", "KD1")}
        res[nm]["mae_V0_sanity_vs_K1"] = round(sum(abs(s["k"] - s["mean_V0_full"]) for s in S) / len(S), 4)
        res[nm]["mean_k_obs_minus_pred"] = {m: round(sum(s["k"] - s["mean_" + m] for s in S) / len(S), 4) for m in ("V0_full", "KD1")}
    v = res
    passed = all(v[y]["KD1"]["ls_diff_KD1_minus_V0_full"][2] < 0 for y in ("2025", "2026")) and v["post2026"]["KD1"]["logscore_a"] < v["post2026"]["KD1"]["logscore_b"]
    res["kd1_projection_verdict"] = "PASS (projection only)" if passed else "REJECT"
    # DK window (diagnostic): independent vs market vs fixed blend, plus top-decile disagreement audit
    from research.proj_challengers.mlb_market_anchor import run_ma1
    import research.proj_challengers.mlb_market_anchor.ma1 as ma1m
    W = [s for s in E if "pmf_V0_full" in s]
    dk = {}
    orig = ma1m.signal
    ma1m.signal = lambda pm_, pdk: pm_
    try:
        for name in ("V0_full", "KD1"):
            tmp = tempfile.NamedTemporaryFile(suffix=".pkl", delete=False)
            pickle.dump([dict(pid=s["pid"], day=s["day"], pmf=s["pmf_" + name], k=s["k"]) for s in W], tmp); tmp.close()
            P, cen = run_ma1.pairs(types.SimpleNamespace(props=a.props, k1=tmp.name, hb1=a.hb1, chadwick=a.chadwick), "close")
            P = [p for p in P if p["mk"] == "pitcher_strikeouts"]
            for p in P:
                p["p_m"] = p.pop("z"); p["p_b"] = 0.3 * p["p_m"] + 0.7 * p["p_dk"]
            by = collections.defaultdict(list)
            for p in P:
                by[p["day"]].append(p)
            ys = [p["y"] for p in P]
            blk = dict(n=len(P), ll_independent=round(ek.logloss([p["p_m"] for p in P], ys), 5), ll_dk=round(ek.logloss([p["p_dk"] for p in P], ys), 5),
                       ll_blend_30_70=round(ek.logloss([p["p_b"] for p in P], ys), 5),
                       bias_independent=round(sum(p["p_m"] for p in P) / len(P) - sum(ys) / len(P), 4))
            for m in ("m", "b"):
                pt, lo, hi = ek.day_block_bootstrap(by, lambda L: ek.logloss([x["p_" + m] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_dk"] for x in L], [x["y"] for x in L]))
                blk[f"ll_{'independent' if m == 'm' else 'blend'}_minus_dk"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
            top = sorted(P, key=lambda p: -abs(p["p_m"] - p["p_dk"]))[:max(1, len(P) // 10)]
            ty = [p["y"] for p in top]
            blk["top_decile_disagreement"] = dict(n=len(top), mean_p_model=round(sum(p["p_m"] for p in top) / len(top), 4),
                                                  mean_p_dk=round(sum(p["p_dk"] for p in top) / len(top), 4), realized_over=round(sum(ty) / len(ty), 4),
                                                  ll_model_minus_dk=round(ek.logloss([p["p_m"] for p in top], ty) - ek.logloss([p["p_dk"] for p in top], ty), 5))
            bets = collections.defaultdict(list)
            for p in P:
                e = p["p_m"] - p["p_dk"]
                if e >= 0.03:
                    bets[p["day"]].append(ek.profit("W" if p["y"] else "L", p["po"]))
                elif -e >= 0.03:
                    bets[p["day"]].append(ek.profit("L" if p["y"] else "W", p["pu"]))
            nb = sum(len(x) for x in bets.values())
            blk["paper_bets_3pp"] = dict(n=nb, roi=round(sum(sum(x) for x in bets.values()) / nb, 4) if nb else None)
            dk[name] = blk
            os.unlink(tmp.name)
    finally:
        ma1m.signal = orig
    res["dk_window_diagnostic"] = dk
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "kd1_results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
