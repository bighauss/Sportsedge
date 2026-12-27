"""Tests for versioned PGA tournament_sim determinism wrapper (frozen simulator untouched). PAPER / 0u."""
from __future__ import annotations

import copy
import itertools
import json
import unittest

from models.pga import tournament_sim as F
from models.pga import tournament_sim_wrapper as W


def _player(pid: str, sg_ott=0.4, sg_app=0.3, sg_arg=0.1, sg_putt=0.2, round_sd=2.5):
    return {
        "player_id": pid,
        "source_status": "PREGAME_VERIFIED",
        "sg_ott": sg_ott,
        "sg_app": sg_app,
        "sg_arg": sg_arg,
        "sg_putt": sg_putt,
        "round_sd": round_sd,
    }


class TestPgaTournamentSimWrapper(unittest.TestCase):
    def test_permutation_invariance_all_permutations(self):
        base = [_player("P3", 0.1), _player("P1", 0.5), _player("P2", 0.3)]
        # Confirm frozen simulator alone is order-sensitive
        raw_a = F.simulate(base, n=200, seed=17)
        raw_b = F.simulate(list(reversed(base)), n=200, seed=17)
        self.assertNotEqual(
            json.dumps(raw_a["players"], sort_keys=True),
            json.dumps(raw_b["players"], sort_keys=True),
        )
        # Wrapper yields identical canonical JSON across all 6 permutations
        canon = json.dumps(W.simulate_deterministic(base, n=200, seed=17), sort_keys=True)
        for perm in itertools.permutations(base):
            got = json.dumps(W.simulate_deterministic(list(perm), n=200, seed=17), sort_keys=True)
            self.assertEqual(got, canon)

    def test_matches_frozen_on_canonically_sorted_input(self):
        field = [_player("Z9", 0.2), _player("A1", 0.6), _player("M5", 0.4), _player("B2", -0.1)]
        sorted_field = sorted(field, key=lambda p: p["player_id"])
        frozen_res = F.simulate(sorted_field, n=300, seed=42, common_sd=0.5)
        wrapped_res = W.simulate_deterministic(field, n=300, seed=42, common_sd=0.5)
        self.assertEqual(wrapped_res["players"], frozen_res["players"])
        self.assertEqual(list(wrapped_res["players"].keys()), ["A1", "B2", "M5", "Z9"])
        self.assertEqual(wrapped_res["status"], "UNCALIBRATED_PAPER_0U")
        self.assertTrue(wrapped_res["input_order_canonicalized"])

    def test_does_not_mutate_caller_list(self):
        field = [_player("P2"), _player("P1")]
        snap = copy.deepcopy(field)
        W.simulate_deterministic(field, n=50, seed=7)
        self.assertEqual(field, snap)

    def test_adversarial_invalid_inputs_fail_closed(self):
        with self.assertRaises(ValueError):
            W.simulate_deterministic([_player("P1")], n=10)
        with self.assertRaises(ValueError):
            W.simulate_deterministic([_player("P1"), _player("P1")], n=10)
        bad_src = _player("P2")
        bad_src["source_status"] = "UNVERIFIED"
        with self.assertRaises(ValueError):
            W.simulate_deterministic([_player("P1"), bad_src], n=10)
        bad_sd = _player("P2", round_sd=0.0)
        with self.assertRaises(ValueError):
            W.simulate_deterministic([_player("P1"), bad_sd], n=10)
        bad_sg = _player("P2", sg_ott=float("nan"))
        with self.assertRaises(ValueError):
            W.simulate_deterministic([_player("P1"), bad_sg], n=10)


    def test_no_cut_event_has_no_make_cut_probability(self):
        """Regression: an event without a cut reported make_cut 0.0, a certain miss, for every golfer."""
        field = [_player("P1"), _player("P2")]
        res = W.simulate_deterministic(field, n=50, seed=7, cut_after=None)
        self.assertTrue(all(v["make_cut"] is None for v in res["players"].values()))
        self.assertIn("NO_CUT_EVENT", res["limitations"])
        with_cut = W.simulate_deterministic(field, n=50, seed=7)
        self.assertTrue(all(v["make_cut"] == 1 for v in with_cut["players"].values()))
        self.assertNotIn("NO_CUT_EVENT", with_cut["limitations"])


if __name__ == "__main__":
    unittest.main()
