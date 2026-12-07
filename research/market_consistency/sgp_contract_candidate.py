"""Isolated SGP integrity candidate. Not imported by any live or frozen model.

This is a structural gate, not a calibrated player or TD model. The caller must
supply aligned draws from a single event and a complete requested leg manifest.
Push/void/dead-heat settlement, first TD and live pricing are deliberately
unsupported; no quote is safer than inventing their payout rules.
"""
from dataclasses import dataclass
import math
from numbers import Real
import unittest

import numpy as np


class Withheld(ValueError):
    """Cannot establish a complete, valid joint probability."""


@dataclass(frozen=True)
class Leg:
    leg_id: str
    event_id: str
    # Canonical ID: one underlying random variable, e.g. player-id:REC_YDS.
    variable: str
    side: str
    line: float


def joint_probability(requested_ids, legs, event_id, draws, *, min_draws=50000):
    """Exact manifest match; all thresholds of a variable read the same draws.

    Draw alignment is a caller contract; this helper does not prove upstream
    draw provenance. Returns raw joint hit frequency, never a bet or fair odds.
    """
    ids = tuple(requested_ids)
    legs = tuple(legs)
    if (not event_id or len(ids) < 2 or any(not x for x in ids)
            or len(set(ids)) != len(ids) or len(legs) != len(ids)
            or {leg.leg_id for leg in legs} != set(ids)):
        raise Withheld("missing, duplicate or unexpected legs")
    if type(min_draws) is not int or min_draws < 1:
        raise Withheld("invalid minimum draw count")
    predicates = set()
    masks = []
    n = None
    for leg in legs:
        if (leg.event_id != event_id or leg.side not in ("OVER", "UNDER")
                or not leg.variable or isinstance(leg.line, bool)
                or not isinstance(leg.line, Real) or not math.isfinite(leg.line)):
            raise Withheld("invalid leg identity, side or threshold")
        predicate = (leg.variable, leg.side, leg.line)
        if predicate in predicates:
            raise Withheld("duplicate economic leg")
        predicates.add(predicate)
        key = (event_id, leg.variable)
        if key not in draws:
            raise Withheld("missing canonical outcome draws")
        x = np.asarray(draws[key])
        if (x.ndim != 1 or x.dtype.kind not in "iuf"
                or len(x) < min_draws or not np.isfinite(x).all()):
            raise Withheld("invalid or insufficient outcome draws")
        if n is None:
            n = len(x)
        elif len(x) != n:
            raise Withheld("draw length mismatch")
        if np.any(x == leg.line):
            raise Withheld("push settlement not defined")
        masks.append(x > leg.line if leg.side == "OVER" else x < leg.line)
    return float(np.logical_and.reduce(masks).mean())


def allocate_regulation_td_counts(team_tds, shares, rng):
    """One exclusive allocation of each team TD; residual is unlisted scorers.

    Only use for an explicitly regulation-only TD sample. Full-game overtime
    scorer allocation and first-TD ordering require additional modeling.
    """
    t = np.asarray(team_tds)
    if (t.ndim != 1 or t.dtype.kind not in "iu" or np.any(t < 0)
            or not shares or any(not p for p in shares)):
        raise Withheld("invalid TD count or player identity")
    probs = list(shares.values())
    if any(isinstance(p, bool) or not isinstance(p, Real)
           or not math.isfinite(p) or not 0 <= p <= 1 for p in probs):
        raise Withheld("invalid TD share")
    mass = math.fsum(probs)
    if mass > 1:
        raise Withheld("player TD shares exceed team scoring budget")
    p = np.asarray(probs + [1 - mass])
    # Vectorize by team TD count, then assign back to original draw order.
    out = np.empty((len(t), len(p)), dtype=np.int64)
    for k in np.unique(t):
        ix = np.flatnonzero(t == k)
        out[ix] = rng.multinomial(int(k), p, size=len(ix))
    return {name: out[:, i] for i, name in enumerate(shares)}, out[:, -1]


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.x = np.tile(np.arange(5), 10000)
        self.d = {("G", "P:TD"): self.x,
                  ("G", "P:REC_YDS"): 20 * self.x}
        self.a = Leg("a", "G", "P:TD", "UNDER", .5)
        self.b = Leg("b", "G", "P:TD", "OVER", 1.5)

    def price(self, legs, ids=("a", "b"), draws=None):
        return joint_probability(ids, legs, "G", self.d if draws is None else draws)

    def test_impossible_no_td_and_two_td(self):
        self.assertEqual(self.price([self.a, self.b]), 0)

    def test_nested_milestones(self):
        a = Leg("a", "G", "P:TD", "OVER", .5)
        self.assertEqual(self.price([a, self.b]), .6)

    def test_opposite_yards(self):
        a = Leg("a", "G", "P:REC_YDS", "OVER", 49.5)
        b = Leg("b", "G", "P:REC_YDS", "UNDER", 49.5)
        self.assertEqual(self.price([a, b]), 0)

    def test_missing_third_leg(self):
        with self.assertRaises(Withheld):
            self.price([self.a, self.b], ("a", "b", "c"))

    def test_wrong_event(self):
        with self.assertRaises(Withheld):
            self.price([self.a, Leg("b", "G2", "P:TD", "OVER", 1.5)])

    def test_missing_draws(self):
        with self.assertRaises(Withheld):
            self.price([self.a, self.b], draws={})

    def test_duplicate_leg(self):
        with self.assertRaises(Withheld):
            self.price([self.a, Leg("b", "G", "P:TD", "UNDER", .5)])

    def test_malformed_side(self):
        with self.assertRaises(Withheld):
            self.price([self.a, Leg("b", "G", "P:TD", "TYPO", 1.5)])

    def test_push(self):
        with self.assertRaises(Withheld):
            self.price([self.a, Leg("b", "G", "P:TD", "OVER", 2)])

    def test_nonfinite_draws(self):
        with self.assertRaises(Withheld):
            self.price([self.a, self.b], draws={("G", "P:TD"): self.x * np.nan})

    def test_draw_length_mismatch(self):
        b = Leg("b", "G", "P:REC_YDS", "OVER", 49.5)
        with self.assertRaises(Withheld):
            self.price([self.a, b], draws={**self.d, ("G", "P:REC_YDS"): np.tile(self.x, 2)})

    def test_insufficient_draws(self):
        with self.assertRaises(Withheld):
            self.price([self.a, self.b], draws={("G", "P:TD"): self.x[:4000]})

    def test_td_budget(self):
        counts, residual = allocate_regulation_td_counts(self.x, {"P": .4, "Q": .5}, np.random.default_rng(7))
        np.testing.assert_array_equal(counts["P"] + counts["Q"] + residual, self.x)

    def test_oversubscribed_team(self):
        with self.assertRaises(Withheld):
            allocate_regulation_td_counts(self.x, {"P": .8, "Q": .8}, np.random.default_rng(7))

    def test_zero_td(self):
        counts, residual = allocate_regulation_td_counts(np.zeros(50000, dtype=int), {"P": .4}, np.random.default_rng(7))
        self.assertFalse(counts["P"].any() or residual.any())


if __name__ == "__main__":
    unittest.main()
