"""Read-only CBB/CFB joint score acceptance gate (research-only).

A variance identity is necessary, not sufficient. Demand one common array
of integer regulation half scores and completed-game scores, then independently
derive every supported market and compare claimed outputs. This gate is not
a fitted model, does not establish upstream PIT provenance or calibration,
and must not certify a production release. Modern no-tie completed games only.
"""
import math
from numbers import Real
import unittest

import numpy as np


class Withheld(ValueError):
    pass


SCORE_NAMES = ("h1_home", "h1_away", "h2_home", "h2_away", "final_home", "final_away")


def _outcomes(draws, min_draws):
    if type(min_draws) is not int or min_draws < 2 or set(draws) != set(SCORE_NAMES):
        raise Withheld("missing/unexpected score variables or invalid draw minimum")
    out = {}
    n = None
    for name in SCORE_NAMES:
        x = np.asarray(draws[name])
        if (x.ndim != 1 or x.dtype.kind not in "iu" or len(x) < min_draws
                or np.any(x < 0) or np.any(x > 10**6)):
            raise Withheld("invalid, noninteger, negative or insufficient score draws")
        if n is None:
            n = len(x)
        elif n != len(x):
            raise Withheld("draw count mismatch")
        out[name] = x.astype(np.int64)
    h = out["h1_home"] + out["h2_home"]
    a = out["h1_away"] + out["h2_away"]
    fh, fa = out["final_home"], out["final_away"]
    if np.any(fh == fa):
        raise Withheld("tied completed-game score")
    if np.any((fh < h) | (fa < a)):
        raise Withheld("final score below regulation")
    tied = h == a
    if np.any(~tied & ((fh != h) | (fa != a))):
        raise Withheld("overtime scoring on regulation non-tie")
    out["reg_home"], out["reg_away"] = h, a
    out["overtime"] = tied
    return out


def _moments(h, a):
    t, m = h+a, h-a
    v = {k: float(x.var()) for k, x in
         (("home",h),("away",a),("total",t),("margin",m))}
    mu = {k: float(x.mean()) for k, x in
          (("home",h),("away",a),("total",t),("margin",m))}
    cov = float(np.mean((h-h.mean())*(a-a.mean())))
    lhs, rhs = v["total"]+v["margin"], 2*(v["home"]+v["away"])
    implied_cov = (v["total"]-v["margin"])/4
    if not math.isclose(lhs,rhs,rel_tol=1e-10,abs_tol=1e-10):
        raise Withheld("variance identity fails")
    if not math.isclose(cov,implied_cov,rel_tol=1e-10,abs_tol=1e-10):
        raise Withheld("covariance identity fails")
    if abs(cov) > math.sqrt(v["home"]*v["away"])+1e-8:
        raise Withheld("covariance not PSD")
    return {"means":mu,"variance":v,"covariance":cov,
            "correlation": cov/math.sqrt(v["home"]*v["away"])
                if v["home"]*v["away"] else None}


def _market(out, period, market, side, line):
    if period not in ("H1","REG","FINAL"):
        raise Withheld("unknown settlement period")
    if isinstance(line,bool) or not isinstance(line,Real) or not math.isfinite(line):
        raise Withheld("invalid market line")
    prefix = {"H1":"h1","REG":"reg","FINAL":"final"}[period]
    h, a = out[prefix+"_home"], out[prefix+"_away"]
    if market == "ML" and side in ("HOME","AWAY") and line == 0:
        if period != "FINAL":
            # A regulation or half moneyline can be draw-no-bet or three-way.
            # Without a settlement contract, no probability is certified.
            raise Withheld("non-final ML settlement unspecified")
        d = h-a if side=="HOME" else a-h
    elif market == "SPREAD" and side in ("HOME","AWAY"):
        d = (h-a if side=="HOME" else a-h)+line
    elif market in ("TOTAL","HOME_TT","AWAY_TT") and side in ("OVER","UNDER"):
        x = {"TOTAL":h+a,"HOME_TT":h,"AWAY_TT":a}[market]
        d = x-line if side=="OVER" else line-x
    else:
        raise Withheld("unsupported market or selection")
    return tuple(float(np.mean(m)) for m in (d>0,d==0,d<0))


