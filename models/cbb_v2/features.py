"""Point-in-time feature engineering for CBB v2 (all blueprint families + frozen CBB proxy).

Zero look-ahead guarantee:
- Every team rolling stat, four-factor rate, 3P shooting metric, venue HCA, rest/travel,
  player/transfer rating, and 1H split for game t is computed strictly from games with
  tipoff_utc < t (and prior seasons).
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from .data_layer import (
    ALTITUDE_TEAM_PATTERNS,
    STATE_CENTROIDS,
    STATE_TZ,
    haversine_miles,
)
from .efficiency import LG_OE, LG_TEMPO

# League priors for Bayesian shrinkage (strictly constant, not fit to future data)
LG_EFG = 0.500
LG_TOV = 0.175
LG_ORB = 0.285
LG_FTR = 0.315
LG_3P = 0.340
LG_3PAR = 0.375
LG_2P = 0.495
LG_FT = 0.715
LG_H1_FRAC = 0.472

# Feature groups for ablation study
FEATURE_GROUPS: Dict[str, List[str]] = {
    "eff_tempo": [
        "expected_margin_eff", "adjem_diff", "elo_diff", "sos_diff",
        "expected_poss", "expected_total_eff", "h_adjt", "a_adjt",
        "adjo_sum", "adjd_sum", "gp_min_inv",
    ],
    "prior_torvik": [
        "pre_adjem_diff_faded", "pre_adjt_sum_faded",
    ],
    "four_factors": [
        "efg_match_diff", "tov_match_diff", "orb_match_diff", "ftr_match_diff",
        "efg_match_sum", "tov_match_sum", "orb_match_sum", "ftr_match_sum",
    ],
    "shooting_3p": [
        "three_p_reg_diff", "three_p_luck_diff", "three_par_sum",
        "two_p_diff", "ft_pct_diff", "ft_pct_sum",
        "paint_rate_diff", "fast_break_sum",
    ],
    "player_roster": [
        "roster_impact_diff", "roster_impact_sum",
        "recent_avail_delta_diff", "transfer_continuity_diff",
        "star_conc_diff",
    ],
    "venue_hca": [
        "is_home", "emp_hca_home", "altitude_home", "is_conf",
    ],
    "rest_travel": [
        "rest_diff", "b2b_h", "b2b_a", "g7_diff",
        "travel_miles_a_log", "tz_diff_a",
    ],
    "matchup_style": [
        "pace_mismatch", "foul_rate_sum", "three_vol_x_def_diff",
        "orb_x_drb_diff", "tov_x_forced_diff", "ftr_x_foul_sum",
    ],
    "consistency_momentum": [
        "momentum_diff", "ppp_vol_sum", "margin_vol_diff",
        "h1_frac_sum", "h1_frac_diff",
    ],
}


def _shrink(obs_num: float, obs_den: float, prior: float, k: float) -> float:
    return (obs_num + k * prior) / (obs_den + k) if (obs_den + k) > 0 else prior


def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def build_player_roster_features(
    games: pd.DataFrame, player_boxes: pd.DataFrame
) -> Tuple[pd.DataFrame, Dict[int, Dict[int, Dict[str, float]]]]:
    """Compute strictly chronological player impact, roster availability, and transfer features.

    Returns:
      - DataFrame aligned with games.index containing player_roster feature columns
      - latest_team_rosters: dict[team_id -> dict[athlete_id -> {mpg, gs_pm, name}]]
        usable for live inference & late-scratch replay.
    """
    n = len(games)
    out = pd.DataFrame({
        "roster_impact_diff": np.zeros(n),
        "roster_impact_sum": np.zeros(n),
        "recent_avail_delta_diff": np.zeros(n),
        "transfer_continuity_diff": np.zeros(n),
        "star_conc_diff": np.zeros(n),
    }, index=games.index)

    if player_boxes is None or len(player_boxes) == 0:
        return out, {}

    # Compute GameScore per game row (vectorized)
    pb = player_boxes.copy()
    pb["gs"] = (
        pb["points"]
        + 0.4 * pb["field_goals_made"]
        - 0.7 * pb["field_goals_attempted"]
        - 0.4 * (pb["free_throws_attempted"] - pb["free_throws_made"])
        + 0.7 * pb.get("offensive_rebounds", 0.0)
        + 0.3 * pb.get("defensive_rebounds", 0.0)
        + pb["steals"]
        + 0.7 * pb["assists"]
        + 0.7 * pb["blocks"]
        - 0.4 * pb["fouls"]
        - pb["turnovers"]
    )
    # Group player rows by game_id for fast O(1) lookup during chronological walk
    pb_played = pb[pb["minutes"] > 0].copy()
    by_gid: Dict[int, List[Tuple[int, int, float, float, str]]] = defaultdict(list)
    for gid, tid, aid, mins, gs, nm in zip(
        pb_played["game_id"].astype(np.int64),
        pb_played["team_id"].astype(np.int64),
        pb_played["athlete_id"].astype(np.int64),
        pb_played["minutes"].astype(float),
        pb_played["gs"].astype(float),
        pb_played["athlete_display_name"].astype(str),
    ):
        by_gid[gid].append((tid, aid, mins, gs, nm))

    # Chronological player state: athlete_id -> [cum_gs, cum_min, last_team_id, last_season, name]
    ath_gs: Dict[int, float] = defaultdict(float)
    ath_min: Dict[int, float] = defaultdict(float)
    ath_prev_season_team: Dict[int, Tuple[int, int, float, float]] = {}  # aid -> (season, tid, gs, min)
    ath_name: Dict[int, str] = {}

    # Team season state: (season, tid) -> recent active athlete sets & season minutes per athlete
    team_recent_games: Dict[Tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=3))
    team_season_min: Dict[Tuple[int, int], Dict[int, float]] = defaultdict(lambda: defaultdict(float))
    team_prev_total_min: Dict[Tuple[int, int], float] = defaultdict(float)  # (season-1, tid) -> total min

    LG_GS_PM = 0.24  # ~4.8 GameScore per 20 mins

    def _player_rate(aid: int) -> float:
        m = ath_min.get(aid, 0.0)
        g = ath_gs.get(aid, 0.0)
        # Shrink toward league average with prior = 120 minutes
        return (g + 120.0 * LG_GS_PM) / (m + 120.0)

    def _team_roster_metrics(season: int, tid: int) -> Tuple[float, float, float, float]:
        """Returns (recent_roster_impact, avail_delta, continuity_transfer, star_conc)."""
        s_mins = team_season_min.get((season, tid))
        rec_q = team_recent_games.get((season, tid))
        if not s_mins or not rec_q:
            return LG_GS_PM, 0.0, 0.0, 0.0

        # Season minutes-weighted impact
        tot_s_min = sum(s_mins.values())
        if tot_s_min <= 0:
            return LG_GS_PM, 0.0, 0.0, 0.0
        season_imp = sum(m * _player_rate(a) for a, m in s_mins.items()) / tot_s_min

        # Recent 3-game minutes-weighted impact
        rec_mins: Dict[int, float] = defaultdict(float)
        for game_list in rec_q:
            for aid, m in game_list:
                rec_mins[aid] += m
        tot_r_min = sum(rec_mins.values())
        rec_imp = (
            sum(m * _player_rate(a) for a, m in rec_mins.items()) / tot_r_min
            if tot_r_min > 0
            else season_imp
        )

        # Availability delta: positive if recent active lineup is stronger than season avg,
        # negative if key rotation players have been missing recently
        avail_delta = rec_imp - season_imp

        # Continuity & transfer score: returning + incoming transfer prior-season impact
        cont_num = 0.0
        for aid, m in s_mins.items():
            prev = ath_prev_season_team.get(aid)
            if prev is not None and prev[0] == season - 1 and prev[3] > 20.0:
                prev_rate = prev[2] / prev[3]
                bonus = 1.0 if prev[1] == tid else 0.85  # returning vs incoming transfer
                cont_num += (m / tot_s_min) * (prev_rate - LG_GS_PM) * bonus

        # Star concentration: share of impact held by top 2 players
        imp_shares = sorted(
            [(m / tot_s_min) * _player_rate(a) for a, m in s_mins.items()], reverse=True
        )
        star_conc = sum(imp_shares[:2]) / max(season_imp, 0.05)
        return rec_imp, avail_delta, cont_num, star_conc

    # Walk games strictly chronologically
    cur_season = None
    season_ath_gs: Dict[int, float] = defaultdict(float)
    season_ath_min: Dict[int, float] = defaultdict(float)
    season_ath_tid: Dict[int, int] = {}

    for pos, row in games.iterrows():
        s = int(row["season"])
        if cur_season is not None and s != cur_season:
            # Flush completed season stats into prior-season lookup (zero look-ahead)
            for aid, m in season_ath_min.items():
                ath_prev_season_team[aid] = (cur_season, season_ath_tid[aid], season_ath_gs[aid], m)
            season_ath_gs.clear()
            season_ath_min.clear()
            season_ath_tid.clear()
        cur_season = s

        hid = int(row["home_id"])
        aid_team = int(row["away_id"])

        # 1. Record strictly pre-game player/roster features
        hi, ha, hc, hs = _team_roster_metrics(s, hid)
        ai, aa, ac, as_ = _team_roster_metrics(s, aid_team)
        out.at[pos, "roster_impact_diff"] = hi - ai
        out.at[pos, "roster_impact_sum"] = hi + ai
        out.at[pos, "recent_avail_delta_diff"] = ha - aa
        out.at[pos, "transfer_continuity_diff"] = hc - ac
        out.at[pos, "star_conc_diff"] = hs - as_

        # 2. Update player state AFTER game
        gid = int(row["game_id"])
        entries = by_gid.get(gid)
        if entries:
            by_team: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
            for tid, ath_id, mins, gs, nm in entries:
                ath_gs[ath_id] += gs
                ath_min[ath_id] += mins
                ath_name[ath_id] = nm
                season_ath_gs[ath_id] += gs
                season_ath_min[ath_id] += mins
                season_ath_tid[ath_id] = tid
                team_season_min[(s, tid)][ath_id] += mins
                by_team[tid].append((ath_id, mins))
            for tid, plist in by_team.items():
                team_recent_games[(s, tid)].append(plist)

    # Export latest season roster snapshots for late-scratch replay & live inference
    latest_season = int(games["season"].max())
    latest_rosters: Dict[int, Dict[int, Dict[str, float]]] = {}
    for (s, tid), mdict in team_season_min.items():
        if s != latest_season:
            continue
        tot_m = sum(mdict.values())
        n_g = max(1.0, tot_m / 200.0)
        latest_rosters[tid] = {
            aid: {
                "name": ath_name.get(aid, str(aid)),
                "mpg": m / n_g,
                "min_share": m / max(tot_m, 1.0),
                "gs_pm": _player_rate(aid),
            }
            for aid, m in mdict.items()
        }
    return out, latest_rosters


def apply_injury_scratch(
    team_roster: Dict[int, Dict[str, float]],
    scratched_athlete_ids: Set[int],
    replacement_gs_pm: float = 0.16,
    points_per_gs_pm: float = 55.0,
) -> Tuple[float, Dict[str, float]]:
    """Compute spread adjustment (in points) when one or more players are scratched.

    Redistributes scratched minutes to remaining rotation/replacement players at replacement_gs_pm.
    Returns (point_impact_negative_or_zero, diagnostics).
    """
    if not team_roster or not scratched_athlete_ids:
        return 0.0, {"scratched_min_share": 0.0, "impact_delta": 0.0}
    base_imp = sum(p["min_share"] * p["gs_pm"] for p in team_roster.values())
    lost_share = 0.0
    new_imp = 0.0
    for aid, p in team_roster.items():
        if aid in scratched_athlete_ids:
            lost_share += p["min_share"]
        else:
            new_imp += p["min_share"] * p["gs_pm"]
    # Lost minutes are absorbed by bench/replacement players (50% remaining rotation avg, 50% replacement)
    rem_share = max(1e-6, 1.0 - lost_share)
    rem_avg = new_imp / rem_share
    fill_rate = 0.5 * rem_avg + 0.5 * replacement_gs_pm
    new_imp += lost_share * fill_rate
    delta_imp = new_imp - base_imp  # <= 0 for above-replacement players
    pts_shift = float(delta_imp * points_per_gs_pm)
    return pts_shift, {"scratched_min_share": lost_share, "impact_delta": delta_imp, "pts_shift": pts_shift}


def build_features(
    games_with_ratings: pd.DataFrame,
    player_boxes: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[int, Dict[int, Dict[str, float]]]]:
    """Build complete strictly point-in-time feature DataFrame + frozen CBB proxy predictions."""
    df = games_with_ratings.copy()
    n = len(df)

    # Identify each team's home state strictly from prior non-neutral home games
    team_home_state: Dict[int, str] = {}
    team_is_alt: Dict[int, float] = {}

    # Chronological accumulators per (season, team_id)
    # Four factors & shooting raw sums: [fgm, fga, tpm, tpa, ftm, fta, orb, drb, tov, poss,
    #   opp_fgm, opp_fga, opp_tpm, opp_tpa, opp_ftm, opp_fta, opp_orb, opp_drb, opp_tov, opp_poss,
    #   paint, fb, fouls, opp_fouls, games]
    st_acc: Dict[Tuple[int, int], np.ndarray] = defaultdict(lambda: np.zeros(25, dtype=np.float64))
    # Rolling volatility & 1H splits
    ppp_hist: Dict[Tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=10))
    mgn_hist: Dict[Tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=10))
    h1_sum: Dict[Tuple[int, int], float] = defaultdict(float)
    fg_sum: Dict[Tuple[int, int], float] = defaultdict(float)
    # Expanding cross-season empirical HCA (home residual - away residual)
    hca_home_sum: Dict[int, float] = defaultdict(float)
    hca_home_n: Dict[int, float] = defaultdict(float)
    hca_away_sum: Dict[int, float] = defaultdict(float)
    hca_away_n: Dict[int, float] = defaultdict(float)
    # Schedule / rest tracking
    last_game_ts: Dict[int, pd.Timestamp] = {}
    recent_game_ts: Dict[int, deque] = defaultdict(lambda: deque(maxlen=10))

    # Preallocate feature arrays
    feat_names = [
        # eff_tempo
        "expected_margin_eff", "adjem_diff", "elo_diff", "sos_diff",
        "expected_poss", "expected_total_eff", "h_adjt", "a_adjt",
        "adjo_sum", "adjd_sum", "gp_min_inv",
        # prior_torvik
        "pre_adjem_diff_faded", "pre_adjt_sum_faded",
        # four_factors
        "efg_match_diff", "tov_match_diff", "orb_match_diff", "ftr_match_diff",
        "efg_match_sum", "tov_match_sum", "orb_match_sum", "ftr_match_sum",
        # shooting_3p
        "three_p_reg_diff", "three_p_luck_diff", "three_par_sum",
        "two_p_diff", "ft_pct_diff", "ft_pct_sum",
        "paint_rate_diff", "fast_break_sum",
        # venue_hca
        "is_home", "emp_hca_home", "altitude_home", "is_conf",
        # rest_travel
        "rest_diff", "b2b_h", "b2b_a", "g7_diff",
        "travel_miles_a_log", "tz_diff_a",
        # matchup_style
        "pace_mismatch", "foul_rate_sum", "three_vol_x_def_diff",
        "orb_x_drb_diff", "tov_x_forced_diff", "ftr_x_foul_sum",
        # consistency_momentum
        "momentum_diff", "ppp_vol_sum", "margin_vol_diff",
        "h1_frac_sum", "h1_frac_diff",
        # Frozen CBB model proxy outputs & simple baseline outputs
        "frozen_margin", "frozen_total", "frozen_h1_margin", "frozen_h1_total", "frozen_home_win_prob",
        "baseline_margin", "baseline_total", "baseline_home_win_prob",
    ]
    arrs: Dict[str, np.ndarray] = {k: np.zeros(n, dtype=np.float64) for k in feat_names}

    def _rates(s_vec: np.ndarray) -> Dict[str, float]:
        fgm, fga, tpm, tpa, ftm, fta, orb, drb, tov, poss = s_vec[0:10]
        ofgm, ofga, otpm, otpa, oftm, ofta, oorb, odrb, otov, oposs = s_vec[10:20]
        paint, fb, fouls, ofouls, gp = s_vec[20:25]
        # Shrink with sample-size priors (e.g., 500 FGA ~ 8-9 games; 3P% uses heavier prior 450 3PA ~ 20+ games)
        efg_o = _shrink(fgm + 0.5 * tpm, fga, LG_EFG, 450.0)
        efg_d = _shrink(ofgm + 0.5 * otpm, ofga, LG_EFG, 450.0)
        tov_o = _shrink(tov, poss, LG_TOV, 550.0)
        tov_d = _shrink(otov, oposs, LG_TOV, 550.0)
        orb_o = _shrink(orb, orb + odrb, LG_ORB, 250.0)
        orb_d = _shrink(oorb, oorb + drb, LG_ORB, 250.0)
        ftr_o = _shrink(fta, fga, LG_FTR, 450.0)
        ftr_d = _shrink(ofta, ofga, LG_FTR, 450.0)
        p3_o_raw = tpm / tpa if tpa >= 20 else LG_3P
        p3_o_reg = _shrink(tpm, tpa, LG_3P, 450.0)
        p3_d_reg = _shrink(otpm, otpa, LG_3P, 600.0)
        par_o = _shrink(tpa, fga, LG_3PAR, 350.0)
        p2_o = _shrink(fgm - tpm, fga - tpa, LG_2P, 300.0)
        ft_o = _shrink(ftm, fta, LG_FT, 180.0)
        paint_r = _shrink(paint, poss, 0.44, 500.0)
        fb_r = _shrink(fb, poss, 0.14, 500.0)
        foul_r = _shrink(fouls, poss, 0.25, 500.0)
        return dict(
            efg_o=efg_o, efg_d=efg_d, tov_o=tov_o, tov_d=tov_d,
            orb_o=orb_o, orb_d=orb_d, ftr_o=ftr_o, ftr_d=ftr_d,
            p3_o_raw=p3_o_raw, p3_o_reg=p3_o_reg, p3_d_reg=p3_d_reg,
            par_o=par_o, p2_o=p2_o, ft_o=ft_o,
            paint_r=paint_r, fb_r=fb_r, foul_r=foul_r, gp=gp,
        )

    for i, row in df.iterrows():
        s = int(row["season"])
        hid = int(row["home_id"])
        aid = int(row["away_id"])
        ts = row["tipoff_utc"]
        neutral = bool(row["neutral_site"])
        is_home = 0.0 if neutral else 1.0

        # Detect altitude team strictly from team name
        if hid not in team_is_alt:
            hloc = str(row.get("home_location") or "").lower()
            team_is_alt[hid] = 1.0 if any(p in hloc for p in ALTITUDE_TEAM_PATTERNS) else 0.0

        # 1. Efficiency & Tempo
        h_o, h_d, h_t = float(row["h_adjo"]), float(row["h_adjd"]), float(row["h_adjt"])
        a_o, a_d, a_t = float(row["a_adjo"]), float(row["a_adjd"]), float(row["a_adjt"])
        h_em, a_em = h_o - h_d, a_o - a_d
        em_diff = h_em - a_em
        poss = h_t * a_t / LG_TEMPO
        exp_mgn = em_diff * (poss / 100.0)
        h_ppp_proj = (h_o + a_d - LG_OE) / 100.0
        a_ppp_proj = (a_o + h_d - LG_OE) / 100.0
        exp_tot = (h_ppp_proj + a_ppp_proj) * poss

        arrs["expected_margin_eff"][i] = exp_mgn
        arrs["adjem_diff"][i] = em_diff
        arrs["elo_diff"][i] = (float(row["h_elo"]) - float(row["a_elo"])) / 25.0
        arrs["sos_diff"][i] = float(row["h_sos"]) - float(row["a_sos"])
        arrs["expected_poss"][i] = poss
        arrs["expected_total_eff"][i] = exp_tot
        arrs["h_adjt"][i] = h_t
        arrs["a_adjt"][i] = a_t
        arrs["adjo_sum"][i] = h_o + a_o
        arrs["adjd_sum"][i] = h_d + a_d
        gp_h, gp_a = float(row["h_games_played"]), float(row["a_games_played"])
        arrs["gp_min_inv"][i] = 1.0 / (1.0 + min(gp_h, gp_a))

        # 2. Prior-season Torvik preseason prior (strictly t-1, faded by games played)
        fh = 1.0 / (1.0 + gp_h / 8.0)
        fa = 1.0 / (1.0 + gp_a / 8.0)
        tv_h = float(row["h_pre_adjem_tv"]) if pd.notna(row["h_pre_adjem_tv"]) else 0.0
        tv_a = float(row["a_pre_adjem_tv"]) if pd.notna(row["a_pre_adjem_tv"]) else 0.0
        tv_th = float(row["h_pre_adjt_tv"]) if pd.notna(row["h_pre_adjt_tv"]) else LG_TEMPO
        tv_ta = float(row["a_pre_adjt_tv"]) if pd.notna(row["a_pre_adjt_tv"]) else LG_TEMPO
        arrs["pre_adjem_diff_faded"][i] = fh * tv_h - fa * tv_a
        arrs["pre_adjt_sum_faded"][i] = fh * (tv_th - LG_TEMPO) + fa * (tv_ta - LG_TEMPO)

        # 3. Four Factors & 4. Shooting/3P
        hr = _rates(st_acc[(s, hid)])
        ar = _rates(st_acc[(s, aid)])

        efg_h_vs_a = 0.5 * (hr["efg_o"] + ar["efg_d"])
        efg_a_vs_h = 0.5 * (ar["efg_o"] + hr["efg_d"])
        tov_h_vs_a = 0.5 * (hr["tov_o"] + ar["tov_d"])
        tov_a_vs_h = 0.5 * (ar["tov_o"] + hr["tov_d"])
        orb_h_vs_a = 0.5 * (hr["orb_o"] + ar["orb_d"])
        orb_a_vs_h = 0.5 * (ar["orb_o"] + hr["orb_d"])
        ftr_h_vs_a = 0.5 * (hr["ftr_o"] + ar["ftr_d"])
        ftr_a_vs_h = 0.5 * (ar["ftr_o"] + hr["ftr_d"])

        arrs["efg_match_diff"][i] = efg_h_vs_a - efg_a_vs_h
        arrs["tov_match_diff"][i] = -(tov_h_vs_a - tov_a_vs_h)  # lower TOV = better for home
        arrs["orb_match_diff"][i] = orb_h_vs_a - orb_a_vs_h
        arrs["ftr_match_diff"][i] = ftr_h_vs_a - ftr_a_vs_h
        arrs["efg_match_sum"][i] = efg_h_vs_a + efg_a_vs_h
        arrs["tov_match_sum"][i] = tov_h_vs_a + tov_a_vs_h
        arrs["orb_match_sum"][i] = orb_h_vs_a + orb_a_vs_h
        arrs["ftr_match_sum"][i] = ftr_h_vs_a + ftr_a_vs_h

        arrs["three_p_reg_diff"][i] = (hr["p3_o_reg"] - ar["p3_o_reg"]) - (hr["p3_d_reg"] - ar["p3_d_reg"])
        # 3P luck: positive if team shot unsustainably above regressed 3P% -> expect mean reversion
        arrs["three_p_luck_diff"][i] = (hr["p3_o_raw"] - hr["p3_o_reg"]) - (ar["p3_o_raw"] - ar["p3_o_reg"])
        arrs["three_par_sum"][i] = hr["par_o"] + ar["par_o"]
        arrs["two_p_diff"][i] = hr["p2_o"] - ar["p2_o"]
        arrs["ft_pct_diff"][i] = hr["ft_o"] - ar["ft_o"]
        arrs["ft_pct_sum"][i] = hr["ft_o"] + ar["ft_o"]
        arrs["paint_rate_diff"][i] = hr["paint_r"] - ar["paint_r"]
        arrs["fast_break_sum"][i] = hr["fb_r"] + ar["fb_r"]

        # 5. Venue & HCA
        arrs["is_home"][i] = is_home
        emp_h = hca_home_sum[hid] / hca_home_n[hid] if hca_home_n[hid] > 0 else 0.0
        emp_a = hca_away_sum[hid] / hca_away_n[hid] if hca_away_n[hid] > 0 else 0.0
        emp_n = min(hca_home_n[hid], hca_away_n[hid])
        # Shrunk team-specific empirical HCA residual above league avg
        emp_hca = is_home * ((emp_n / (emp_n + 25.0)) * (0.5 * (emp_h - emp_a)))
        arrs["emp_hca_home"][i] = emp_hca
        arrs["altitude_home"][i] = is_home * team_is_alt[hid]
        arrs["is_conf"][i] = 1.0 if bool(row["conference_competition"]) else 0.0

        # 6. Rest & Travel
        r_h = min(10.0, float((ts - last_game_ts[hid]).total_seconds() / 86400.0)) if hid in last_game_ts else 5.0
        r_a = min(10.0, float((ts - last_game_ts[aid]).total_seconds() / 86400.0)) if aid in last_game_ts else 5.0
        r_h = max(0.0, r_h)
        r_a = max(0.0, r_a)
        arrs["rest_diff"][i] = r_h - r_a
        arrs["b2b_h"][i] = 1.0 if r_h <= 1.35 else 0.0
        arrs["b2b_a"][i] = 1.0 if r_a <= 1.35 else 0.0
        g7_h = sum(1 for t0 in recent_game_ts[hid] if 0 < (ts - t0).total_seconds() <= 7 * 86400)
        g7_a = sum(1 for t0 in recent_game_ts[aid] if 0 < (ts - t0).total_seconds() <= 7 * 86400)
        arrs["g7_diff"][i] = float(g7_h - g7_a)

        v_state = str(row.get("venue_address_state") or "").strip().upper()
        a_state = team_home_state.get(aid, "")
        miles_a = 0.0
        tz_a = 0.0
        if a_state in STATE_CENTROIDS and v_state in STATE_CENTROIDS:
            miles_a = haversine_miles(*STATE_CENTROIDS[a_state], *STATE_CENTROIDS[v_state])
            tz_a = float(abs(STATE_TZ.get(a_state, 0) - STATE_TZ.get(v_state, 0)))
        arrs["travel_miles_a_log"][i] = math.log1p(miles_a)
        arrs["tz_diff_a"][i] = tz_a

        # 7. Matchup & Style Interactions
        arrs["pace_mismatch"][i] = abs(h_t - a_t)
        arrs["foul_rate_sum"][i] = hr["foul_r"] + ar["foul_r"]
        arrs["three_vol_x_def_diff"][i] = (
            hr["par_o"] * (ar["p3_d_reg"] - LG_3P) - ar["par_o"] * (hr["p3_d_reg"] - LG_3P)
        )
        arrs["orb_x_drb_diff"][i] = hr["orb_o"] * ar["orb_d"] - ar["orb_o"] * hr["orb_d"]
        arrs["tov_x_forced_diff"][i] = -(hr["tov_o"] * ar["tov_d"] - ar["tov_o"] * hr["tov_d"])
        arrs["ftr_x_foul_sum"][i] = hr["ftr_o"] * ar["foul_r"] + ar["ftr_o"] * hr["foul_r"]

        # 8. Consistency, Momentum & 1H Splits
        h_em_rec = float(row["h_adjo_rec"]) - float(row["h_adjd_rec"])
        a_em_rec = float(row["a_adjo_rec"]) - float(row["a_adjd_rec"])
        arrs["momentum_diff"][i] = (h_em_rec - h_em) - (a_em_rec - a_em)
        h_pvol = float(np.std(ppp_hist[(s, hid)])) if len(ppp_hist[(s, hid)]) >= 4 else 11.0
        a_pvol = float(np.std(ppp_hist[(s, aid)])) if len(ppp_hist[(s, aid)]) >= 4 else 11.0
        arrs["ppp_vol_sum"][i] = h_pvol + a_pvol
        h_mvol = float(np.std(mgn_hist[(s, hid)])) if len(mgn_hist[(s, hid)]) >= 4 else 12.0
        a_mvol = float(np.std(mgn_hist[(s, aid)])) if len(mgn_hist[(s, aid)]) >= 4 else 12.0
        arrs["margin_vol_diff"][i] = h_mvol - a_mvol
        h1_h = _shrink(h1_sum[(s, hid)], fg_sum[(s, hid)], LG_H1_FRAC, 400.0)
        h1_a = _shrink(h1_sum[(s, aid)], fg_sum[(s, aid)], LG_H1_FRAC, 400.0)
        arrs["h1_frac_sum"][i] = h1_h + h1_a
        arrs["h1_frac_diff"][i] = h1_h - h1_a

        # 9. Simple Efficiency Baseline (Ridge AdjEM + fixed HCA=3.2)
        base_m = exp_mgn + 3.2 * is_home
        arrs["baseline_margin"][i] = base_m
        arrs["baseline_total"][i] = exp_tot
        arrs["baseline_home_win_prob"][i] = 1.0 - _ncdf(-base_m / 11.0)

        # 10. Exact Frozen CBB Model Proxy (models/cbb/sportsedge_cbb_model.py formulas)
        # Ratings leg: adjoe * adjde / 105.0 / 100.0
        r_ppp_h = h_o * a_d / 105.0 / 100.0
        r_ppp_a = a_o * h_d / 105.0 / 100.0
        # Matchup leg (same coefficients as frozen sportsedge_cbb_model.py)
        m_ppp_h = (
            1.05
            + 0.018 * (efg_h_vs_a * 100.0 - 50.0)
            - 0.012 * (tov_h_vs_a * 100.0 - 18.0)
            + 0.005 * (orb_h_vs_a * 100.0 - 29.0)
            + 0.002 * (ftr_h_vs_a * 100.0 - 32.0)
        )
        m_ppp_a = (
            1.05
            + 0.018 * (efg_a_vs_h * 100.0 - 50.0)
            - 0.012 * (tov_a_vs_h * 100.0 - 18.0)
            + 0.005 * (orb_a_vs_h * 100.0 - 29.0)
            + 0.002 * (ftr_a_vs_h * 100.0 - 32.0)
        )
        frz_adj_h = (1.5 if not neutral else 0.0) + (0.5 * team_is_alt[hid] if not neutral else 0.0) - (0.75 if arrs["b2b_h"][i] else 0.0)
        frz_adj_a = (-1.5 if not neutral else 0.0) - (0.5 * team_is_alt[hid] if not neutral else 0.0) - (0.75 if (arrs["b2b_a"][i] or tz_a >= 2.0) else 0.0)
        frz_hp = (0.5 * r_ppp_h + 0.5 * m_ppp_h) * poss + frz_adj_h
        frz_ap = (0.5 * r_ppp_a + 0.5 * m_ppp_a) * poss + frz_adj_a
        frz_m = frz_hp - frz_ap
        frz_t = frz_hp + frz_ap
        arrs["frozen_margin"][i] = frz_m
        arrs["frozen_total"][i] = frz_t
        arrs["frozen_h1_margin"][i] = 0.47 * frz_m
        arrs["frozen_h1_total"][i] = 0.47 * frz_t
        arrs["frozen_home_win_prob"][i] = 1.0 - _ncdf(-frz_m / 11.0)

        # ---- POST-GAME STATE UPDATES (strictly after recording game i features) ----
        if not neutral and v_state in STATE_CENTROIDS:
            team_home_state[hid] = v_state

        gp_poss = float(row["game_poss"]) if pd.notna(row["game_poss"]) else np.nan
        if np.isfinite(gp_poss) and pd.notna(row["h_field_goals_attempted"]) and pd.notna(row["a_field_goals_attempted"]):
            h_vals = np.array([
                row["h_field_goals_made"], row["h_field_goals_attempted"],
                row["h_three_point_field_goals_made"], row["h_three_point_field_goals_attempted"],
                row["h_free_throws_made"], row["h_free_throws_attempted"],
                row["h_offensive_rebounds"], row["h_defensive_rebounds"],
                row["h_tov_used"], gp_poss,
            ], dtype=np.float64)
            a_vals = np.array([
                row["a_field_goals_made"], row["a_field_goals_attempted"],
                row["a_three_point_field_goals_made"], row["a_three_point_field_goals_attempted"],
                row["a_free_throws_made"], row["a_free_throws_attempted"],
                row["a_offensive_rebounds"], row["a_defensive_rebounds"],
                row["a_tov_used"], gp_poss,
            ], dtype=np.float64)
            h_vals = np.nan_to_num(h_vals, nan=0.0)
            a_vals = np.nan_to_num(a_vals, nan=0.0)
            h_extra = np.nan_to_num(np.array([
                row["h_points_in_paint"], row["h_fast_break_points"],
                row["h_fouls"], row["a_fouls"], 1.0,
            ], dtype=np.float64), nan=0.0)
            a_extra = np.nan_to_num(np.array([
                row["a_points_in_paint"], row["a_fast_break_points"],
                row["a_fouls"], row["h_fouls"], 1.0,
            ], dtype=np.float64), nan=0.0)

            st_acc[(s, hid)][0:10] += h_vals
            st_acc[(s, hid)][10:20] += a_vals
            st_acc[(s, hid)][20:25] += h_extra
            st_acc[(s, aid)][0:10] += a_vals
            st_acc[(s, aid)][10:20] += h_vals
            st_acc[(s, aid)][20:25] += a_extra

        if pd.notna(row["h_ppp"]) and pd.notna(row["a_ppp"]):
            ppp_hist[(s, hid)].append(float(row["h_ppp"]))
            ppp_hist[(s, aid)].append(float(row["a_ppp"]))
        act_m = float(row["actual_margin"])
        mgn_hist[(s, hid)].append(act_m)
        mgn_hist[(s, aid)].append(-act_m)

        if pd.notna(row["home_h1"]) and pd.notna(row["away_h1"]) and row["home_score"] > 0 and row["away_score"] > 0:
            h1_sum[(s, hid)] += float(row["home_h1"])
            fg_sum[(s, hid)] += float(row["home_score"])
            h1_sum[(s, aid)] += float(row["away_h1"])
            fg_sum[(s, aid)] += float(row["away_score"])

        # Update empirical HCA residual strictly on D1 non-neutral games
        if not neutral and bool(row["is_d1_game"]):
            res = act_m - base_m
            hca_home_sum[hid] += res
            hca_home_n[hid] += 1.0
            hca_away_sum[aid] -= res
            hca_away_n[aid] += 1.0

        last_game_ts[hid] = ts
        last_game_ts[aid] = ts
        recent_game_ts[hid].append(ts)
        recent_game_ts[aid].append(ts)

    feat_df = pd.DataFrame(arrs, index=df.index)
    # Add player/roster/transfer features
    player_df, latest_rosters = build_player_roster_features(df, player_boxes)
    for c in player_df.columns:
        feat_df[c] = player_df[c].values
    return pd.concat([df, feat_df], axis=1), latest_rosters
