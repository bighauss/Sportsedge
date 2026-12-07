"""Research-only exact joint batter H/TB/HR distribution from supplied PA mix.

Conditional PA outcomes are iid categorical within this mathematical primitive.
A fitted matchup/usage layer must supply the PA PMF and category probabilities.
No market-based mean blending, no independent HR draw, no calibration claim.
"""
from collections import defaultdict
import math
from numbers import Integral,Real
import unittest


class Withheld(ValueError):
    pass


def _prob(v):
    return isinstance(v,Real) and not isinstance(v,bool) and math.isfinite(v) and 0<=v<=1


def joint_counts(pa_pmf,category_probabilities):
    """Category order: no hit, single, double, triple, home run.
    Returns PMF over (hits,total_bases,home_runs). PA PMF supports uncertainty.
    """
    p=tuple(category_probabilities)
    if len(p)!=5 or not all(_prob(v) for v in p) or not math.isclose(math.fsum(p),1,rel_tol=0,abs_tol=1e-10):
        raise Withheld("invalid categorical probabilities")
    if not pa_pmf or any(not isinstance(n,Integral) or isinstance(n,bool)
                         or not 0<=n<=25 or not _prob(v) for n,v in pa_pmf.items()):
        raise Withheld("invalid PA support (implementation supports 0..25)")
    if not math.isclose(math.fsum(pa_pmf.values()),1,rel_tol=0,abs_tol=1e-10):
        raise Withheld("PA mass must sum to one")
    dist={(0,0,0):1.0}
    result=defaultdict(float)
    for n in range(max(pa_pmf)+1):
        w=pa_pmf.get(n,0)
        if w:
            for k,v in dist.items():result[k]+=w*v
        if n==max(pa_pmf):break
        nxt=defaultdict(float)
        for (h,t,r),v in dist.items():
            for b,q in enumerate(p):
                if q:nxt[(h+(b>0),t+b,r+(b==4))]+=v*q
        dist=nxt
    if (not math.isclose(math.fsum(result.values()),1,rel_tol=0,abs_tol=1e-9)
            or any(not 0<=r<=h<=t<=4*h or t<4*r for h,t,r in result)):
        raise Withheld("incoherent joint output")
    return dict(result)


def over(pmf,market,line):
    if market not in ("HITS","TB","HR") or not isinstance(line,Real) or isinstance(line,bool) or not math.isfinite(line):
        raise Withheld("unsupported market or line")
    j=("HITS","TB","HR").index(market)
    return tuple(math.fsum(v for k,v in pmf.items() if cmp(k[j],line))
                 for cmp in (lambda a,b:a>b,lambda a,b:a==b,lambda a,b:a<b))


class Tests(unittest.TestCase):
    def setUp(self):
        self.p=(.765,.15,.05,.005,.03)
        self.d=joint_counts({4:.9,5:.1},self.p)
    def test_mass(self):self.assertAlmostEqual(sum(self.d.values()),1)
    def test_support(self):
        self.assertTrue(all(0<=r<=h<=t<=4*h and t>=4*r for h,t,r in self.d))
    def test_shared_no_hit_event(self):
        self.assertAlmostEqual(over(self.d,"HITS",.5)[0],over(self.d,"TB",.5)[0])
    def test_hr_implies_four_bases(self):
        self.assertGreaterEqual(over(self.d,"TB",3.5)[0],over(self.d,"HR",.5)[0])
    def test_integer_push(self):
        self.assertGreater(over(self.d,"TB",1)[1],0)
        self.assertAlmostEqual(sum(over(self.d,"TB",1)),1)
    def test_monotonic(self):
        p=[over(self.d,"TB",n+.5)[0] for n in range(21)]
        self.assertTrue(all(a>=b for a,b in zip(p,p[1:])))
    def test_negative_residual_rejected(self):
        with self.assertRaises(Withheld):joint_counts({4:1},(-.41,.9,.3,.03,.18))
    def test_bad_pa_mass(self):
        with self.assertRaises(Withheld):joint_counts({4:.5},self.p)
    def test_zero_pa(self):
        self.assertEqual(joint_counts({0:1},self.p),{(0,0,0):1})
    def test_expected_hits(self):
        self.assertAlmostEqual(sum(h*x for (h,t,r),x in self.d.items()),4.1*sum(self.p[1:]))


if __name__=="__main__":unittest.main()
