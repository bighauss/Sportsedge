"""Expected team points that the simulator is anchored on. PAPER / 0u.

The frozen R2 projection (`models/nfl/game_model_r2`) is read, never edited. Two linear corrections were
fitted on 2019-2024 regular-season finals only (`fit`): R2's margins are too narrow and its totals too wide.
"""
import numpy as np


def fit(a):
    m, t = a.mu_home - a.mu_away, a.mu_home + a.mu_away
    y, yt = a.home_score - a.away_score, a.home_score + a.away_score
    b = float((m * y).sum() / (m * m).sum())
    s, c = np.polyfit(t, yt, 1)
    return {"margin_scale": b, "total_scale": float(s), "total_add": float(c)}


def expected_points(mu_home, mu_away, cal=None):
    c = cal or {"margin_scale": 1.0, "total_scale": 1.0, "total_add": 0.0}
    m, t = c["margin_scale"] * (mu_home - mu_away), c["total_add"] + c["total_scale"] * (mu_home + mu_away)
    return max((t + m) / 2, 3.0), max((t - m) / 2, 3.0)
