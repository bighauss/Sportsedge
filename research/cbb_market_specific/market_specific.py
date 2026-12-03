"""Market-specific accuracy & residual distributions: FG spread, FG total, team totals (implied), 1H spread, 1H total.
Extra lines: JDSB123/ncaam-historical-data (The Odds API pre-commence snapshots, read from the odds-registry worker's normalized
parquet, READ ONLY). That repo has NO licence and the data is The Odds API's -> local research use only; nothing redistributed
or committed. DraftKings rows only (sportsbook == 'draftkings'); never consensus. Snapshot = last pre-commence snapshot, NOT a
certified close. Dev seasons only (2024-25, 2025-26 up to the snapshot file's end); spent holdout never loaded."""
import os, sys, json, collections, math
from datetime import date, datetime, timedelta
import numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_calibration_audit", "cbb_challenger_v22"):
    sys.path.insert(0, os.path.join(H, "..", p))
import challenger_v2 as c2, evaluate_v22 as e22

REG = "/workspace/odds_registry/odds_data/normalized/jdsb123_ncaam_oddsapi.parquet"


def dk_snapshots(path=REG):
    d = pd.read_parquet(path, columns=["season", "sportsbook", "is_consensus", "market", "period", "side", "line", "price_american",
                                       "timestamp_utc", "commence_utc", "home_team_id", "away_team_id", "source_event_id"])
    d = d[(d.sportsbook == "draftkings") & (~d.is_consensus) & d.season.isin([2025, 2026]) & d.market.isin(["spread", "total"])]
    d = d[d.timestamp_utc < d.commence_utc]  # strictly pre-commence
    d = d.sort_values("timestamp_utc").groupby(["source_event_id", "market", "period", "side"]).tail(1)
    out = {}
    for r in d.itertuples():
        key = (str(r.home_team_id), str(r.away_team_id), r.commence_utc[:10])
        e = out.setdefault(key, dict(commence=r.commence_utc))
        if r.market == "spread" and r.side == "home":
            e[f"{r.period}_spread_home"] = r.line; e[f"{r.period}_ts"] = r.timestamp_utc
        if r.market == "total" and r.side == "over":
            e[f"{r.period}_total"] = r.line
    return out


def dist(res):
    z = np.asarray(res, float)
    return dict(n=len(z), mean=round(float(z.mean()), 3), sd=round(float(z.std()), 3), mae=round(float(np.abs(z).mean()), 3),
                skew=round(float(((z - z.mean()) ** 3).mean() / z.std() ** 3), 3), ex_kurt=round(float(((z - z.mean()) ** 4).mean() / z.std() ** 4 - 3), 3),
                p_abs_gt_2sd=round(float((np.abs(z - z.mean()) > 2 * z.std()).mean()), 4))


def boot_diff(by, reps=2000):
    days = sorted(by); rng = np.random.default_rng(20261202); D = []
    for _ in range(reps):
        L = [z for j in rng.integers(0, len(days), len(days)) for z in by[days[j]]]
        D.append(np.mean([a for a, b in L]) - np.mean([b for a, b in L]))
    return [round(float(np.percentile(D, 2.5)), 4), round(float(np.percentile(D, 97.5)), 4)]


def main(data, outp):
    rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
    snap = dk_snapshots()
    # 1H model: v2.1 machinery with target h1 (walk-forward, weekly, prior games only), same cfg as v2.2 FG ratings
    cfg = c2.Cfg(lam=0.5, rho=0.8, lam_no_prior=0.1, refit_days=7, target="h1")
    h1 = {g["id"]: (hp, ap) for g, hp, ap, _ in c2.walk_forward(rows, cfg, {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})}
    fgc = c2.Cfg(lam=0.5, rho=0.8, lam_no_prior=0.1, refit_days=7)
    fg = {g["id"]: (hp, ap) for g, hp, ap, _ in c2.walk_forward(rows, fgc, {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})}
    res = {}; match = collections.Counter(); xc = []
    M = collections.defaultdict(lambda: collections.defaultdict(list))
    for g in rows:
        s = None
        for dd in (0, -1):  # ESPN US date vs UTC commence date
            k = (g["home"], g["away"], (g["d"] + timedelta(days=-dd)).isoformat())
            if k in snap: s = snap[k]; break
        match[(g["season"], s is not None)] += 1
        if s is None or g["id"] not in fg:
            continue
        seg = f"{g['season']}"
        am, at = g["hs"] - g["as_"], g["hs"] + g["as_"]
        mh, ma = fg[g["id"]]
        espn_dk = g.get("odds", {}).get("DraftKings", {}).get("close") if isinstance(g.get("odds"), dict) else None
        if s.get("fg_spread_home") is not None:
            M[seg]["fg_spread"].append((g["d"], abs(-s["fg_spread_home"] - am), abs((mh - ma) - am), am + s["fg_spread_home"]))
            if espn_dk and espn_dk.get("spread_home") is not None:
                xc.append(abs(espn_dk["spread_home"] - s["fg_spread_home"]))
        if s.get("fg_total") is not None:
            M[seg]["fg_total"].append((g["d"], abs(s["fg_total"] - at), abs((mh + ma) - at), at - s["fg_total"]))
            if s.get("fg_spread_home") is not None:
                kh = (s["fg_total"] - s["fg_spread_home"]) / 2; ka = (s["fg_total"] + s["fg_spread_home"]) / 2
                M[seg]["team_total_implied"].append((g["d"], abs(kh - g["hs"]), abs(mh - g["hs"]), g["hs"] - kh))
                M[seg]["team_total_implied"].append((g["d"], abs(ka - g["as_"]), abs(ma - g["as_"]), g["as_"] - ka))
        if g.get("h1_home") is not None and g["id"] in h1:
            hh, ha = h1[g["id"]]; a1 = g["h1_home"] - g["h1_away"]; t1 = g["h1_home"] + g["h1_away"]
            if s.get("h1_spread_home") is not None:
                M[seg]["h1_spread"].append((g["d"], abs(-s["h1_spread_home"] - a1), abs((hh - ha) - a1), a1 + s["h1_spread_home"]))
            if s.get("h1_total") is not None:
                M[seg]["h1_total"].append((g["d"], abs(s["h1_total"] - t1), abs((hh + ha) - t1), t1 - s["h1_total"]))
    res["join"] = {f"{k[0]}_{'matched' if k[1] else 'unmatched'}": v for k, v in sorted(match.items())}
    res["espn_dk_close_vs_snapshot_spread_absdiff"] = dict(n=len(xc), mean=float(np.mean(xc)) if xc else None,
                                                           share_equal=float(np.mean([x == 0 for x in xc])) if xc else None,
                                                           share_le_1=float(np.mean([x <= 1 for x in xc])) if xc else None)
    for seg, mk in M.items():
        for m, L in mk.items():
            by = collections.defaultdict(list)
            for d, em, eo, r in L: by[d].append((eo, em))
            res[f"{seg}_{m}"] = dict(n=len(L), dk_snapshot_mae=round(float(np.mean([x[1] for x in L])), 3), model_mae=round(float(np.mean([x[2] for x in L])), 3),
                                     model_minus_dk_ci95=boot_diff(by), market_residual_distribution=dist([x[3] for x in L]))
    json.dump(res, open(outp, "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
