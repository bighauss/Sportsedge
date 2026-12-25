import unittest
import numpy as np
from research.nfl_usage_props.qb_workload_ledger import allocate, PoolError, FIELDS

PID = "00-0000001"
ARGS = dict(game_id="fixture", team="BUF", starter_binding=dict(game_id="fixture", team="BUF", gsis_id=PID),
            roster_roles={PID: "QB"}, inactive_ids=[], attempt_share=.8, seed=99)
DRAWS = dict(attempts=[30, 0, 19], completions=[20, 0, 19], pass_tds=[3, 0, 1])


class TestQBLedger(unittest.TestCase):
    def test_conservation_nested_and_seed(self):
        out = allocate(DRAWS, **ARGS)
        again = allocate(DRAWS, **ARGS)
        for k in FIELDS:
            np.testing.assert_array_equal(out["starter"][k] + out["unpriced_residual"][k], DRAWS[k])
            np.testing.assert_array_equal(out["starter"][k], again["starter"][k])
        for bucket in ("starter", "unpriced_residual"):
            d = out[bucket]
            self.assertTrue(np.all(d["pass_tds"] <= d["completions"]))
            self.assertTrue(np.all(d["completions"] <= d["attempts"]))
        self.assertEqual(out["gsis_id"], PID)

    def test_fail_closed(self):
        for change in [
            dict(starter_binding=None), dict(inactive_ids=None), dict(inactive_ids=[PID]),
            dict(team="GB"), dict(roster_roles={PID: "WR"}), dict(game_id="wrong"),
            dict(attempt_share=None), dict(attempt_share=0), dict(attempt_share=float("nan")),
        ]:
            with self.subTest(change=change), self.assertRaises(PoolError):
                allocate(DRAWS, **(ARGS | change))

    def test_invalid_ledger(self):
        for draws in [
            DRAWS | {"pass_tds": [21, 0, 1]},
            DRAWS | {"completions": [31, 0, 1]},
            DRAWS | {"attempts": [30.1, 0, 19]},
            DRAWS | {"attempts": [30]},
        ]:
            with self.subTest(draws=draws), self.assertRaisesRegex(PoolError, "QB_TEAM_PASS_LEDGER_INVALID"):
                allocate(draws, **ARGS)

    def test_full_share(self):
        out = allocate(DRAWS, **(ARGS | {"attempt_share": 1}))
        for k in FIELDS:
            np.testing.assert_array_equal(out["starter"][k], DRAWS[k])
            self.assertFalse(out["unpriced_residual"][k].any())
