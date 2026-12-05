"""Local runner for K1 (reads local statcast parquet, never committed). Writes aggregate results only.
python -m research.proj_challengers.mlb_pitcher_k.run_k1 --statcast-dir DIR --out DIR"""
import argparse, collections, json, math, os
from datetime import date

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_pitcher_k import k1

K_EVENTS = {"strikeout", "strikeout_double_play"}
EXCLUDE_EVENTS = {"truncated_pa"}
KEEP_PMF_FROM = date(2026, 9, 14)  # MK1 market-test window only


def per_game_tables(path):
    cols = ["game_pk", "game_date", "game_type", "pitcher", "batter", "events", "inning_topbot", "home_team", "away_team",
            "at_bat_number"]
    d = pd.read_parquet(path, columns=cols)
    d = d[(d.game_type == "R") & d.events.notna() & ~d.events.isin(EXCLUDE_EVENTS)]
    d["fld_team"] = d.home_team.where(d.inning_topbot == "Top", d.away_team)
    d["bat_team"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
    d["k"] = d.events.isin(K_EVENTS).astype(int)
    d["game_date"] = pd.to_datetime(d.game_date).dt.date
    first = d.sort_values("at_bat_number").groupby(["game_pk", "fld_team"]).pitcher.first().rename("starter")
    pg = d.groupby(["game_pk", "game_date", "fld_team", "bat_team", "pitcher"]).agg(bf=("k", "size"), k=("k", "sum")).reset_index()
    pg = pg.merge(first.reset_index(), on=["game_pk", "fld_team"])
    pg["is_start"] = pg.pitcher == pg.starter
    return pg


def run(statcast_dir, out_dir):
    tabs = []
    for y in (2023, 2024, 2025, 2026):
        p = os.path.join(statcast_dir, f"mlb_statcast_{y}.parquet")
        t = per_game_tables(p); t["season"] = y; tabs.append(t)
    pg = pd.concat(tabs).sort_values(["game_date", "game_pk"])
    # running state, updated only after each date is fully evaluated (strictly prior-date information)
    lg = dict(k=0, pa=0, sbf=0, sn=0)
    pit_season = collections.defaultdict(lambda: [0, 0])  # (season,pitcher)->[k,bf]
    opp_season = collections.defaultdict(lambda: [0, 0])  # (season,team)->[k,pa]
    pit_starts = collections.defaultdict(list)  # pitcher -> list of (season, bf, k)
    recs = []
    for day, g in pg.groupby("game_date", sort=True):
        season = int(g.season.iloc[0])
        if lg["pa"] > 0 and lg["sn"] > 0:
            L = lg["k"] / lg["pa"]; Lbf = lg["sbf"] / lg["sn"]
            for r in g[g.is_start].itertuples(index=False):
                ck, cbf = pit_season[(season, r.pitcher)]
                pk, pbf = pit_season[(season - 1, r.pitcher)]
                prior = k1.pitcher_prior(pk, pbf, L)
                prate = k1.pitcher_rate(ck, cbf, prior)
                ok, opa = opp_season[(season, r.bat_team)]
                orate = k1.opp_rate(ok, opa, L)
                kr = k1.log5(prate, orate, L)
                bfs = [b for (s, b, _) in pit_starts[r.pitcher]]
                ebf = k1.expected_bf(bfs, Lbf)
                pmf = k1.k_pmf(ebf, kr)
                pmf_b1 = k1.k_pmf(ebf, prate)
                cur = [kk for (s, _, kk) in pit_starts[r.pitcher] if s == season]
                prev = [kk for (s, _, kk) in pit_starts[r.pitcher] if s == season - 1]
                b0 = sum(cur) / len(cur) if cur else (sum(prev) / len(prev) if prev else Lbf * L)
                recs.append(dict(season=season, day=day, k=int(r.k), m_k1=k1.mean_of(pmf), m_b1=k1.mean_of(pmf_b1), m_b0=b0,
                                 p_k1=[k1.p_over(pmf, x) for x in k1.LADDER], p_b1=[k1.p_over(pmf_b1, x) for x in k1.LADDER],
                                 p_b0=[k1.p_over(k1.poisson_pmf(b0), x) for x in k1.LADDER],
                                 gpk=int(r.game_pk), pid=int(r.pitcher),
                                 pmf=(pmf if day >= KEEP_PMF_FROM else None)))
        for r in g.itertuples(index=False):
            pit_season[(season, r.pitcher)][0] += r.k; pit_season[(season, r.pitcher)][1] += r.bf
            opp_season[(season, r.bat_team)][0] += r.k; opp_season[(season, r.bat_team)][1] += r.bf
            lg["k"] += r.k; lg["pa"] += r.bf
            if r.is_start:
                pit_starts[r.pitcher].append((season, int(r.bf), int(r.k))); lg["sbf"] += r.bf; lg["sn"] += 1
    return recs


def summarize(recs, seasons):
    R = [r for r in recs if r["season"] in seasons]
    by = collections.defaultdict(list)
    for r in R:
        by[r["day"]].append(r)
    out = dict(n_starts=len(R))
    for m in ("k1", "b1", "b0"):
        out[f"mae_{m}"] = round(sum(abs(r[f"m_{m}"] - r["k"]) for r in R) / len(R), 4)
        out[f"rmse_{m}"] = round(math.sqrt(sum((r[f"m_{m}"] - r["k"]) ** 2 for r in R) / len(R)), 4)
    for a, b in (("k1", "b0"), ("k1", "b1")):
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(abs(x[f"m_{a}"] - x["k"]) - abs(x[f"m_{b}"] - x["k"]) for x in L) / len(L))
        out[f"mae_diff_{a}_minus_{b}"] = [round(pt, 4), round(lo, 4), round(hi, 4)]
    out["ladder"] = {}
    allp, ally = [], []
    for i, line in enumerate(k1.LADDER):
        ys = [1 if r["k"] > line else 0 for r in R]
        row = dict(base_rate=round(sum(ys) / len(ys), 4))
        for m in ("k1", "b1", "b0"):
            ps = [r[f"p_{m}"][i] for r in R]
            row[f"logloss_{m}"] = round(ek.logloss(ps, ys), 5); row[f"brier_{m}"] = round(ek.brier(ps, ys), 5)
        out["ladder"][str(line)] = row
        allp += [r["p_k1"][i] for r in R]; ally += ys
    cal = ek.calibration(allp, ally)
    out["calib_k1"] = dict(slope=round(cal["slope"], 3), intercept=round(cal["intercept"], 3),
                           bins=[(round(a, 3), round(b, 3), n) for a, b, n in cal["bins"]])
    return out


