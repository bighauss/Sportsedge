"""Synthetic structural checks only; no authenticated pricing evidence."""
import unittest

from research.nfl_usage_props.shared_receiving_yards import allocate_receiving_yards


class SharedReceivingYards(unittest.TestCase):
    def test_exact_budget_and_explicit_residual(self):
        counts = {"a": 3, "b": 2, None: 1, "c": 0}
        rates = {"a": 10, "b": 20, None: 15}
        result = allocate_receiving_yards(85, 6, counts, rates)
        self.assertEqual(result, {"a": 30, "b": 40, None: 15, "c": 0})

    def test_negative_gross_and_zero(self):
        self.assertEqual(allocate_receiving_yards(-3, 2, {"a": 1, "b": 1}, {"a": 10, "b": 10}), {"a": -2, "b": -1})
        self.assertEqual(allocate_receiving_yards(0, 0, {None: 0}, {}), {None: 0})

    def test_deterministic_tie_not_input_order(self):
        self.assertEqual(allocate_receiving_yards(1, 3, {None: 1, "b": 1, "a": 1}, {"a": 1, "b": 1, None: 1}), {None: 0, "b": 0, "a": 1})

    def test_fail_closed(self):
        cases = [
            (1, 0, {"a": 0}, {}),
            (10, 2, {"a": 1}, {"a": 10}),
            (10, 1, {"a": -1, "b": 2}, {"a": 10, "b": 10}),
            (10, 1, {None: 1}, {}),
            (10, 1, {"a": 1}, {"a": float("nan")}),
            (10.0, 1, {"a": 1}, {"a": 10}),
            (10, 1, {"a": True}, {"a": 10}),
            (10, 1, {"": 1}, {"": 10}),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                allocate_receiving_yards(*case)

    def test_many_budgets_conserve_exact_integer_mass(self):
        counts = {"a": 3, "b": 2, None: 1}
        rates = {"a": 10.1, "b": 20.5, None: 15.75}
        for budget in range(-10, 301):
            result = allocate_receiving_yards(budget, 6, counts, rates)
            self.assertEqual(sum(result.values()), budget)
            self.assertTrue(all(isinstance(value, int) for value in result.values()))
