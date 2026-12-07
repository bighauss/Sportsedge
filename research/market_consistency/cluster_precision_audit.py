"""Research-only precision diagnostic for unequal event clusters.

For an equally weighted row mean with equal marginal variance and common
within-event correlation rho, cross-event independence implies
Var(mean)/Var(iid mean) = 1 + rho*(sum(n_i^2)/sum(n_i)-1).
This is a sensitivity calculation, not an estimated correlation or a
replacement for the existing event block bootstrap. Report the effective
number of equally weighted blocks at rho=1 and the largest exposure.
"""
import math
import unittest
from numbers import Real


def precision(block_sizes, *, rhos=(0,.25,.5,.75,1), min_effective_blocks=None):
    sizes=list(block_sizes)
    if not sizes or any(type(n) is not int or n<1 for n in sizes):
        raise ValueError("positive integer block sizes required")
    rhos=tuple(rhos)
    if (not rhos or any(isinstance(r,bool) or not isinstance(r,Real)
                        or not math.isfinite(r) or not 0<=r<=1 for r in rhos)):
        raise ValueError("rho sensitivity must be in [0,1]")
    if min_effective_blocks is not None and (isinstance(min_effective_blocks,bool)
            or not isinstance(min_effective_blocks,Real)
            or not math.isfinite(min_effective_blocks) or min_effective_blocks<1):
        raise ValueError("invalid preregistered floor")
    n=sum(sizes); sq=sum(k*k for k in sizes)
    effective_blocks=n*n/sq
    result={"rows":n,"nominal_blocks":len(sizes),"largest_block_share":max(sizes)/n,
            "effective_blocks_at_perfect_correlation":effective_blocks,
            "sensitivity":{},"floor":min_effective_blocks,
            "state":"DESCRIPTIVE_ONLY" if min_effective_blocks is None else
                ("BELOW_REGISTERED_EFFECTIVE_BLOCK_FLOOR" if effective_blocks<min_effective_blocks else
                 "MEETS_REGISTERED_FLOOR_NOT_VALIDATION")}
    for rho in rhos:
        deff=1+rho*(sq/n-1)
        result["sensitivity"][rho]={"design_effect":deff,"effective_rows":n/deff,
                                     "standard_error_multiplier":math.sqrt(deff)}
    return result


class Tests(unittest.TestCase):
    def test_equal_sizes(self):
        r=precision([10]*20)
        self.assertAlmostEqual(r["effective_blocks_at_perfect_correlation"],20)
        self.assertAlmostEqual(r["sensitivity"][1]["effective_rows"],20)
    def test_unequal_sizes(self):
        r=precision([100,1,1,1,1,1])
        self.assertAlmostEqual(r["effective_blocks_at_perfect_correlation"],105**2/10005)
        self.assertLess(r["sensitivity"][1]["effective_rows"],2)
    def test_singletons(self):
        r=precision([1]*20)
        self.assertTrue(all(x["effective_rows"]==20 for x in r["sensitivity"].values()))
    def test_one_game(self):
        r=precision([353])
        self.assertEqual(r["effective_blocks_at_perfect_correlation"],1)
    def test_monotone(self):
        r=precision([20,10,5])
        x=[v["effective_rows"] for v in r["sensitivity"].values()]
        self.assertTrue(all(a>=b for a,b in zip(x,x[1:])))
    def test_floor_is_explicit(self):
        self.assertEqual(precision([100,1,1,1,1,1])["state"],"DESCRIPTIVE_ONLY")
        self.assertEqual(precision([100,1,1,1,1,1],min_effective_blocks=5)["state"],
                         "BELOW_REGISTERED_EFFECTIVE_BLOCK_FLOOR")
    def test_invalid_size(self):
        for sizes in ([],[0,1],[1.5,1],[True]):
            with self.assertRaises(ValueError): precision(sizes)
    def test_invalid_rho(self):
        with self.assertRaises(ValueError): precision([1],rhos=[1.1])


if __name__=="__main__": unittest.main()
