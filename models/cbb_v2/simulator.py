"""Unified correlated Monte Carlo game simulator for CBB v2.

Simulates correlated 1H & 2H possessions, heavy-tailed Student-t shooting/scoring
residuals, shared game pace, and exact 5-minute overtime mechanics.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np


@dataclass
class GameSimResult:
    n_sims: int
    mean_margin: float
    sd_margin: float
    mean_total: float
    sd_total: float
    mean_home_pts: float
    mean_away_pts: float
    home_win_prob: float
    ot_prob: float
    mean_h1_margin: float
    sd_h1_margin: float
    mean_h1_total: float
    sd_h1_total: float
    margin_ci_80: tuple[float, float]
    total_ci_80: tuple[float, float]
    margin_samples: np.ndarray
    total_samples: np.ndarray
    h1_margin_samples: np.ndarray
    h1_total_samples: np.ndarray

    def prob_home_cover(self, home_spread: float) -> float:
        """Probability home covers home_spread (e.g., home_spread=-5.5 -> margin > 5.5)."""
        push = np.mean(self.margin_samples == -home_spread)
        win = np.mean(self.margin_samples > -home_spread)
        return float(win / max(1.0 - push, 1e-9))

    def prob_over(self, total_line: float) -> float:
        push = np.mean(self.total_samples == total_line)
        over = np.mean(self.total_samples > total_line)
        return float(over / max(1.0 - push, 1e-9))

    def prob_h1_home_cover(self, h1_home_spread: float) -> float:
        push = np.mean(self.h1_margin_samples == -h1_home_spread)
        win = np.mean(self.h1_margin_samples > -h1_home_spread)
        return float(win / max(1.0 - push, 1e-9))

    def prob_h1_over(self, h1_total_line: float) -> float:
        push = np.mean(self.h1_total_samples == h1_total_line)
        over = np.mean(self.h1_total_samples > h1_total_line)
        return float(over / max(1.0 - push, 1e-9))


def simulate_game(
    proj_margin: float,
    proj_total: float,
    proj_poss: float = 67.5,
    proj_h1_margin: Optional[float] = None,
    proj_h1_total: Optional[float] = None,
    sd_margin: float = 11.2,
    sd_total: float = 16.5,
    df_t: float = 14.0,
    n_sims: int = 50_000,
    seed: int = 42,
) -> GameSimResult:
    """Vectorized correlated 1H/2H + OT Monte Carlo simulator."""
    rng = np.random.default_rng(seed)

    # Split regulation expectations into 1H and 2H (note: proj_total includes ~0.95 pts OT expectation)
    ot_pts_adj = 0.85
    reg_total = max(80.0, proj_total - ot_pts_adj)
    h1_tot_mu = proj_h1_total if proj_h1_total is not None else 0.472 * reg_total
    h2_tot_mu = max(35.0, reg_total - h1_tot_mu)
    h1_mgn_mu = proj_h1_margin if proj_h1_margin is not None else 0.472 * proj_margin
    h2_mgn_mu = proj_margin - h1_mgn_mu

    # Shared game pace factor induces realistic positive correlation between home & away scoring
    poss_sd = 4.2
    poss_sim = np.clip(rng.normal(proj_poss, poss_sd, size=n_sims), 45.0, 95.0)
    pace_ratio = poss_sim / max(proj_poss, 45.0)

    # Student-t shocks for heavy-tailed shooting variance (df=14 matches CBB residual kurtosis)
    t_scale = np.sqrt((df_t - 2.0) / df_t)
    # Margin and Total are nearly orthogonal given pace, with slight half-to-half independence
    sd_m_h1 = sd_margin * 0.69
    sd_m_h2 = sd_margin * 0.72
    # Total variance splits between pace variance (already in pace_ratio) and shooting variance
    pace_tot_var = (reg_total * (poss_sd / max(proj_poss, 45.0))) ** 2
    shoot_tot_sd = np.sqrt(max(25.0, sd_total ** 2 - pace_tot_var))
    sd_t_h1 = shoot_tot_sd * 0.68
    sd_t_h2 = shoot_tot_sd * 0.73

    z_m1 = rng.standard_t(df_t, size=n_sims) * t_scale
    z_m2 = rng.standard_t(df_t, size=n_sims) * t_scale
    z_t1 = rng.standard_t(df_t, size=n_sims) * t_scale
    z_t2 = rng.standard_t(df_t, size=n_sims) * t_scale

    h1_tot = np.clip(h1_tot_mu * pace_ratio + sd_t_h1 * z_t1, 20.0, 140.0)
    h2_tot = np.clip(h2_tot_mu * pace_ratio + sd_t_h2 * z_t2, 20.0, 150.0)
    h1_mgn = h1_mgn_mu + sd_m_h1 * z_m1
    h2_mgn = h2_mgn_mu + sd_m_h2 * z_m2

    h1_home = np.round(0.5 * (h1_tot + h1_mgn)).clip(5.0, None)
    h1_away = np.round(0.5 * (h1_tot - h1_mgn)).clip(5.0, None)
    h2_home = np.round(0.5 * (h2_tot + h2_mgn)).clip(5.0, None)
    h2_away = np.round(0.5 * (h2_tot - h2_mgn)).clip(5.0, None)

    home_pts = h1_home + h2_home
    away_pts = h1_away + h2_away

    # Exact 5-minute OT simulation for regulation ties (5/40 = 12.5% of regulation)
    tied = home_pts == away_pts
    ot_prob = float(np.mean(tied))
    ot_round = 0
    while np.any(tied) and ot_round < 6:
        k = int(np.sum(tied))
        ot_tot_mu = (reg_total / 8.0) * 1.12  # OT has slightly higher scoring from late fouling
        ot_mgn_mu = proj_margin / 8.0
        ot_tot = np.clip(rng.normal(ot_tot_mu, 5.0, size=k), 4.0, 45.0)
        ot_mgn = rng.normal(ot_mgn_mu, 4.2, size=k)
        dh = np.round(0.5 * (ot_tot + ot_mgn)).clip(0.0, None)
        da = np.round(0.5 * (ot_tot - ot_mgn)).clip(0.0, None)
        home_pts[tied] += dh
        away_pts[tied] += da
        tied = home_pts == away_pts
        ot_round += 1
    # Break any residual 6OT tie
    if np.any(tied):
        coin = rng.random(int(np.sum(tied))) < 0.5
        home_pts[tied] += np.where(coin, 1.0, 0.0)
        away_pts[tied] += np.where(coin, 0.0, 1.0)

    margin = home_pts - away_pts
    total = home_pts + away_pts
    h1_margin = h1_home - h1_away
    h1_total = h1_home + h1_away

    return GameSimResult(
        n_sims=n_sims,
        mean_margin=float(np.mean(margin)),
        sd_margin=float(np.std(margin)),
        mean_total=float(np.mean(total)),
        sd_total=float(np.std(total)),
        mean_home_pts=float(np.mean(home_pts)),
        mean_away_pts=float(np.mean(away_pts)),
        home_win_prob=float(np.mean(margin > 0)),
        ot_prob=ot_prob,
        mean_h1_margin=float(np.mean(h1_margin)),
        sd_h1_margin=float(np.std(h1_margin)),
        mean_h1_total=float(np.mean(h1_total)),
        sd_h1_total=float(np.std(h1_total)),
        margin_ci_80=(float(np.percentile(margin, 10)), float(np.percentile(margin, 90))),
        total_ci_80=(float(np.percentile(total, 10)), float(np.percentile(total, 90))),
        margin_samples=margin,
        total_samples=total,
        h1_margin_samples=h1_margin,
        h1_total_samples=h1_total,
    )


def convergence_check(
    proj_margin: float = 5.5,
    proj_total: float = 146.0,
    counts: List[int] = [10_000, 50_000, 100_000, 250_000],
    seed: int = 2027,
) -> List[Dict[str, float]]:
    """Blueprint Section 15 convergence test across 10k, 50k, 100k, 250k simulations."""
    rows = []
    for n in counts:
        r = simulate_game(proj_margin, proj_total, n_sims=n, seed=seed)
        rows.append({
            "n_sims": n,
            "mean_margin": round(r.mean_margin, 4),
            "mean_total": round(r.mean_total, 4),
            "home_win_prob": round(r.home_win_prob, 5),
            "ot_prob": round(r.ot_prob, 5),
            "p_cover_5_5": round(r.prob_home_cover(-5.5), 5),
            "p_over_146": round(r.prob_over(146.0), 5),
        })
    return rows
