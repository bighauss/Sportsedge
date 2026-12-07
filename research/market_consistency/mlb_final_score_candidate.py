"""Research-only MLB score coherence candidate; no production imports.

Convert a regulation joint score PMF into one completed-game score PMF.
The caller must supply point-in-time calibrated conditional extra-inning
increment probabilities for every tied regulation score with positive mass.
No automatic extra-inning assumptions, independent market fits, or live pricing.
"""
import math
from numbers import Integral, Real
import unittest


def _score(s):
    return (isinstance(s, tuple) and len(s) == 2
            and all(isinstance(x, Integral) and not isinstance(x, bool) and x >= 0 for x in s))


def _validate(pmf):
    if not pmf or any(not _score(s) or not isinstance(p, Real)
                      or isinstance(p, bool) or not math.isfinite(p) or p < 0
                      for s, p in pmf.items()):
        raise ValueError("invalid score PMF")
    if not math.isclose(math.fsum(pmf.values()), 1, rel_tol=0, abs_tol=1e-10):
        raise ValueError("probability mass must sum to one")


def completed_game_pmf(regulation, extra_by_tie):
    """Scores are (away, home). Extra PMFs are keyed by tied regulation score."""
    _validate(regulation)
    out = {}
    add = lambda s, p: out.__setitem__(s, out.get(s, 0.0) + p)
    for (a, h), mass in regulation.items():
        if not mass:
            continue
        if a != h:
            add((a, h), mass)
            continue
        if a not in extra_by_tie:
            raise ValueError("missing conditional extra-inning distribution")
        extra = extra_by_tie[a]
        _validate(extra)
        for (da, dh), p in extra.items():
            if da == dh and p:
                raise ValueError("completed game cannot finish tied")
            if p:
                add((a + da, h + dh), mass * p)
    _validate(out)
    return out


def market_probability(final, market, line=0):
    """Win/push/loss on an explicitly completed (not first-five) game.

    ML uses a selected home or away side; spreads use the selected side's line;
    all totals represent Over. Under swaps wins and losses.
    """
    _validate(final)
    if any(a == h and p for (a, h), p in final.items()):
        raise ValueError("not a completed-game distribution")
    if market not in ("HOME_ML","AWAY_ML","HOME_RL","AWAY_RL",
                      "TOTAL","HOME_TT","AWAY_TT"):
        raise ValueError("unsupported market")
    if not isinstance(line, Real) or isinstance(line, bool) or not math.isfinite(line):
        raise ValueError("invalid line")
    if market.endswith("_ML") and line != 0:
        raise ValueError("moneyline must have zero line")
    wins, pushes, losses = [], [], []
    for (a, h), p in final.items():
        d = (h-a if market.startswith("HOME") else a-h) if market.endswith("_ML") else (
            h-a+line if market == "HOME_RL" else a-h+line if market == "AWAY_RL" else
            h+a-line if market == "TOTAL" else h-line if market == "HOME_TT" else a-line)
        (wins if d > 0 else pushes if d == 0 else losses).append(p)
    return tuple(map(math.fsum, (wins, pushes, losses)))


class TestCoherence(unittest.TestCase):
    def setUp(self):
        # Synthetic fixture ONLY; these are not estimated MLB probabilities.
        self.reg = {(0,0): .1, (2,2): .2, (1,3): .3, (5,1): .4}
        self.extra = {0: {(1,0): .5, (0,1): .5},
                      2: {(2,0): .4, (1,2): .6}}
        self.final = completed_game_pmf(self.reg, self.extra)

    def test_mass(self):
        self.assertAlmostEqual(sum(self.final.values()), 1)

    def test_no_ties_or_zero_zero(self):
        self.assertTrue(all(a != h for a,h in self.final))

    def test_unchanged_nontie(self):
        self.assertEqual(self.final[(5,1)], .4)

    def test_ml_and_minus_half(self):
        for side in ("HOME","AWAY"):
            self.assertEqual(market_probability(self.final, side+"_ML"),
                             market_probability(self.final, side+"_RL", -.5))

    def test_complement(self):
        self.assertAlmostEqual(market_probability(self.final,"HOME_ML")[0] +
                               market_probability(self.final,"AWAY_ML")[0], 1)

    def test_total_and_team_total_expectations(self):
        tot = sum((a+h)*p for (a,h),p in self.final.items())
        sides = sum(a*p for (a,h),p in self.final.items()) + sum(h*p for (a,h),p in self.final.items())
        self.assertAlmostEqual(tot,sides)

    def test_total_monotonic_and_mass(self):
        probs = [market_probability(self.final, "TOTAL", k) for k in range(10)]
        self.assertTrue(all(a[0] >= b[0] for a,b in zip(probs,probs[1:])))
        for p in probs:
            self.assertAlmostEqual(sum(p),1)

    def test_missing_model(self):
        with self.assertRaises(ValueError):
            completed_game_pmf(self.reg, {})

    def test_tied_extra(self):
        with self.assertRaises(ValueError):
            completed_game_pmf(self.reg, {**self.extra, 0: {(1,1):1}})

    def test_invalid_mass(self):
        with self.assertRaises(ValueError):
            completed_game_pmf({(0,0):.9}, self.extra)

    def test_negative_probability(self):
        with self.assertRaises(ValueError):
            completed_game_pmf({(0,0):-1,(1,0):2}, self.extra)

    def test_no_f5(self):
        with self.assertRaises(ValueError):
            market_probability(self.final, "F5_ML")

    def test_reg_is_not_final(self):
        with self.assertRaises(ValueError):
            market_probability(self.reg, "HOME_ML")

    def test_push(self):
        w,p,l=market_probability(self.final,"TOTAL",4)
        self.assertAlmostEqual(p,.3)
        self.assertAlmostEqual(w+p+l,1)


if __name__ == "__main__":
    unittest.main()