def audit(draws, claims, *, min_draws=50000, tolerance=1e-10):
    """Claims are mappings (period, market, side, line) -> (win,push,loss).

    All claims evaluated from the same draw rows; no separate market samples.
    Exact expected raw frequencies, not conditional no-push probabilities.
    No claims => no certification. Tolerance is for serialization rounding only.
    """
    if (not claims or isinstance(tolerance,bool) or not isinstance(tolerance,Real)
            or not math.isfinite(tolerance) or not 0 <= tolerance <= 1e-5):
        raise Withheld("missing claims or invalid tolerance")
    out = _outcomes(draws,min_draws)
    moments = {p: _moments(out[k+"_home"],out[k+"_away"])
               for p,k in (("H1","h1"),("REG","reg"),("FINAL","final"))}
    # ratio of aggregate points; not mean of per-game ratios
    reg_total = moments["REG"]["means"]["total"]
    if reg_total <= 0:
        raise Withheld("zero regulation scoring mean")
    diffs = {}
    for key, claim in claims.items():
        if not isinstance(key,tuple) or len(key)!=4:
            raise Withheld("invalid market key")
        try:
            c = np.asarray(claim,dtype=float)
        except (ValueError,TypeError):
            raise Withheld("invalid probability claim") from None
        if (c.shape!=(3,) or not np.isfinite(c).all() or np.any(c<0) or np.any(c>1)
                or abs(c.sum()-1)>tolerance):
            raise Withheld("invalid win/push/loss claim")
        expected = _market(out,*key)
        delta = float(np.max(np.abs(c-expected)))
        if delta>tolerance:
            diffs[str(key)] = {"claimed":c.tolist(),"derived":expected,"max_delta":delta}
    return {"pass":not diffs,"draw_count":len(out["final_home"]),
            "claims_checked":len(claims),"mismatches":diffs,"moments":moments,
            "regulation_h1_share":moments["H1"]["means"]["total"]/reg_total,
            "overtime_frequency":float(out["overtime"].mean())}


class Tests(unittest.TestCase):
    def setUp(self):
        # Five deliberately different games, replicated solely to test the gate.
        rows = np.array([[30,25,40,40,70,65],[32,35,36,33,70,68],
                         [25,32,35,40,60,72],[40,40,30,30,73,76],
                         [25,30,30,20,55,50]])
        self.d = dict(zip(SCORE_NAMES,np.tile(rows,(10000,1)).T))
        self.c = {("FINAL","ML","HOME",0):(.6,0,.4),
                  ("FINAL","SPREAD","HOME",-5): (0,.4,.6),
                  ("FINAL","TOTAL","OVER",138):(.2,.2,.6),
                  ("H1","TOTAL","OVER",55):(.6,.4,0)}
        # corrected hand-enumeration: final margins 5,2,-12,-3,5;
        # final totals 135,138,132,149,105; H1 totals 55,67,57,80,55.

    def check(self, d=None, c=None):
        return audit(self.d if d is None else d,self.c if c is None else c)

    def test_claims_match(self):
        self.assertTrue(self.check()["pass"])

    def test_wrong_market_probability(self):
        c = {**self.c,("FINAL","ML","HOME",0):(.8,0,.2)}
        self.assertFalse(self.check(c=c)["pass"])

    def test_push_not_conditioned_away(self):
        c = {**self.c,("FINAL","TOTAL","OVER",138):(.25,0,.75)}
        self.assertFalse(self.check(c=c)["pass"])

    def test_h1_share_regulation(self):
        self.assertAlmostEqual(self.check()["regulation_h1_share"],314/648)

    def test_ot(self):
        self.assertAlmostEqual(self.check()["overtime_frequency"],.4)

    def test_variance(self):
        v=self.check()["moments"]["FINAL"]
        self.assertAlmostEqual(v["variance"]["total"]+v["variance"]["margin"],
                               2*(v["variance"]["home"]+v["variance"]["away"]))

    def test_missing_draws(self):
        d={k:v for k,v in self.d.items() if k!="h1_away"}
        with self.assertRaises(Withheld): self.check(d=d)

    def test_negative(self):
        d={**self.d,"h1_home":-self.d["h1_home"]}
        with self.assertRaises(Withheld): self.check(d=d)

    def test_float_scores(self):
        d={**self.d,"h1_home":self.d["h1_home"].astype(float)}
        with self.assertRaises(Withheld): self.check(d=d)

    def test_short(self):
        d={k:v[:4000] for k,v in self.d.items()}
        with self.assertRaises(Withheld): self.check(d=d)

    def test_final_tie(self):
        d={**self.d,"final_home":self.d["final_away"]}
        with self.assertRaises(Withheld): self.check(d=d)

    def test_fake_ot(self):
        d={**self.d,"final_home":self.d["final_home"].copy()}
        d["final_home"][0]+=1
        with self.assertRaises(Withheld): self.check(d=d)

    def test_bad_claim(self):
        with self.assertRaises(Withheld):
            self.check(c={("FINAL","ML","HOME",0):(.5,0,.4)})

    def test_undefined_h1_ml(self):
        with self.assertRaises(Withheld):
            self.check(c={("H1","ML","HOME",0):(.5,0,.5)})

    def test_no_claims(self):
        with self.assertRaises(Withheld): self.check(c={})


if __name__ == "__main__":
    unittest.main()
