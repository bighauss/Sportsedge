"""Strict chronological walk-forward backtest, ablation, calibration, and break-it suite for CBB v2."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .data_layer import CACHE_DIR, load_games_and_boxes, load_player_boxes, load_prior_torvik
from .efficiency import build_chronological_ratings
from .features import FEATURE_GROUPS, apply_injury_scratch, build_features
from .simulator import convergence_check, simulate_game


class StandardizedRidge:
    """Deterministic L2-regularized linear regression (pure NumPy)."""

    def __init__(self, alpha: float = 100.0):
        self.alpha = float(alpha)
        self.mean_: Optional[np.ndarray] = None
        self.std_: Optional[np.ndarray] = None
        self.coef_: Optional[np.ndarray] = None
        self.intercept_: float = 0.0

    def fit(self, X: np.ndarray, y: np.ndarray) -> "StandardizedRidge":
        X = np.nan_to_num(np.asarray(X, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        y = np.asarray(y, dtype=np.float64)
        self.mean_ = X.mean(axis=0)
        self.std_ = X.std(axis=0)
        self.std_ = np.where(self.std_ < 1e-8, 1.0, self.std_)
        Xs = (X - self.mean_) / self.std_
        self.intercept_ = float(y.mean())
        yc = y - self.intercept_
        p = Xs.shape[1]
        A = Xs.T @ Xs + self.alpha * np.eye(p)
        self.coef_ = np.linalg.solve(A, Xs.T @ yc)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        X = np.nan_to_num(np.asarray(X, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        Xs = (X - self.mean_) / self.std_
        return self.intercept_ + Xs @ self.coef_


class CalibratedLogistic:
    """L2-regularized logistic regression for win probability calibration (pure NumPy/SciPy)."""

    def __init__(self, alpha: float = 10.0):
        self.alpha = float(alpha)
        self.mean_: Optional[np.ndarray] = None
        self.std_: Optional[np.ndarray] = None
        self.w_: Optional[np.ndarray] = None
        self.b_: float = 0.0

    @staticmethod
    def _sigmoid(z: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))

    def fit(self, X: np.ndarray, y: np.ndarray) -> "CalibratedLogistic":
        X = np.nan_to_num(np.asarray(X, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        y = np.asarray(y, dtype=np.float64)
        self.mean_ = X.mean(axis=0)
        self.std_ = np.where(X.std(axis=0) < 1e-8, 1.0, X.std(axis=0))
        Xs = (X - self.mean_) / self.std_
        n, p = Xs.shape

        def loss_and_grad(params):
            w, b = params[:p], params[p]
            z = Xs @ w + b
            prob = self._sigmoid(z)
            # Negative log likelihood + L2 penalty
            eps = 1e-12
            loss = -np.mean(y * np.log(prob + eps) + (1.0 - y) * np.log(1.0 - prob + eps))
            loss += 0.5 * (self.alpha / n) * np.sum(w * w)
            diff = (prob - y) / n
            gw = Xs.T @ diff + (self.alpha / n) * w
            gb = float(np.sum(diff))
            return loss, np.append(gw, gb)

        res = minimize(loss_and_grad, np.zeros(p + 1), jac=True, method="L-BFGS-B")
        self.w_ = res.x[:p]
        self.b_ = float(res.x[p])
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        X = np.nan_to_num(np.asarray(X, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        Xs = (X - self.mean_) / self.std_
        return self._sigmoid(Xs @ self.w_ + self.b_)


def mae(y: np.ndarray, yhat: np.ndarray) -> float:
    return float(np.mean(np.abs(y - yhat)))


def rmse(y: np.ndarray, yhat: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y - yhat) ** 2)))


def brier(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((y - p) ** 2))


def log_loss(y: np.ndarray, p: np.ndarray) -> float:
    pc = np.clip(p, 1e-6, 1.0 - 1e-6)
    return float(-np.mean(y * np.log(pc) + (1.0 - y) * np.log(1.0 - pc)))


def bootstrap_diff_ci(
    y: np.ndarray, pred_a: np.ndarray, pred_b: np.ndarray, metric: str = "mae", n_boot: int = 1000, seed: int = 2027
) -> Dict[str, float]:
    """Paired bootstrap 95% CI for metric(pred_a) - metric(pred_b). Negative = pred_a is better."""
    rng = np.random.default_rng(seed)
    n = len(y)
    if metric == "mae":
        la = np.abs(y - pred_a)
        lb = np.abs(y - pred_b)
    elif metric == "brier":
        la = (y - pred_a) ** 2
        lb = (y - pred_b) ** 2
    else:
        raise ValueError(metric)
    diff = la - lb
    point = float(np.mean(diff))
    idx = rng.integers(0, n, size=(n_boot, n))
    boots = np.mean(diff[idx], axis=1)
    lo, hi = float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))
    return {"diff": round(point, 4), "ci_lo": round(lo, 4), "ci_hi": round(hi, 4)}


def calibration_buckets(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> List[Dict[str, float]]:
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rows = []
    for k in range(n_bins):
        lo, hi = edges[k], edges[k + 1]
        mask = (p >= lo) & (p < hi if k < n_bins - 1 else p <= hi)
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        rows.append({
            "bucket": f"{lo:.1f}-{hi:.1f}",
            "n": cnt,
            "pred_mean": round(float(np.mean(p[mask])), 4),
            "actual_rate": round(float(np.mean(y[mask])), 4),
            "gap": round(float(np.mean(y[mask]) - np.mean(p[mask])), 4),
        })
    return rows


def walk_forward_predict(
    df: pd.DataFrame,
    feature_cols: List[str],
    target_col: str,
    eval_seasons: List[int],
    min_train_season: int = 2019,
    alpha: float = 200.0,
) -> pd.Series:
    """Strict chronological expanding walk-forward predictions."""
    preds = pd.Series(np.nan, index=df.index, dtype=np.float64)
    for s in eval_seasons:
        tr = df[(df["season"] >= min_train_season) & (df["season"] < s) & df["is_d1_game"] & df[target_col].notna()]
        te = df[(df["season"] == s) & df["is_d1_game"] & df[target_col].notna()]
        if len(tr) < 100 or len(te) == 0:
            continue
        model = StandardizedRidge(alpha=alpha).fit(tr[feature_cols].values, tr[target_col].values)
        preds.loc[te.index] = model.predict(te[feature_cols].values)
    return preds


def run_ablation(
    df: pd.DataFrame,
    target_col: str,
    eval_seasons: List[int],
    base_groups: List[str],
    candidate_groups: List[str],
    alpha: float = 250.0,
    min_improve: float = 0.005,
) -> Tuple[List[str], List[str], List[Dict]]:
    """Greedy forward feature-family ablation: keep a family ONLY if it improves OOS MAE by >= min_improve."""
    eval_mask = df["season"].isin(eval_seasons) & df["is_d1_game"] & df[target_col].notna()
    y_eval = df.loc[eval_mask, target_col].values

    kept = list(base_groups)
    base_cols = [c for g in kept for c in FEATURE_GROUPS[g]]
    base_pred = walk_forward_predict(df, base_cols, target_col, eval_seasons, alpha=alpha)
    cur_mae = mae(y_eval, base_pred.loc[eval_mask].values)

    log = [{"step": "base", "groups": list(kept), "oos_mae": round(cur_mae, 4), "delta_mae": 0.0, "decision": "BASE"}]

    # First evaluate every candidate family individually on top of base
    indiv_scores = []
    extra_base = ["lg_total_running"] if target_col == "actual_total" else []
    if extra_base:
        base_cols = base_cols + extra_base
        base_pred = walk_forward_predict(df, base_cols, target_col, eval_seasons, alpha=alpha)
        cur_mae = mae(y_eval, base_pred.loc[eval_mask].values)
        log[0]["oos_mae"] = round(cur_mae, 4)
    for grp in candidate_groups:
        cols = base_cols + FEATURE_GROUPS[grp]
        pred = walk_forward_predict(df, cols, target_col, eval_seasons, min_train_season=2019, alpha=alpha)
        ref_mae = cur_mae
        g_mae = mae(y_eval, pred.loc[eval_mask].values)
        indiv_scores.append((g_mae - ref_mae, grp, g_mae, ref_mae))

    # Sort by best improvement first and greedily test adding each
    indiv_scores.sort(key=lambda x: x[0])
    rejected = []
    for indiv_delta, grp, indiv_mae, ref_mae in indiv_scores:
        cols = [c for g in (kept + [grp]) for c in FEATURE_GROUPS[g]] + extra_base
        pred = walk_forward_predict(df, cols, target_col, eval_seasons, min_train_season=2019, alpha=alpha)
        ref_m = cur_mae
        new_mae = mae(y_eval, pred.loc[eval_mask].values)
        delta = new_mae - ref_m
        if delta <= -min_improve:
            kept.append(grp)
            cur_mae = new_mae
            decision = "KEPT"
        else:
            rejected.append(grp)
            decision = "REJECTED"
        log.append({
            "step": f"+{grp}",
            "indiv_delta_mae": round(indiv_delta, 4),
            "step_delta_mae": round(delta, 4),
            "oos_mae": round(new_mae, 4),
            "decision": decision,
        })
    return kept, rejected, log


def run_full_backtest(save_path: Path = CACHE_DIR / "backtest_results.json") -> Dict:
    t0 = time.time()
    print("[1/6] Loading games, team boxes, player boxes, prior Torvik, and ESPN closing odds...")
    games = load_games_and_boxes(range(2018, 2028))
    prior_tv = load_prior_torvik(range(2019, 2028))
    player_boxes = load_player_boxes(range(2022, 2028))

    print("[2/6] Building strictly chronological Ridge AdjO/AdjD/AdjT + Elo...")
    g_rated = build_chronological_ratings(games, prior_torvik=prior_tv)

    print("[3/6] Engineering all blueprint feature families + Frozen CBB proxy...")
    df, latest_rosters = build_features(g_rated, player_boxes=player_boxes)

    eval_seasons = [2023, 2024, 2025, 2026]
    holdout_season = [2027]
    base_groups = ["eff_tempo", "venue_hca"]
    cand_groups = [
        "prior_torvik", "four_factors", "shooting_3p", "player_roster",
        "rest_travel", "matchup_style", "consistency_momentum",
    ]

    print("[4/6] Running strict chronological walk-forward ablation (2023-2026)...")
    kept_m, rej_m, ab_log_m = run_ablation(df, "actual_margin", eval_seasons, base_groups, cand_groups, alpha=250.0)
    kept_t, rej_t, ab_log_t = run_ablation(df, "actual_total", eval_seasons, base_groups, cand_groups, alpha=350.0)

    m_cols = [c for g in kept_m for c in FEATURE_GROUPS[g]]
    t_cols = [c for g in kept_t for c in FEATURE_GROUPS[g]] + ["lg_total_running"]
    min_tr_m = 2019
    min_tr_t = 2019

    # Walk-forward predictions for 2023-2026 + final untouched holdout 2027
    all_eval = eval_seasons + holdout_season
    df["v2_margin"] = walk_forward_predict(df, m_cols, "actual_margin", all_eval, min_train_season=min_tr_m, alpha=250.0)
    df["v2_total"] = walk_forward_predict(df, t_cols, "actual_total", all_eval, min_train_season=min_tr_t, alpha=350.0)

    # Calibrated ML win probability (logistic on v2_margin, is_home, elo_diff, strictly walk-forward)
    df["v2_home_win_prob"] = np.nan
    for s in all_eval:
        # Train calibrator on prior seasons' walk-forward v2_margin (using 2019..s-1 in-sample margin proxy or nested OOS)
        tr = df[(df["season"] >= min_tr_m) & (df["season"] < s) & df["is_d1_game"] & df["actual_margin"].notna()]
        te = df[(df["season"] == s) & df["is_d1_game"] & df["v2_margin"].notna()]
        if len(tr) < 100 or len(te) == 0:
            continue
        # Fit margin model on tr to get calibrated slope without peeking at te
        m_fit = StandardizedRidge(alpha=250.0).fit(tr[m_cols].values, tr["actual_margin"].values)
        tr_m_hat = m_fit.predict(tr[m_cols].values)
        cal = CalibratedLogistic(alpha=5.0).fit(
            np.column_stack([tr_m_hat, tr["is_home"].values]),
            tr["home_win"].values,
        )
        df.loc[te.index, "v2_home_win_prob"] = cal.predict_proba(
            np.column_stack([te["v2_margin"].values, te["is_home"].values])
        )

    # 1H Margin & 1H Total models (trained strictly on 2025 -> OOS 2026 -> holdout 2027)
    h1_m_cols = ["v2_margin", "is_home", "h1_frac_diff", "momentum_diff"]
    h1_t_cols = ["v2_total", "expected_poss", "h1_frac_sum", "foul_rate_sum"]
    df["v2_h1_margin"] = np.nan
    df["v2_h1_total"] = np.nan
    for s in [2026, 2027]:
        tr = df[(df["season"] >= 2025) & (df["season"] < s) & df["is_d1_game"] & df["actual_h1_margin"].notna() & df["v2_margin"].notna()]
        te = df[(df["season"] == s) & df["is_d1_game"] & df["actual_h1_margin"].notna() & df["v2_margin"].notna()]
        if len(tr) >= 100 and len(te) > 0:
            df.loc[te.index, "v2_h1_margin"] = StandardizedRidge(alpha=100.0).fit(
                tr[h1_m_cols].values, tr["actual_h1_margin"].values
            ).predict(te[h1_m_cols].values)
            df.loc[te.index, "v2_h1_total"] = StandardizedRidge(alpha=100.0).fit(
                tr[h1_t_cols].values, tr["actual_h1_total"].values
            ).predict(te[h1_t_cols].values)

    print("[5/6] Computing OOS metrics, bootstrap CIs, ATS/Totals hit rates, calibration, and bias slices...")
    ev = df[df["season"].isin(eval_seasons) & df["is_d1_game"] & df["v2_margin"].notna() & df["market_spread_home"].notna()].copy()
    ev_tot = ev[ev["market_total"].notna()].copy()
    ev_ml = ev[ev["market_home_win_prob"].notna()].copy()
    mkt_margin = -ev["market_spread_home"].values

    # Core 2023-26 OOS comparison
    metrics_oos = {
        "n_games_spread": int(len(ev)),
        "n_games_total": int(len(ev_tot)),
        "n_games_ml": int(len(ev_ml)),
        "margin_mae": {
            "v2": round(mae(ev["actual_margin"].values, ev["v2_margin"].values), 4),
            "frozen": round(mae(ev["actual_margin"].values, ev["frozen_margin"].values), 4),
            "baseline": round(mae(ev["actual_margin"].values, ev["baseline_margin"].values), 4),
            "market_close": round(mae(ev["actual_margin"].values, mkt_margin), 4),
        },
        "margin_rmse": {
            "v2": round(rmse(ev["actual_margin"].values, ev["v2_margin"].values), 4),
            "frozen": round(rmse(ev["actual_margin"].values, ev["frozen_margin"].values), 4),
            "baseline": round(rmse(ev["actual_margin"].values, ev["baseline_margin"].values), 4),
            "market_close": round(rmse(ev["actual_margin"].values, mkt_margin), 4),
        },
        "margin_mae_ci_v2_minus": {
            "frozen": bootstrap_diff_ci(ev["actual_margin"].values, ev["v2_margin"].values, ev["frozen_margin"].values, "mae"),
            "baseline": bootstrap_diff_ci(ev["actual_margin"].values, ev["v2_margin"].values, ev["baseline_margin"].values, "mae"),
            "market_close": bootstrap_diff_ci(ev["actual_margin"].values, ev["v2_margin"].values, mkt_margin, "mae"),
        },
        "total_mae": {
            "v2": round(mae(ev_tot["actual_total"].values, ev_tot["v2_total"].values), 4),
            "frozen": round(mae(ev_tot["actual_total"].values, ev_tot["frozen_total"].values), 4),
            "baseline": round(mae(ev_tot["actual_total"].values, ev_tot["baseline_total"].values), 4),
            "market_close": round(mae(ev_tot["actual_total"].values, ev_tot["market_total"].values), 4),
        },
        "total_rmse": {
            "v2": round(rmse(ev_tot["actual_total"].values, ev_tot["v2_total"].values), 4),
            "frozen": round(rmse(ev_tot["actual_total"].values, ev_tot["frozen_total"].values), 4),
            "baseline": round(rmse(ev_tot["actual_total"].values, ev_tot["baseline_total"].values), 4),
            "market_close": round(rmse(ev_tot["actual_total"].values, ev_tot["market_total"].values), 4),
        },
        "total_mae_ci_v2_minus": {
            "frozen": bootstrap_diff_ci(ev_tot["actual_total"].values, ev_tot["v2_total"].values, ev_tot["frozen_total"].values, "mae"),
            "baseline": bootstrap_diff_ci(ev_tot["actual_total"].values, ev_tot["v2_total"].values, ev_tot["baseline_total"].values, "mae"),
            "market_close": bootstrap_diff_ci(ev_tot["actual_total"].values, ev_tot["v2_total"].values, ev_tot["market_total"].values, "mae"),
        },
        "ml_brier": {
            "v2": round(brier(ev_ml["home_win"].values, ev_ml["v2_home_win_prob"].values), 5),
            "frozen": round(brier(ev_ml["home_win"].values, ev_ml["frozen_home_win_prob"].values), 5),
            "baseline": round(brier(ev_ml["home_win"].values, ev_ml["baseline_home_win_prob"].values), 5),
            "market_close": round(brier(ev_ml["home_win"].values, ev_ml["market_home_win_prob"].values), 5),
        },
        "ml_log_loss": {
            "v2": round(log_loss(ev_ml["home_win"].values, ev_ml["v2_home_win_prob"].values), 5),
            "frozen": round(log_loss(ev_ml["home_win"].values, ev_ml["frozen_home_win_prob"].values), 5),
            "baseline": round(log_loss(ev_ml["home_win"].values, ev_ml["baseline_home_win_prob"].values), 5),
            "market_close": round(log_loss(ev_ml["home_win"].values, ev_ml["market_home_win_prob"].values), 5),
        },
        "ml_brier_ci_v2_minus": {
            "frozen": bootstrap_diff_ci(ev_ml["home_win"].values, ev_ml["v2_home_win_prob"].values, ev_ml["frozen_home_win_prob"].values, "brier"),
            "market_close": bootstrap_diff_ci(ev_ml["home_win"].values, ev_ml["v2_home_win_prob"].values, ev_ml["market_home_win_prob"].values, "brier"),
        },
        "ml_calibration": calibration_buckets(ev_ml["home_win"].values, ev_ml["v2_home_win_prob"].values),
    }

    # ATS and Totals hit rates vs closing line (non-push games)
    def _ats_stats(sub: pd.DataFrame, pred_col: str, min_edge: float = 0.0) -> Dict[str, float]:
        mkt_m = -sub["market_spread_home"].values
        edge = sub[pred_col].values - mkt_m
        act_ats = sub["actual_margin"].values - mkt_m
        mask = (np.abs(edge) >= min_edge) & (act_ats != 0)
        if not np.any(mask):
            return {"n": 0, "hit_rate": 0.0}
        wins = ((edge[mask] > 0) & (act_ats[mask] > 0)) | ((edge[mask] < 0) & (act_ats[mask] < 0))
        return {"n": int(np.sum(mask)), "hit_rate": round(float(np.mean(wins)), 4)}

    def _tot_stats(sub: pd.DataFrame, pred_col: str, min_edge: float = 0.0) -> Dict[str, float]:
        mkt_t = sub["market_total"].values
        edge = sub[pred_col].values - mkt_t
        act_ou = sub["actual_total"].values - mkt_t
        mask = (np.abs(edge) >= min_edge) & (act_ou != 0)
        if not np.any(mask):
            return {"n": 0, "hit_rate": 0.0}
        wins = ((edge[mask] > 0) & (act_ou[mask] > 0)) | ((edge[mask] < 0) & (act_ou[mask] < 0))
        return {"n": int(np.sum(mask)), "hit_rate": round(float(np.mean(wins)), 4)}

    metrics_oos["ats_vs_close"] = {
        "v2_all": _ats_stats(ev, "v2_margin", 0.0),
        "v2_edge_ge_3": _ats_stats(ev, "v2_margin", 3.0),
        "v2_edge_ge_5": _ats_stats(ev, "v2_margin", 5.0),
        "frozen_all": _ats_stats(ev, "frozen_margin", 0.0),
    }
    metrics_oos["totals_vs_close"] = {
        "v2_all": _tot_stats(ev_tot, "v2_total", 0.0),
        "v2_edge_ge_3": _tot_stats(ev_tot, "v2_total", 3.0),
        "v2_edge_ge_5": _tot_stats(ev_tot, "v2_total", 5.0),
        "frozen_all": _tot_stats(ev_tot, "frozen_total", 0.0),
    }

    # Season-by-season breakdown
    by_season = {}
    for s in eval_seasons:
        sub = ev[ev["season"] == s]
        sub_t = ev_tot[ev_tot["season"] == s]
        by_season[str(s)] = {
            "n": int(len(sub)),
            "v2_margin_mae": round(mae(sub["actual_margin"].values, sub["v2_margin"].values), 4),
            "frozen_margin_mae": round(mae(sub["actual_margin"].values, sub["frozen_margin"].values), 4),
            "mkt_margin_mae": round(mae(sub["actual_margin"].values, -sub["market_spread_home"].values), 4),
            "v2_total_mae": round(mae(sub_t["actual_total"].values, sub_t["v2_total"].values), 4),
            "frozen_total_mae": round(mae(sub_t["actual_total"].values, sub_t["frozen_total"].values), 4),
            "mkt_total_mae": round(mae(sub_t["actual_total"].values, sub_t["market_total"].values), 4),
        }

    # 1H OOS (2026) and Final Holdout (2027)
    h1_26 = df[(df["season"] == 2026) & df["is_d1_game"] & df["v2_h1_margin"].notna()]
    h1_metrics_26 = {
        "n": int(len(h1_26)),
        "v2_h1_margin_mae": round(mae(h1_26["actual_h1_margin"].values, h1_26["v2_h1_margin"].values), 4),
        "frozen_h1_margin_mae": round(mae(h1_26["actual_h1_margin"].values, h1_26["frozen_h1_margin"].values), 4),
        "v2_h1_total_mae": round(mae(h1_26["actual_h1_total"].values, h1_26["v2_h1_total"].values), 4),
        "frozen_h1_total_mae": round(mae(h1_26["actual_h1_total"].values, h1_26["frozen_h1_total"].values), 4),
    }

    ho = df[(df["season"] == 2027) & df["is_d1_game"] & df["v2_margin"].notna()]
    holdout_27 = {
        "n_d1_games": int(len(ho)),
        "date_range": f"{ho['game_date'].min()} to {ho['game_date'].max()}",
        "margin_mae": {
            "v2": round(mae(ho["actual_margin"].values, ho["v2_margin"].values), 4),
            "frozen": round(mae(ho["actual_margin"].values, ho["frozen_margin"].values), 4),
            "baseline": round(mae(ho["actual_margin"].values, ho["baseline_margin"].values), 4),
        },
        "total_mae": {
            "v2": round(mae(ho["actual_total"].values, ho["v2_total"].values), 4),
            "frozen": round(mae(ho["actual_total"].values, ho["frozen_total"].values), 4),
            "baseline": round(mae(ho["actual_total"].values, ho["baseline_total"].values), 4),
        },
        "ml_brier": {
            "v2": round(brier(ho["home_win"].values, ho["v2_home_win_prob"].values), 5),
            "frozen": round(brier(ho["home_win"].values, ho["frozen_home_win_prob"].values), 5),
            "baseline": round(brier(ho["home_win"].values, ho["baseline_home_win_prob"].values), 5),
        },
        "h1_margin_mae": {
            "v2": round(mae(ho["actual_h1_margin"].values, ho["v2_h1_margin"].values), 4),
            "frozen": round(mae(ho["actual_h1_margin"].values, ho["frozen_h1_margin"].values), 4),
        },
        "h1_total_mae": {
            "v2": round(mae(ho["actual_h1_total"].values, ho["v2_h1_total"].values), 4),
            "frozen": round(mae(ho["actual_h1_total"].values, ho["frozen_h1_total"].values), 4),
        },
        "total_bias_v2": round(float(np.mean(ho["v2_total"].values - ho["actual_total"].values)), 4),
        "total_bias_frozen": round(float(np.mean(ho["frozen_total"].values - ho["actual_total"].values)), 4),
    }

    # Bias slicing on 2023-26 OOS
    ev["month"] = ev["tipoff_utc"].dt.month
    bias_slices = {
        "home_bias_mean_err": round(float(np.mean(ev[ev["is_home"] == 1]["v2_margin"] - ev[ev["is_home"] == 1]["actual_margin"])), 4),
        "neutral_bias_mean_err": round(float(np.mean(ev[ev["is_home"] == 0]["v2_margin"] - ev[ev["is_home"] == 0]["actual_margin"])), 4),
        "total_bias_v2": round(float(np.mean(ev_tot["v2_total"] - ev_tot["actual_total"])), 4),
        "total_bias_frozen": round(float(np.mean(ev_tot["frozen_total"] - ev_tot["actual_total"])), 4),
        "early_nov_dec_margin_mae_v2": round(mae(ev[ev["month"].isin([11, 12])]["actual_margin"].values, ev[ev["month"].isin([11, 12])]["v2_margin"].values), 4),
        "early_nov_dec_margin_mae_mkt": round(mae(ev[ev["month"].isin([11, 12])]["actual_margin"].values, -ev[ev["month"].isin([11, 12])]["market_spread_home"].values), 4),
        "late_jan_apr_margin_mae_v2": round(mae(ev[~ev["month"].isin([11, 12])]["actual_margin"].values, ev[~ev["month"].isin([11, 12])]["v2_margin"].values), 4),
        "late_jan_apr_margin_mae_mkt": round(mae(ev[~ev["month"].isin([11, 12])]["actual_margin"].values, -ev[~ev["month"].isin([11, 12])]["market_spread_home"].values), 4),
        "high_tempo_total_bias": round(float(np.mean(ev_tot[ev_tot["expected_poss"] >= 70.0]["v2_total"] - ev_tot[ev_tot["expected_poss"] >= 70.0]["actual_total"])), 4),
        "low_tempo_total_bias": round(float(np.mean(ev_tot[ev_tot["expected_poss"] <= 65.0]["v2_total"] - ev_tot[ev_tot["expected_poss"] <= 65.0]["actual_total"])), 4),
    }

    print("[6/6] Running adversarial break-it checks (shuffled labels, late-scratch replay, sim convergence)...")
    # Shuffled-label test on 2026
    rng = np.random.default_rng(1337)
    tr26 = df[(df["season"] >= min_tr_m) & (df["season"] < 2026) & df["is_d1_game"] & df["actual_margin"].notna()]
    te26 = df[(df["season"] == 2026) & df["is_d1_game"] & df["actual_margin"].notna()]
    shuf_y_m = rng.permutation(tr26["actual_margin"].values)
    shuf_pred_m = StandardizedRidge(alpha=250.0).fit(tr26[m_cols].values, shuf_y_m).predict(te26[m_cols].values)
    shuf_y_t = rng.permutation(tr26["actual_total"].values)
    shuf_pred_t = StandardizedRidge(alpha=350.0).fit(tr26[t_cols].values, shuf_y_t).predict(te26[t_cols].values)
    shuffled_test = {
        "real_2026_margin_mae": round(mae(te26["actual_margin"].values, te26["v2_margin"].values), 4),
        "shuffled_2026_margin_mae": round(mae(te26["actual_margin"].values, shuf_pred_m), 4),
        "real_2026_total_mae": round(mae(te26["actual_total"].values, te26["v2_total"].values), 4),
        "shuffled_2026_total_mae": round(mae(te26["actual_total"].values, shuf_pred_t), 4),
        "passed": bool(mae(te26["actual_margin"].values, shuf_pred_m) > mae(te26["actual_margin"].values, te26["v2_margin"].values) + 2.0),
    }

    # Late-scratch replay on a real 2026-27 holdout game with a high-impact star (gs_pm >= 0.40)
    sample_game = None
    top_aid, top_p, roster_s = None, None, {}
    for _, cand_g in ho.tail(250).iloc[::-1].iterrows():
        r_cand = latest_rosters.get(int(cand_g["home_id"]), {})
        if not r_cand:
            continue
        aid_c, p_c = max(r_cand.items(), key=lambda kv: kv[1]["min_share"] * kv[1]["gs_pm"])
        if p_c["gs_pm"] >= 0.40 and p_c["mpg"] >= 26.0:
            sample_game, roster_s, top_aid, top_p = cand_g, r_cand, aid_c, p_c
            break
    if sample_game is None:
        sample_game = ho.tail(10).iloc[0]
        roster_s = latest_rosters.get(int(sample_game["home_id"]), {})
        if roster_s:
            top_aid, top_p = max(roster_s.items(), key=lambda kv: kv[1]["min_share"] * kv[1]["gs_pm"])
    late_scratch = {"ran": False}
    if roster_s and top_aid is not None:
        pts_shift, diag_s = apply_injury_scratch(roster_s, {top_aid})
        sim_pre = simulate_game(float(sample_game["v2_margin"]), float(sample_game["v2_total"]), float(sample_game["expected_poss"]), n_sims=50_000, seed=42)
        sim_post = simulate_game(float(sample_game["v2_margin"]) + pts_shift, float(sample_game["v2_total"]) + 0.5 * pts_shift, float(sample_game["expected_poss"]), n_sims=50_000, seed=42)
        late_scratch = {
            "ran": True,
            "game": f"{sample_game['away_location']} @ {sample_game['home_location']} ({sample_game['game_date']})",
            "scratched_player": top_p["name"],
            "player_mpg": round(top_p["mpg"], 1),
            "player_gs_pm": round(top_p["gs_pm"], 3),
            "margin_pre": round(sim_pre.mean_margin, 2),
            "margin_post": round(sim_post.mean_margin, 2),
            "margin_shift": round(pts_shift, 2),
            "win_prob_pre": round(sim_pre.home_win_prob, 4),
            "win_prob_post": round(sim_post.home_win_prob, 4),
            "passed": bool(pts_shift < -0.5 and sim_post.home_win_prob < sim_pre.home_win_prob),
        }

    sim_conv = convergence_check()

    result = {
        "runtime_sec": round(time.time() - t0, 1),
        "ablation_margin": {"kept": kept_m, "rejected": rej_m, "log": ab_log_m},
        "ablation_total": {"kept": kept_t, "rejected": rej_t, "log": ab_log_t},
        "oos_2023_2026": metrics_oos,
        "by_season": by_season,
        "h1_oos_2026": h1_metrics_26,
        "holdout_2027": holdout_27,
        "bias_slices": bias_slices,
        "shuffled_label_test": shuffled_test,
        "late_scratch_replay": late_scratch,
        "sim_convergence": sim_conv,
    }
    save_path.parent.mkdir(parents=True, exist_ok=True)
    with open(save_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    return result


if __name__ == "__main__":
    res = run_full_backtest()
    print(json.dumps(res, indent=2))
