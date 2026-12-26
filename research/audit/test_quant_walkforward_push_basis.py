"""Synthetic conditional and three-outcome probability diagnostics."""
import unittest
from quant_walkforward_baseline import run_walkforward_baseline
from test_quant_walkforward_event_integrity import row

class PushBasis(unittest.TestCase):
    def test_explicit_unconditional_conditioned_on_decision(self):
        a=row(line="44")
        b=row(event="E2",day=11,line="44",p_model=".45",p_push=".10",p_model_basis="unconditional_win")
        out=run_walkforward_baseline([a,b],min_prior=1)
        self.assertEqual(out["model_matched_n"],1)
        self.assertAlmostEqual(out["model_brier_on_matched"],.25,places=6)
        self.assertEqual(out["three_outcome_evaluated_n"],1)
    def test_missing_basis_does_not_invent_model_probability(self):
        a=row(line="44")
        b=row(event="E2",day=11,line="44",p_model=".45",p_push=".10")
        out=run_walkforward_baseline([a,b],min_prior=1)
        self.assertEqual(out["evaluated_n"],1)
        self.assertEqual(out["model_matched_n"],0)
        self.assertEqual(out["probability_semantics_counts"]["PUSH_BASIS_UNVERIFIED"],2)
    def test_explicit_conditional_and_push_in_three_outcome(self):
        a=row(line="44")
        b=row(event="E2",day=11,line="44",p_model=".5",p_push=".10",p_model_basis="conditional_on_decision",outcome="P")
        c=row(event="E3",day=12,line="44",p_model=".5",p_push=".10",p_model_basis="conditional_on_decision")
        out=run_walkforward_baseline([a,b,c],min_prior=1)
        self.assertEqual(out["valid_decided_rows"],2)
        self.assertEqual(out["push_rows_excluded_from_binary_scoring"],1)
        self.assertEqual(out["evaluated_n"],1)
        self.assertEqual(out["three_outcome_evaluated_n"],2)
        self.assertAlmostEqual(out["three_outcome_brier"],(.45**2+.45**2+.9**2+(.45-1)**2+.45**2+.1**2)/2,places=6)
    def test_invalid_mass_not_used_for_training(self):
        a=row(line="44",p_model=".8",p_push=".3",p_model_basis="unconditional_win")
        b=row(event="E2",day=11,line="44",p_model=".5",p_model_basis="conditional_on_decision")
        out=run_walkforward_baseline([a,b],min_prior=1)
        self.assertEqual(out["valid_decided_rows"],1)
        self.assertEqual(out["evaluated_n"],0)
        self.assertEqual(len(out["invalid_rows"]),1)
    def test_nfl_moneyline_unknown_tie_held_not_scored(self):
        a=row(sport="NFL",market="ML",line="",side="home")
        b=row(sport="NFL",event="E2",day=11,market="ML",line="",side="home")
        out=run_walkforward_baseline([a,b],min_prior=1)
        self.assertEqual(out["evaluated_n"],1)
        self.assertEqual(out["model_matched_n"],0)
