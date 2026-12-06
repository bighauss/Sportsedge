"""W1 reproducibility bundle + ablation (answers Perplexity audit, #57 7459938169 / 7459984328). PAPER / 0u.

Writes per-game TRAIN and DEV rows (nflverse only; lines are NFLVERSE_NOT_DRAFTKINGS) with E1, intercept-only and E1W
totals, weather features and status, plus paired-error ablation on DEV with game-clustered and venue-clustered
bootstrap CIs (2,000 reps, seed 20261206). Uses the frozen W1 fit (results/w1_dev_20261206_params.json) and fits the
intercept-only comparator on TRAIN only. Nothing here refits W1.
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from w1_totals import build, wx_hist, E


def boot(diff, clusters, reps=2000, seed=20261206):
    rng = np.random.default_rng(seed)
    keys = np.unique(clusters)
    idx = {k: np.where(clusters == k)[0] for k in keys}
    out = []
    for _ in range(reps):
        s = rng.choice(keys, len(keys))
        rows = np.concatenate([idx[k] for k in s])
        out.append(diff[rows].mean())
    return [round(float(x), 4) for x in np.percentile(out, [2.5, 97.5])]


def main(pbp, games_path, e1_params, w1_params, out_csv, out_json):
    P = json.load(open(e1_params)); W = json.load(open(w1_params))
    games = E.load_games(games_path); games = games[games.result.notna()]
    tg = E.load_pbp(pbp); wtxt = wx_hist(pbp)
    tr = build(games, tg, P, E.TRAIN, wtxt).assign(split="TRAIN")
    dv = build(games, tg, P, E.DEV, wtxt).assign(split="DEV")
    a_only = float(np.mean(tr.total - tr.e1_total))  # intercept-only comparator, TRAIN fit
    D = pd.concat([tr, dv], ignore_index=True)
    g = games.set_index("game_id")
    D["home"] = [g.at[i, "home_team"] for i in D.game_id]; D["away"] = [g.at[i, "away_team"] for i in D.game_id]
    D["roof"] = [g.at[i, "roof"] for i in D.game_id]; D["stadium_id"] = [g.at[i, "stadium_id"] for i in D.game_id]
    D["e1_intercept_only"] = D.e1_total + a_only
    D["e1w_total"] = D.e1_total + W["a0"] + W["b_wind"] * D.wind_x + W["b_cold"] * D.cold_x + W["b_precip"] * D.precip
    D["line_source"] = "NFLVERSE_NOT_DRAFTKINGS"
    cols = ["split", "game_id", "season", "week", "home", "away", "stadium_id", "roof", "wx_status", "wind_x", "cold_x",
            "precip", "total", "total_line", "e1_total", "e1_intercept_only", "e1w_total", "line_source"]
    D[cols].round(4).to_csv(out_csv, index=False)

    d = D[(D.split == "DEV") & D.total_line.notna()].reset_index(drop=True)
    se = lambda p: (d.total - p) ** 2
    res = {}
    for name, a, b in (("E1W_minus_E1", d.e1w_total, d.e1_total), ("E1W_minus_intercept_only", d.e1w_total, d.e1_intercept_only),
                       ("intercept_only_minus_E1", d.e1_intercept_only, d.e1_total), ("E1W_minus_line", d.e1w_total, d.total_line)):
        diff = (se(a) - se(b)).to_numpy()  # paired squared-error difference; negative = first is better
        res[name] = dict(mean_sq_err_diff=round(float(diff.mean()), 3),
                         ci95_game_clustered=boot(diff, d.game_id.to_numpy()),
                         ci95_venue_clustered=boot(diff, d.stadium_id.astype(str).to_numpy()))
    bad = (d.wind_x > 0) | (d.cold_x > 0) | (d.precip > 0)
    sub = d[bad]
    diff_b = ((sub.total - sub.e1w_total) ** 2 - (sub.total - sub.e1_intercept_only) ** 2).to_numpy()
    res["bad_weather_only_E1W_minus_intercept_only"] = dict(
        n_games=int(bad.sum()), n_venues=int(sub.stadium_id.nunique()), n_precip_games=int((d.precip > 0).sum()),
        mean_sq_err_diff=round(float(diff_b.mean()), 3),
        ci95_venue_clustered=boot(diff_b, sub.stadium_id.astype(str).to_numpy()))
    rm = lambda p: round(float(np.sqrt(np.mean((d.total - p) ** 2))), 3)
    doc = dict(status="W1_ABLATION_DEV_DESCRIPTIVE_NFLVERSE_NOT_DRAFTKINGS", n_dev=len(d), intercept_only_a=round(a_only, 4),
               dev_mean_total_minus_e1=round(float(np.mean(d.total - d.e1_total)), 4),
               rmse=dict(e1=rm(d.e1_total), intercept_only=rm(d.e1_intercept_only), e1w=rm(d.e1w_total), line=rm(d.total_line)),
               paired=res, note="mean_sq_err_diff < 0 favours the first model; CI excluding 0 = clear at 95% (no multiplicity correction)")
    json.dump(doc, open(out_json, "w"), indent=1)
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main(sys.argv[1].split(","), *sys.argv[2:7])
