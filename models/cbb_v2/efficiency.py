"""Strictly chronological opponent-adjusted efficiency, tempo, and Elo engine for CBB v2.

Zero look-ahead guarantee:
- Daily ridge opponent-adjusted ratings (AdjO, AdjD, AdjT) for any date D use ONLY
  completed games with game_date < D (and prior-season carry-over from season t-1).
- Chronological Elo updates strictly after recording each game's pre-game ratings.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

LG_OE = 104.5
LG_TEMPO = 67.5
HCA_INIT = 3.2


def estimate_possessions(
    fga: float, orb: float, tov: float, fta: float, ft_coeff: float = 0.475
) -> float:
    if not (np.isfinite(fga) and np.isfinite(orb) and np.isfinite(tov) and np.isfinite(fta)):
        return np.nan
    return max(30.0, float(fga - orb + tov + ft_coeff * fta))


def compute_game_possessions(df: pd.DataFrame, ft_coeff: float = 0.475) -> pd.DataFrame:
    """Add regulation-normalized game possessions and raw game PPP to games DataFrame."""
    out = df.copy()
    hp = (
        out["h_field_goals_attempted"]
        - out["h_offensive_rebounds"]
        + out["h_tov_used"]
        + ft_coeff * out["h_free_throws_attempted"]
    )
    ap = (
        out["a_field_goals_attempted"]
        - out["a_offensive_rebounds"]
        + out["a_tov_used"]
        + ft_coeff * out["a_free_throws_attempted"]
    )
    raw_poss = 0.5 * (hp + ap)
    raw_poss = raw_poss.where(raw_poss.between(35.0, 120.0), np.nan)
    # Normalize OT games to 40 regulation minutes for tempo estimation
    ot_scale = 40.0 / (40.0 + 5.0 * out["n_ot"].fillna(0).clip(lower=0, upper=6))
    out["game_poss"] = raw_poss
    out["game_poss_40"] = raw_poss * ot_scale
    out["h_ppp"] = 100.0 * out["home_score"] / raw_poss
    out["a_ppp"] = 100.0 * out["away_score"] / raw_poss
    return out


def _solve_ridge_day(
    records: List[Tuple[int, int, float, float, float, float, float]],
    n_teams: int,
    prior_o: np.ndarray,
    prior_d: np.ndarray,
    prior_t: np.ndarray,
    lg_oe: float,
    lg_tempo: float,
    lam_eff: float = 7.5,
    lam_tempo: float = 6.0,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Solve simultaneous ridge opponent-adjusted AdjO, AdjD, AdjT, and HCA on prior games only.

    records: list of (h_idx, a_idx, h_ppp, a_ppp, poss_40, is_home_float, weight)
    Model for offensive efficiency:
      h_ppp - lg_oe = O_h + D_a + hca_half * is_home
      a_ppp - lg_oe = O_a + D_h - hca_half * is_home
    where D_j is defensive points allowed above league average (lower = better defense).
    Model for tempo:
      poss_40 - lg_tempo = T_h + T_a
    """
    if not records:
        return prior_o.copy(), prior_d.copy(), prior_t.copy(), HCA_INIT / 2.0

    # Variables for efficiency: [O_0..O_{N-1}, D_0..D_{N-1}, hca_half] -> size 2N + 1
    p_eff = 2 * n_teams + 1
    A = np.zeros((p_eff, p_eff), dtype=np.float64)
    b = np.zeros(p_eff, dtype=np.float64)

    # Variables for tempo: [T_0..T_{N-1}] -> size N
    At = np.zeros((n_teams, n_teams), dtype=np.float64)
    bt = np.zeros(n_teams, dtype=np.float64)

    # Ridge priors centered at prior_o - lg_oe, prior_d - lg_oe, prior_t - lg_tempo
    idx = np.arange(n_teams)
    A[idx, idx] = lam_eff
    b[:n_teams] = lam_eff * (prior_o - lg_oe)
    A[n_teams + idx, n_teams + idx] = lam_eff
    b[n_teams : 2 * n_teams] = lam_eff * (prior_d - lg_oe)
    A[2 * n_teams, 2 * n_teams] = 5000.0
    b[2 * n_teams] = 5000.0 * 2.4

    At[idx, idx] = lam_tempo
    bt[:] = lam_tempo * (prior_t - lg_tempo)

    # Accumulate normal equations in vectorized numpy
    arr = np.asarray(records, dtype=np.float64)
    hi = arr[:, 0].astype(np.int64)
    ai = arr[:, 1].astype(np.int64)
    h_ppp = arr[:, 2] - lg_oe
    a_ppp = arr[:, 3] - lg_oe
    p40 = arr[:, 4] - lg_tempo
    ish = arr[:, 5]
    w = arr[:, 6]

    # Home offense vs Away defense: O_h + D_a + hca*ish = h_ppp
    valid_e = np.isfinite(h_ppp) & np.isfinite(a_ppp)
    if np.any(valid_e):
        hi_e, ai_e = hi[valid_e], ai[valid_e]
        hp_e, ap_e = h_ppp[valid_e], a_ppp[valid_e]
        ish_e, w_e = ish[valid_e], w[valid_e]
        hca_idx = 2 * n_teams

        # Home offense row
        np.add.at(A, (hi_e, hi_e), w_e)
        np.add.at(A, (n_teams + ai_e, n_teams + ai_e), w_e)
        np.add.at(A, (hi_e, n_teams + ai_e), w_e)
        np.add.at(A, (n_teams + ai_e, hi_e), w_e)
        np.add.at(A, (hi_e, hca_idx), w_e * ish_e)
        np.add.at(A, (hca_idx, hi_e), w_e * ish_e)
        np.add.at(A, (n_teams + ai_e, hca_idx), w_e * ish_e)
        np.add.at(A, (hca_idx, n_teams + ai_e), w_e * ish_e)
        A[hca_idx, hca_idx] += np.sum(w_e * ish_e * ish_e)
        np.add.at(b, hi_e, w_e * hp_e)
        np.add.at(b, n_teams + ai_e, w_e * hp_e)
        b[hca_idx] += np.sum(w_e * ish_e * hp_e)

        # Away offense row: O_a + D_h - hca*ish = a_ppp
        np.add.at(A, (ai_e, ai_e), w_e)
        np.add.at(A, (n_teams + hi_e, n_teams + hi_e), w_e)
        np.add.at(A, (ai_e, n_teams + hi_e), w_e)
        np.add.at(A, (n_teams + hi_e, ai_e), w_e)
        np.add.at(A, (ai_e, hca_idx), -w_e * ish_e)
        np.add.at(A, (hca_idx, ai_e), -w_e * ish_e)
        np.add.at(A, (n_teams + hi_e, hca_idx), -w_e * ish_e)
        np.add.at(A, (hca_idx, n_teams + hi_e), -w_e * ish_e)
        A[hca_idx, hca_idx] += np.sum(w_e * ish_e * ish_e)
        np.add.at(b, ai_e, w_e * ap_e)
        np.add.at(b, n_teams + hi_e, w_e * ap_e)
        b[hca_idx] += np.sum(-w_e * ish_e * ap_e)

    # Tempo normal equations: T_h + T_a = p40
    valid_t = np.isfinite(p40)
    if np.any(valid_t):
        hi_t, ai_t = hi[valid_t], ai[valid_t]
        p40_t, w_t = p40[valid_t], w[valid_t]
        np.add.at(At, (hi_t, hi_t), w_t)
        np.add.at(At, (ai_t, ai_t), w_t)
        np.add.at(At, (hi_t, ai_t), w_t)
        np.add.at(At, (ai_t, hi_t), w_t)
        np.add.at(bt, hi_t, w_t * p40_t)
        np.add.at(bt, ai_t, w_t * p40_t)

    sol_e = np.linalg.solve(A, b)
    sol_t = np.linalg.solve(At, bt)

    adjo = lg_oe + sol_e[:n_teams]
    adjd = lg_oe + sol_e[n_teams : 2 * n_teams]
    hca_half = float(sol_e[2 * n_teams])
    adjt = lg_tempo + sol_t
    return adjo, adjd, adjt, hca_half


