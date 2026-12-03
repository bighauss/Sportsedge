"""python -m research.proj_challengers.cbb_team_totals.run_tt1 --odds PARQUET --sched-dir D1 --sched-dir D2 --out DIR"""
import argparse, collections, json, math, os
from datetime import date, timedelta

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.cbb_xbook import run_xb1 as X
from research.proj_challengers.cbb_team_totals import tt1

TEST = (2024, 2025, 2026)


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--odds", required=True); ap.add_argument("--sched-dir", action="append", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ev = X.load_snapshots(a.odds)
    ek.guard_spent("CBB", [date.fromisoformat(e["commence"][:10]) for e in ev.values()])
    res = X.load_results(a.sched_dir)
    ek.guard_spent("CBB", [date.fromisoformat(k[2]) for k in res])
    games = []
    for e in ev.values():
        b = e["books"].get(("spread", "fg"), {}).get("draftkings"); t = e["books"].get(("total", "fg"), {}).get("draftkings")
        if not b or not t or "home" not in b or "over" not in t:
            continue
        d0 = date.fromisoformat(e["commence"][:10]); out = None
        for k in (0, -1, 1):
            out = res.get((e["home"], e["away"], (d0 + timedelta(days=k)).isoformat()))
            if out:
                break
        if not out:
            continue
        games.append((d0, e["season"], float(t["over"][0]), float(b["home"][0]), out[0], out[1]))
    games.sort()
    acc = collections.defaultdict(lambda: [0.0, 0])
    rows = []
    for day in sorted({g[0] for g in games}):
        todays = [g for g in games if g[0] == day]
        for d0, season, tot, hs, hp, apts in todays:
            s, n = acc[season]
            c = tt1.skew_correction(s, n)
            htt, att = tt1.implied_team_totals(tot, hs)
            for line, act in ((htt, hp), (att, apts)):
                rows.append(dict(season=season, day=d0, raw=line, adj=line + c / 2, y=act))
        for d0, season, tot, hs, hp, apts in todays:
            acc[season][0] += (hp + apts) - tot; acc[season][1] += 1
    out = dict(schema="tt1-results-v1", status="PAPER / 0u / NON_COUNTED", n_games=len(games), seasons={})
    def blk(R):
        by = collections.defaultdict(list)
        for r in R:
            by[r["day"]].append(r)
        mse = lambda L, k: sum((x[k] - x["y"]) ** 2 for x in L) / len(L)
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: math.sqrt(mse(L, "adj")) - math.sqrt(mse(L, "raw")))
        return dict(n=len(R), rmse_raw=round(math.sqrt(mse(R, "raw")), 4), rmse_tt1=round(math.sqrt(mse(R, "adj")), 4),
                    rmse_diff_ci=[round(pt, 4), round(lo, 4), round(hi, 4)],
                    mae_raw=round(sum(abs(r["raw"] - r["y"]) for r in R) / len(R), 4), mae_tt1=round(sum(abs(r["adj"] - r["y"]) for r in R) / len(R), 4),
                    bias_raw=round(sum(r["y"] - r["raw"] for r in R) / len(R), 4), bias_tt1=round(sum(r["y"] - r["adj"] for r in R) / len(R), 4))
    for s in sorted({r["season"] for r in rows}):
        out["seasons"][str(s)] = blk([r for r in rows if r["season"] == s])
    pooled = blk([r for r in rows if r["season"] in TEST])
    out["test_pooled"] = pooled
    wins = sum(out["seasons"][str(s)]["rmse_tt1"] < out["seasons"][str(s)]["rmse_raw"] for s in TEST if str(s) in out["seasons"])
    out["verdict"] = "PASS (projection only)" if (pooled["rmse_diff_ci"][2] < 0 and wins >= 2 and abs(pooled["bias_tt1"]) < abs(pooled["bias_raw"])) else "REJECT"
    os.makedirs(a.out, exist_ok=True)
    json.dump(out, open(os.path.join(a.out, "tt1_results.json"), "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
