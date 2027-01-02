"""Unit, leakage, adversarial, and frozen-file integrity tests for CBB v2."""
from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from models.cbb_v2.data_layer import (
    assign_d1_membership_asof,
    parse_linescore_halves,
    validate_external_ratings_no_leakage,
)
from models.cbb_v2.efficiency import build_chronological_ratings, estimate_possessions
from models.cbb_v2.features import apply_injury_scratch
from models.cbb_v2.simulator import convergence_check, simulate_game


REPO_ROOT = Path(__file__).resolve().parents[2]


class TestCBBv2(unittest.TestCase):
    def test_frozen_files_unmodified(self):
        """Frozen CBB model and engine v5 SHA-256 prefixes must remain untouched."""
        cbb_sha = hashlib.sha256((REPO_ROOT / "models/cbb/sportsedge_cbb_model.py").read_bytes()).hexdigest()
        eng_sha = hashlib.sha256((REPO_ROOT / "engine/sportsedge_v5.py").read_bytes()).hexdigest()
        self.assertTrue(cbb_sha.startswith("e5172772"), f"Frozen CBB model modified: {cbb_sha}")
        self.assertTrue(eng_sha.startswith("72ccaad7"), f"Frozen engine v5 modified: {eng_sha}")

    def test_linescore_parser_regulation_and_ot(self):
        reg = "[{'displayValue': '33', 'period': 1.0, 'value': 33.0}\n {'displayValue': '36', 'period': 2.0, 'value': 36.0}]"
        h1, h2, ot = parse_linescore_halves(reg)
        self.assertEqual((h1, h2, ot), (33.0, 36.0, 0))
        ot_s = "[{'period': 1.0, 'value': 37.0}, {'period': 2.0, 'value': 39.0}, {'period': 3.0, 'value': 13.0}]"
        h1, h2, ot = parse_linescore_halves(ot_s)
        self.assertEqual((h1, h2, ot), (37.0, 39.0, 1))

    def test_external_ratings_leakage_guard(self):
        games = pd.DataFrame({
            "game_id": [1001],
            "tipoff_utc": pd.to_datetime(["2026-02-15T19:00:00Z"], utc=True),
        })
        bad_ext = pd.DataFrame({
            "game_id": [1001],
            "team": ["Duke"],
            "source": ["Torvik"],
            "rating": [28.5],
            "as_of_utc": ["2026-02-15T21:00:00Z"],
        })
        with self.assertRaises(ValueError):
            validate_external_ratings_no_leakage(bad_ext, games)

        good_ext = bad_ext.copy()
        good_ext["as_of_utc"] = ["2026-02-15T15:00:00Z"]
        out = validate_external_ratings_no_leakage(good_ext, games)
        self.assertEqual(len(out), 1)

    def test_chronological_ratings_zero_future_leakage(self):
        """Perturbing future games' scores must produce bit-identical ratings for all earlier games."""
        rows = []
        dates = ["2026-01-01T18:00:00Z", "2026-01-05T18:00:00Z", "2026-01-10T18:00:00Z", "2026-01-15T18:00:00Z"]
        matchups = [(1, 2, 75, 68), (2, 3, 70, 72), (1, 3, 80, 74), (3, 1, 65, 82)]
        for i, (dt, (h, a, hs, as_)) in enumerate(zip(dates, matchups)):
            rows.append({
                "game_id": i + 1, "season": 2026,
                "tipoff_utc": pd.Timestamp(dt),
                "home_id": h, "away_id": a,
                "home_location": f"T{h}", "away_location": f"T{a}",
                "home_display_name": f"T{h}", "away_display_name": f"T{a}",
                "home_score": float(hs), "away_score": float(as_),
                "actual_margin": float(hs - as_), "actual_total": float(hs + as_),
                "neutral_site": False, "is_d1_game": True, "n_ot": 0,
                "h_field_goals_attempted": 60.0, "h_offensive_rebounds": 10.0,
                "h_tov_used": 12.0, "h_free_throws_attempted": 18.0,
                "a_field_goals_attempted": 58.0, "a_offensive_rebounds": 9.0,
                "a_tov_used": 13.0, "a_free_throws_attempted": 16.0,
            })
        g1 = pd.DataFrame(rows)
        g2 = g1.copy()
        # Drastically perturb game 4 (future)
        g2.loc[3, "home_score"] = 140.0
        g2.loc[3, "away_score"] = 40.0
        g2.loc[3, "actual_margin"] = 100.0
        g2.loc[3, "actual_total"] = 180.0

        r1 = build_chronological_ratings(g1, refit_every_days=1)
        r2 = build_chronological_ratings(g2, refit_every_days=1)
        for col in ["h_adjo", "h_adjd", "h_adjt", "h_elo", "lg_total_running"]:
            np.testing.assert_allclose(r1.loc[:2, col].values, r2.loc[:2, col].values, rtol=0, atol=0)

    def test_late_scratch_monotonic_impact(self):
        roster = {
            1: {"name": "Star Guard", "mpg": 34.0, "min_share": 0.17, "gs_pm": 0.52},
            2: {"name": "Starter Wing", "mpg": 30.0, "min_share": 0.15, "gs_pm": 0.30},
            3: {"name": "Bench Big", "mpg": 12.0, "min_share": 0.06, "gs_pm": 0.18},
            4: {"name": "Rest", "mpg": 124.0, "min_share": 0.62, "gs_pm": 0.22},
        }
        shift_star, _ = apply_injury_scratch(roster, {1})
        shift_bench, _ = apply_injury_scratch(roster, {3})
        shift_none, _ = apply_injury_scratch(roster, set())
        self.assertEqual(shift_none, 0.0)
        self.assertLess(shift_star, -1.5)
        self.assertLess(shift_star, shift_bench)

    def test_simulator_convergence_and_bounds(self):
        r = simulate_game(proj_margin=0.0, proj_total=144.0, n_sims=50_000, seed=7)
        self.assertAlmostEqual(r.home_win_prob, 0.5, delta=0.015)
        self.assertGreater(r.ot_prob, 0.02)
        self.assertLess(r.ot_prob, 0.09)
        self.assertAlmostEqual(r.mean_total, 144.0, delta=1.5)
        conv = convergence_check(counts=[10_000, 50_000])
        self.assertEqual(len(conv), 2)

    def test_possessions_formula(self):
        p = estimate_possessions(60, 10, 12, 20, ft_coeff=0.475)
        self.assertAlmostEqual(p, 71.5, places=5)



