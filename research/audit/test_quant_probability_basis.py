"""quant_evidence must use the same p_model_basis contract as the walk-forward baseline. Synthetic only."""
import unittest
from quant_evidence import replay
from test_quant_evidence import BASE


class ProbabilityBasis(unittest.TestCase):
    def brier(self, **kw):
        return replay([dict(BASE, outcome="W", **kw)])["overall"]["brier"]

    def test_conditional_basis_with_push_is_not_conditioned_twice(self):
        b = self.brier(p_model="0.6", p_push="0.1", p_model_basis="conditional_on_decision")
        self.assertAlmostEqual(b, (0.6 - 1) ** 2, places=6)

    def test_unconditional_basis_with_push_is_conditioned_once(self):
        b = self.brier(p_model="0.6", p_push="0.1", p_model_basis="unconditional_win")
        self.assertAlmostEqual(b, (0.6 / 0.9 - 1) ** 2, places=6)

    def test_undeclared_basis_keeps_legacy_unconditional_default(self):
        b = self.brier(p_model="0.6", p_push="0.1")
        self.assertAlmostEqual(b, (0.6 / 0.9 - 1) ** 2, places=6)

    def test_invalid_basis_rejected(self):
        out = replay([dict(BASE, p_model="0.6", p_model_basis="maybe")])
        self.assertEqual(out["eligible"], 0)

    def test_half_point_line_without_basis_still_scores(self):
        self.assertIsNotNone(self.brier())
