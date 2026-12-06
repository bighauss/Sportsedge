"""W1: weather adjustment for game totals on top of frozen E1 (research/nfl_epa, params_e1_20261206.json).

Features (0 indoors: roof dome/closed): wind_x = max(wind_mph - 10, 0); cold_x = max(40 - temp_f, 0);
precip = 1 if the conditions text names rain/snow/showers/drizzle/storm/sleet (not 'chance'/'no rain').
Outdoor game with missing temp or wind -> WEATHER_MISSING, adjustment 0 (recorded, never imputed).
Fit on TRAIN 2018-22 (weeks >= 3): (total - E1_total) = a0 + bw*wind_x + bc*cold_x + bp*precip, OLS.
E1W_total = E1_total + a0 + bw*wind_x + bc*cold_x + bp*precip.
DEV 2023-25 (descriptive): RMSE E1W vs E1 vs closing total_line; and does weather explain the closing line's total
error out of sample (same features fitted on TRAIN residuals vs total_line)?
LEAKAGE NOTE: historical features are nflverse kickoff observations, not forecasts made before the game. Forward use
takes NWS forecasts captured before kickoff, which are noisier, so historical gains are an upper bound.
PAPER / 0u.
"""
import json
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), "..", "nfl_epa"))
import epa_ratings as E  # frozen E1, read-only use

WET = re.compile(r"rain|snow|shower|drizzle|storm|sleet|flurr", re.I)
NOT_WET = re.compile(r"chance|no rain|0%", re.I)


def wx_hist(pbp_paths):
    w = pd.concat([pd.read_parquet(p, columns=["game_id", "weather"]) for p in pbp_paths]).drop_duplicates("game_id")
    return dict(zip(w.game_id, w.weather.fillna("")))


def feats(roof, temp, wind, text):
    if roof in ("dome", "closed"):
        return 0.0, 0.0, 0.0, "INDOOR"
    if pd.isna(temp) or pd.isna(wind):
        return 0.0, 0.0, 0.0, "WEATHER_MISSING"
    wet = 1.0 if (WET.search(text or "") and not NOT_WET.search(text or "")) else 0.0
    return max(float(wind) - 10, 0.0), max(40 - float(temp), 0.0), wet, "OK"


def build(games, tg, P, seasons, wtxt):
    F = E.features(games, tg, P["lam"], P["w_prev"], seasons)
    _, t = E.predict(F, P)
    F["e1_total"] = t
    g = games.set_index("game_id")
    X = [feats(g.at[i, "roof"], g.at[i, "temp"], g.at[i, "wind"], wtxt.get(i, "")) for i in F.game_id]
    F["wind_x"], F["cold_x"], F["precip"], F["wx_status"] = zip(*X)
    return F


def main(pbp, games_path, params, out):
    P = json.load(open(params))
    games = E.load_games(games_path); games = games[games.result.notna()]
    tg = E.load_pbp(pbp); wtxt = wx_hist(pbp)
    tr = build(games, tg, P, E.TRAIN, wtxt)
    dv = build(games, tg, P, E.DEV, wtxt)
    A = lambda F: np.c_[np.ones(len(F)), F.wind_x, F.cold_x, F.precip]
    b, *_ = np.linalg.lstsq(A(tr), tr.total - tr.e1_total, rcond=None)
    params_w = dict(model="W1_weather_totals_on_E1", a0=round(float(b[0]), 4), b_wind=round(float(b[1]), 4),
                    b_cold=round(float(b[2]), 4), b_precip=round(float(b[3]), 4), n_train=len(tr),
                    train_status=tr.wx_status.value_counts().to_dict())
    dvl = dv[dv.total_line.notna()].reset_index(drop=True)
    e1w = dvl.e1_total + A(dvl) @ b
    rm = lambda e: round(float(np.sqrt(np.mean(np.square(e)))), 3)
    # market residual: does weather explain total - total_line out of sample?
    trl = tr[tr.total_line.notna()]
    bm, *_ = np.linalg.lstsq(A(trl), trl.total - trl.total_line, rcond=None)
    res = dvl.total - dvl.total_line
    pred = A(dvl) @ bm
    out_d = dict(status="W1_DEV_DESCRIPTIVE_NFLVERSE_LINES_NOT_DRAFTKINGS", params=params_w, n_dev=len(dvl),
                 dev_status=dvl.wx_status.value_counts().to_dict(),
                 e1w_total_rmse=rm(dvl.total - e1w), e1_total_rmse=rm(dvl.total - dvl.e1_total),
                 line_total_rmse=rm(res),
                 outdoor_bad_weather_n=int(((dvl.wind_x > 0) | (dvl.cold_x > 0) | (dvl.precip > 0)).sum()),
                 market_residual_train_coefs=[round(float(x), 4) for x in bm],
                 market_residual_dev_oos_r2_vs_zero=round(1 - float(np.sum((res - pred) ** 2)) / float(np.sum(res ** 2)), 4),
                 leakage_note="historical weather = kickoff observations; forward = pre-kickoff NWS forecasts")
    json.dump(params_w, open(out.replace(".json", "_params.json"), "w"), indent=1)
    json.dump(out_d, open(out, "w"), indent=1)
    print(json.dumps(out_d, indent=1))


if __name__ == "__main__":
    main(sys.argv[1].split(","), sys.argv[2], sys.argv[3], sys.argv[4])