class TestD1MembershipAsOf(unittest.TestCase):
    """Dot NOT PASS 8309669085: whole-season >=12 count let future games change earlier eligibility."""

    @staticmethod
    def _games(rows):
        return pd.DataFrame(rows, columns=["season", "home_id", "away_id", "tipoff_utc"])

    def _base(self):
        rows = []
        # Team 1 and 2 play 12 games in 2025 -> D1 for 2026. Team 3 plays 11 in 2025.
        for k in range(12):
            rows.append((2025, 1, 2, pd.Timestamp("2024-11-05", tz="UTC") + pd.Timedelta(days=k)))
        for k in range(11):
            rows.append((2025, 3, 9 + k, pd.Timestamp("2024-11-05", tz="UTC") + pd.Timedelta(days=k)))
        # 2026: team 3 plays 11 games so far (would cross 12 with one more)
        for k in range(11):
            rows.append((2026, 3, 1, pd.Timestamp("2025-11-05", tz="UTC") + pd.Timedelta(days=k)))
        rows.append((2026, 1, 2, pd.Timestamp("2025-12-01", tz="UTC")))
        return rows

    def test_future_append_cannot_change_earlier_flags(self):
        base = self._base()
        a = assign_d1_membership_asof(self._games(base))
        future = base + [(2026, 3, 2, pd.Timestamp("2026-03-01", tz="UTC")),
                         (2026, 3, 2, pd.Timestamp("2026-03-02", tz="UTC"))]
        b = assign_d1_membership_asof(self._games(future))
        n = len(base)
        for col in ["home_is_d1", "away_is_d1", "is_d1_game", "d1_membership_basis"]:
            self.assertEqual(list(a[col]), list(b[col].iloc[:n]), col)

    def test_membership_uses_prior_season_only(self):
        a = assign_d1_membership_asof(self._games(self._base()))
        s26 = a[a["season"] == 2026]
        # team 3 had 11 games in 2025 -> not D1 in 2026 even after 11+ games in 2026
        self.assertFalse(s26[s26["home_id"] == 3]["home_is_d1"].any())
        self.assertTrue(bool(s26[(s26["home_id"] == 1) & (s26["away_id"] == 2)]["is_d1_game"].iloc[0]))

    def test_first_loaded_season_fails_closed(self):
        a = assign_d1_membership_asof(self._games(self._base()))
        s25 = a[a["season"] == 2025]
        self.assertFalse(s25["is_d1_game"].any())
        self.assertEqual(set(s25["d1_membership_basis"]), {"no_prior_season_fail_closed"})

    def test_mutation_whole_season_count_is_detected(self):
        """The 3592a176 rule (same-season count) must fail the invariance check."""
        def old_rule(df):
            c = pd.concat([df[["season", "home_id"]].rename(columns={"home_id": "tid"}),
                           df[["season", "away_id"]].rename(columns={"away_id": "tid"})]).groupby(["season", "tid"]).size()
            d1 = set(c[c >= 12].index)
            return [(s, h) in d1 for s, h in zip(df["season"], df["home_id"])]
        base = self._base()
        future = base + [(2026, 3, 2, pd.Timestamp("2026-03-01", tz="UTC"))]
        self.assertNotEqual(old_rule(self._games(base)), old_rule(self._games(future))[: len(base)])

if __name__ == "__main__":
    unittest.main()