def verdict(per_season, pooled):
    c1 = all(s["mae_diff_k1_minus_b0"][2] < 0 for s in per_season.values())
    c2 = all(v["logloss_k1"] < v["logloss_b0"] for v in pooled["ladder"].values())
    c3 = 0.9 <= pooled["calib_k1"]["slope"] <= 1.1
    opp = pooled["mae_diff_k1_minus_b1"][2] < 0
    return dict(c1_mae_ci_both_seasons=c1, c2_logloss_all_lines=c2, c3_calibration=c3,
                verdict="PASS (projection only; no market evidence)" if (c1 and c2 and c3) else "REJECT",
                opponent_term="KEEP" if opp else "DROP")


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--statcast-dir", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    recs = run(a.statcast_dir, a.out)
    res = dict(schema="k1-results-v1", status="PAPER / 0u / NON_COUNTED", reported_2024=summarize(recs, (2024,)),
               test_2025=summarize(recs, (2025,)), test_2026=summarize(recs, (2026,)), test_pooled=summarize(recs, (2025, 2026)))
    res["verdict"] = verdict({"2025": res["test_2025"], "2026": res["test_2026"]}, res["test_pooled"])
    os.makedirs(a.out, exist_ok=True)
    import pickle
    pickle.dump([r for r in recs if r.get("pmf") is not None], open(os.path.join(a.out, "k1_window_pmfs.pkl"), "wb"))
    json.dump(res, open(os.path.join(a.out, "k1_results.json"), "w"), indent=1, default=str)
    print(json.dumps({k: (v if k == "verdict" else {kk: vv for kk, vv in v.items() if kk != "ladder" and kk != "calib_k1"}) for k, v in res.items() if isinstance(v, dict)}, indent=1, default=str))


if __name__ == "__main__":
    main()