def build_chronological_ratings(
    df: pd.DataFrame,
    prior_torvik: Optional[Dict[Tuple[int, str], Dict[str, float]]] = None,
    refit_every_days: int = 3,
    recency_halflife_days: float = 45.0,
) -> pd.DataFrame:
    """Compute strictly chronological Ridge AdjO/AdjD/AdjT + Elo for every game.

    For every game on date D, all ratings are computed strictly from games with date < D
    (and prior seasons' carry-over). Never peeks at same-day or future games.
    """
    from .data_layer import norm_team_name

    g = compute_game_possessions(df)
    g["game_day"] = g["tipoff_utc"].dt.floor("D")

    n = len(g)
    cols_out = {
        "h_adjo": np.full(n, LG_OE), "h_adjd": np.full(n, LG_OE), "h_adjt": np.full(n, LG_TEMPO),
        "a_adjo": np.full(n, LG_OE), "a_adjd": np.full(n, LG_OE), "a_adjt": np.full(n, LG_TEMPO),
        "h_adjo_rec": np.full(n, LG_OE), "h_adjd_rec": np.full(n, LG_OE),
        "a_adjo_rec": np.full(n, LG_OE), "a_adjd_rec": np.full(n, LG_OE),
        "h_elo": np.full(n, 1500.0), "a_elo": np.full(n, 1500.0),
        "h_games_played": np.zeros(n), "a_games_played": np.zeros(n),
        "h_pre_adjem_tv": np.full(n, np.nan), "a_pre_adjem_tv": np.full(n, np.nan),
        "h_pre_adjt_tv": np.full(n, np.nan), "a_pre_adjt_tv": np.full(n, np.nan),
        "h_sos": np.zeros(n), "a_sos": np.zeros(n),
        "ridge_hca_est": np.full(n, HCA_INIT),
        "lg_total_running": np.full(n, 142.0),
    }

    # Persistent cross-season state (regressed toward league mean each offseason)
    prev_adjo: Dict[int, float] = {}
    prev_adjd: Dict[int, float] = {}
    prev_adjt: Dict[int, float] = {}
    prev_lg_total: float = 142.0
    elo: Dict[int, float] = {}

    seasons = sorted(g["season"].unique())
    for season in seasons:
        s_mask = g["season"].values == season
        s_idx = np.where(s_mask)[0]
        s_df = g.iloc[s_idx]

        # All teams appearing in this season
        tids = sorted(set(s_df["home_id"].tolist()) | set(s_df["away_id"].tolist()))
        t2i = {tid: i for i, tid in enumerate(tids)}
        nt = len(tids)

        # Build team name lookup for prior-season Torvik matching
        tname: Dict[int, str] = {}
        for tid, loc, disp in zip(s_df["home_id"], s_df["home_location"], s_df["home_display_name"]):
            if tid not in tname:
                tname[int(tid)] = norm_team_name(loc if pd.notna(loc) else disp)
        for tid, loc, disp in zip(s_df["away_id"], s_df["away_location"], s_df["away_display_name"]):
            if tid not in tname:
                tname[int(tid)] = norm_team_name(loc if pd.notna(loc) else disp)

        # Off-season regression for priors (carry 55% of prior season efficiency, 65% tempo, 65% Elo)
        prior_o = np.full(nt, LG_OE, dtype=np.float64)
        prior_d = np.full(nt, LG_OE, dtype=np.float64)
        prior_t = np.full(nt, LG_TEMPO, dtype=np.float64)
        tv_adjem = np.full(nt, np.nan, dtype=np.float64)
        tv_adjt = np.full(nt, np.nan, dtype=np.float64)

        for tid, i in t2i.items():
            if tid in prev_adjo:
                prior_o[i] = LG_OE + 0.55 * (prev_adjo[tid] - LG_OE)
                prior_d[i] = LG_OE + 0.55 * (prev_adjd[tid] - LG_OE)
                prior_t[i] = LG_TEMPO + 0.65 * (prev_adjt[tid] - LG_TEMPO)
            if tid in elo:
                elo[tid] = 1500.0 + 0.65 * (elo[tid] - 1500.0)
            else:
                elo[tid] = 1500.0

            if prior_torvik is not None:
                tv = prior_torvik.get((int(season), tname.get(tid, "")))
                if tv is not None:
                    tv_adjem[i] = tv.get("pre_adjem", np.nan)
                    tv_adjt[i] = tv.get("pre_adjt", np.nan)
                    if tid not in prev_adjo and np.isfinite(tv.get("pre_adjoe", np.nan)) and np.isfinite(tv.get("pre_adjde", np.nan)):
                        prior_o[i] = LG_OE + 0.50 * (tv["pre_adjoe"] - LG_OE)
                        prior_d[i] = LG_OE + 0.50 * (tv["pre_adjde"] - LG_OE)
                    if tid not in prev_adjt and np.isfinite(tv.get("pre_adjt", np.nan)):
                        prior_t[i] = LG_TEMPO + 0.60 * (tv["pre_adjt"] - LG_TEMPO)

        cur_o = prior_o.copy()
        cur_d = prior_d.copy()
        cur_t = prior_t.copy()
        cur_o_rec = prior_o.copy()
        cur_d_rec = prior_d.copy()
        cur_hca_half = HCA_INIT / 2.0

        gp = np.zeros(nt, dtype=np.float64)
        opp_em_sum = np.zeros(nt, dtype=np.float64)

        # Accumulate past games for periodic ridge refits (stored with game day)
        past_games: List[Tuple[int, int, float, float, float, float, pd.Timestamp]] = []
        last_refit_day: Optional[pd.Timestamp] = None
        season_tot_sum = 0.0
        season_tot_n = 0.0

        # Process strictly day-by-day so all games on day D use ONLY games from days < D
        day_groups = s_df.groupby("game_day", sort=True)
        for day, day_df in day_groups:
            # Refit ridge ratings strictly from past_games (all have day_prev < day)
            if past_games and (
                last_refit_day is None or (day - last_refit_day).days >= refit_every_days
            ):
                recs_all = []
                recs_rec = []
                for hi, ai, hp, ap, p40, ish, d_prev in past_games:
                    age = max(0.0, float((day - d_prev).days))
                    w_std = 0.5 ** (age / 120.0)
                    w_rec = 0.5 ** (age / recency_halflife_days)
                    recs_all.append((hi, ai, hp, ap, p40, ish, w_std))
                    recs_rec.append((hi, ai, hp, ap, p40, ish, w_rec))
                cur_o, cur_d, cur_t, cur_hca_half = _solve_ridge_day(
                    recs_all, nt, prior_o, prior_d, prior_t, LG_OE, LG_TEMPO, lam_eff=7.5, lam_tempo=6.0
                )
                cur_o_rec, cur_d_rec, _, _ = _solve_ridge_day(
                    recs_rec, nt, prior_o, prior_d, prior_t, LG_OE, LG_TEMPO, lam_eff=5.5, lam_tempo=6.0
                )
                last_refit_day = day

            # Record pre-game features for every game on day
            for pos_idx, row in day_df.iterrows():
                hi = t2i[int(row["home_id"])]
                ai = t2i[int(row["away_id"])]
                cols_out["h_adjo"][pos_idx] = cur_o[hi]
                cols_out["h_adjd"][pos_idx] = cur_d[hi]
                cols_out["h_adjt"][pos_idx] = cur_t[hi]
                cols_out["a_adjo"][pos_idx] = cur_o[ai]
                cols_out["a_adjd"][pos_idx] = cur_d[ai]
                cols_out["a_adjt"][pos_idx] = cur_t[ai]
                cols_out["h_adjo_rec"][pos_idx] = cur_o_rec[hi]
                cols_out["h_adjd_rec"][pos_idx] = cur_d_rec[hi]
                cols_out["a_adjo_rec"][pos_idx] = cur_o_rec[ai]
                cols_out["a_adjd_rec"][pos_idx] = cur_d_rec[ai]
                cols_out["h_elo"][pos_idx] = elo[int(row["home_id"])]
                cols_out["a_elo"][pos_idx] = elo[int(row["away_id"])]
                cols_out["h_games_played"][pos_idx] = gp[hi]
                cols_out["a_games_played"][pos_idx] = gp[ai]
                cols_out["h_pre_adjem_tv"][pos_idx] = tv_adjem[hi]
                cols_out["a_pre_adjem_tv"][pos_idx] = tv_adjem[ai]
                cols_out["h_pre_adjt_tv"][pos_idx] = tv_adjt[hi]
                cols_out["a_pre_adjt_tv"][pos_idx] = tv_adjt[ai]
                cols_out["h_sos"][pos_idx] = opp_em_sum[hi] / gp[hi] if gp[hi] > 0 else 0.0
                cols_out["a_sos"][pos_idx] = opp_em_sum[ai] / gp[ai] if gp[ai] > 0 else 0.0
                cols_out["ridge_hca_est"][pos_idx] = 2.0 * cur_hca_half * (LG_TEMPO / 100.0)
                cols_out["lg_total_running"][pos_idx] = (season_tot_sum + 250.0 * prev_lg_total) / (season_tot_n + 250.0)

            # Now update state AFTER all games on day have been recorded
            for _, row in day_df.iterrows():
                hid = int(row["home_id"])
                aid = int(row["away_id"])
                hi, ai = t2i[hid], t2i[aid]
                ish = 0.0 if bool(row["neutral_site"]) else 1.0
                hp = float(row["h_ppp"]) if pd.notna(row["h_ppp"]) else np.nan
                ap = float(row["a_ppp"]) if pd.notna(row["a_ppp"]) else np.nan
                p40 = float(row["game_poss_40"]) if pd.notna(row["game_poss_40"]) else np.nan
                if bool(row["is_d1_game"]):
                    past_games.append((hi, ai, hp, ap, p40, ish, day))
                    season_tot_sum += float(row["actual_total"])
                    season_tot_n += 1.0

                # Update SOS & GP
                opp_em_sum[hi] += (cur_o[ai] - cur_d[ai])
                opp_em_sum[ai] += (cur_o[hi] - cur_d[hi])
                gp[hi] += 1.0
                gp[ai] += 1.0

                # Update Elo (MOV-damped)
                margin = float(row["actual_margin"])
                hca_elo = 0.0 if bool(row["neutral_site"]) else 85.0
                diff = elo[hid] + hca_elo - elo[aid]
                exp_h = 1.0 / (1.0 + 10.0 ** (-diff / 400.0))
                res_h = 1.0 if margin > 0 else (0.5 if margin == 0 else 0.0)
                mov_mult = np.log1p(abs(margin)) * (2.2 / (0.001 * abs(diff) + 2.2))
                k = 20.0 * mov_mult
                delta = k * (res_h - exp_h)
                elo[hid] += delta
                elo[aid] -= delta

        # End-of-season final ridge solve to carry forward as prior for season + 1
        if past_games:
            last_day = s_df["game_day"].max()
            recs_end = [
                (hi, ai, hp, ap, p40, ish, 0.5 ** (max(0.0, float((last_day - d_prev).days)) / 120.0))
                for hi, ai, hp, ap, p40, ish, d_prev in past_games
            ]
            end_o, end_d, end_t, _ = _solve_ridge_day(
                recs_end, nt, prior_o, prior_d, prior_t, LG_OE, LG_TEMPO
            )
            if season_tot_n > 0:
                prev_lg_total = season_tot_sum / season_tot_n
            for tid, i in t2i.items():
                prev_adjo[tid] = float(end_o[i])
                prev_adjd[tid] = float(end_d[i])
                prev_adjt[tid] = float(end_t[i])

    for k, v in cols_out.items():
        g[k] = v
    return g
