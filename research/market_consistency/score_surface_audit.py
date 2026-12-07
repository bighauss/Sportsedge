"""Read-only, research-only score-surface diagnostic; never a bet selector.

Input: one game's paired DK capture with market, team, line, over_price,
under_price, player, game, capture_time_ct. Full-game half-point markets only.
The user must affirm same settlement/timestamp window; this does not authenticate
the capture. No-vig methods are assumptions, not true probabilities.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unittest

import numpy as np
from scipy.optimize import brentq, linprog
from scipy.stats import norm

METHODS = ("proportional", "additive", "power")
MARKETS = {"Spread", "Alt Spread", "Total", "Alt Total", "Moneyline",
           "Team Total Points"}


def implied(value):
    s = str(value).strip()
    if not re.fullmatch(r"[+-]?[0-9]+", s):
        raise ValueError("invalid American odds")
    n = int(s)
    if abs(n) < 100:
        raise ValueError("invalid American odds magnitude")
    return abs(n) / (abs(n) + 100) if n < 0 else 100 / (n + 100)


def devig(a, b, method):
    if not (0 < a < 1 and 0 < b < 1):
        raise ValueError("invalid implied probabilities")
    if method == "proportional":
        return a / (a + b)
    if method == "additive":
        return (1 + a - b) / 2
    if method == "power":
        k = brentq(lambda k: a**k + b**k - 1, 0, 10000)
        return a**k
    raise ValueError("unsupported de-vig method")


def variance_check(total_sd, margin_sd, home_sd, away_sd):
    s = (total_sd, margin_sd, home_sd, away_sd)
    if any(not math.isfinite(v) or v < 0 for v in s):
        raise ValueError("SDs must be finite and nonnegative")
    lhs = total_sd**2 + margin_sd**2
    rhs = 2 * (home_sd**2 + away_sd**2)
    # Implied Cov(H,A) from Var(T)-Var(M); covariance must be PSD.
    cov = (total_sd**2 - margin_sd**2) / 4
    tol = 1e-9 * max(1, lhs, rhs)
    return {"variance_identity_pass": abs(lhs-rhs) <= tol,
            "covariance_psd_pass": abs(cov) <= home_sd*away_sd + tol,
            "lhs": lhs, "rhs": rhs, "implied_covariance": cov,
            "rhs_over_lhs": rhs/lhs if lhs else None}


def frozen_variance_audit(payload):
    p = payload["params"]
    return {
        "full_game": variance_check(p["sig_t"], p["sig_m"], p["sig_tt"], p["sig_tt"]),
        "first_half": variance_check(p["sig_1h_t"], p["sig_1h_m"], p["sig_1h_tt"], p["sig_1h_tt"]),
    }


def parse_capture(rows, home, away):
    if not home or not away or home == away:
        raise ValueError("distinct team names required")
    out, seen = [], set()
    games = {r["game"] for r in rows}
    if games != {f"{away} @ {home}"}:
        raise ValueError("expected exactly one identified game in away @ home format")
    for r in rows:
        mk = r["market"]
        if r["player"] or mk not in MARKETS:
            continue
        if not r["capture_time_ct"]:
            raise ValueError("missing capture timestamp")
        a, b = implied(r["over_price"]), implied(r["under_price"])
        if mk == "Moneyline":
            kind, line = "margin", 0
            if r["line"].strip():
                raise ValueError("moneyline cannot have a threshold")
        else:
            line = float(r["line"])
            if not math.isfinite(line) or abs(line) % 1 != .5:
                raise ValueError("only half-point markets supported; push terms not modeled")
            if mk in ("Spread", "Alt Spread"):
                kind, line = "margin", -line
            elif mk in ("Total", "Alt Total"):
                kind = "total"
            else:
                if r["team"] not in (home, away):
                    raise ValueError("unknown team total identity")
                kind = "home" if r["team"] == home else "away"
        key = (kind, line)
        if key in seen:
            raise ValueError("duplicate semantic event")
        seen.add(key)
        out.append((kind, line, a, b))
    if not out:
        raise ValueError("no supported rows")
    return out


def event_matrix(events, cap):
    if not isinstance(cap, int) or not 1 <= cap <= 300:
        raise ValueError("score cap must be an integer in 1..300")
    h, a = np.indices((cap+1, cap+1))
    mask = h != a  # full-game CBB includes overtime; no tied final score
    h, a = h[mask], a[mask]
    values = {"home": h, "away": a, "margin": h-a, "total": h+a}
    return np.array([values[k] > x for k, x, _, _ in events], dtype=float)


def min_slack(matrix, lower, upper):
    """Minimize uniform probability-point relaxation of all intervals."""
    lo, hi = np.asarray(lower), np.asarray(upper)
    n, m = matrix.shape
    if lo.shape != (n,) or hi.shape != (n,) or not np.isfinite(lo).all() or not np.isfinite(hi).all():
        raise ValueError("invalid constraint arrays")
    # Compress identical event signatures. Every retained column is a possible score.
    matrix = np.unique(matrix.T, axis=0).T
    m = matrix.shape[1]
    c = np.r_[np.zeros(m), 1.]
    ub = np.c_[np.r_[matrix, -matrix], -np.ones(2*n)]
    result = linprog(c, A_ub=ub, b_ub=np.r_[hi, -lo],
                     A_eq=np.array([np.r_[np.ones(m), 0.]]), b_eq=[1.],
                     bounds=(0, None), method="highs")
    if not result.success:
        raise RuntimeError(f"solver failed: {result.message}")
    return max(0., float(result.fun))


def audit(events, cap):
    matrix = event_matrix(events, cap)
    a = [r[2] for r in events]
    b = [r[3] for r in events]
    result = {"score_cap": cap, "events": len(events),
              "raw_price_interval_min_slack": min_slack(matrix, 1-np.array(b), a),
              "devig": {}}
    for method in METHODS:
        p = np.array([devig(x, y, method) for x, y in zip(a, b)])
        fits = {}
        for kind in ("margin", "total"):
            ix = [i for i,r in enumerate(events) if r[0] == kind and r[1] != 0]
            if len(ix) < 3:
                continue
            x = np.array([events[i][1] for i in ix])
            slope, intercept = np.polyfit(x, norm.ppf(p[ix]), 1)
            if slope < 0:
                sd = -1/slope
                fits[kind] = {"center": float(intercept*sd), "sd": float(sd),
                              "rmse_probability": float(np.sqrt(np.mean((p[ix]-norm.cdf(intercept+slope*x))**2)))}
        result["devig"][method] = {"min_slack": min_slack(matrix,p,p), "probit_fits": fits}
    return result


class Tests(unittest.TestCase):
    def test_variance(self):
        self.assertTrue(variance_check(10, 10, math.sqrt(50), math.sqrt(50))["variance_identity_pass"])
        self.assertFalse(variance_check(66.981, 21.741, 80, 80)["variance_identity_pass"])
        self.assertFalse(variance_check(10, 0, 1, 7)["covariance_psd_pass"])
        self.assertFalse(variance_check(60, 9.416, 60, 60)["variance_identity_pass"])
        with self.assertRaises(ValueError):
            variance_check(float("nan"), 0, 0, 0)

    def test_devig(self):
        for method in METHODS:
            self.assertAlmostEqual(devig(.55,.55,method), .5)
            self.assertAlmostEqual(devig(.63,.43,method)+devig(.43,.63,method),1)

    def test_feasible_and_conflicting(self):
        # H>4 and A>4 entail T>8. These two score events have nested support.
        ev = [("home",4.5,.5,.5),("away",4.5,.5,.5),("total",8.5,.5,.5)]
        mat = event_matrix(ev,12)
        self.assertAlmostEqual(min_slack(mat,[.8,.8,.6],[.8,.8,.6]),0)
        self.assertAlmostEqual(min_slack(mat,[.9,.9,.1],[.9,.9,.1]),.7/3)

    def test_capture_guard(self):
        r = {"game":"A @ H","player":"","market":"Spread","line":"-1.5",
             "team":"","over_price":"-110","under_price":"-110","capture_time_ct":"09:00"}
        self.assertEqual(parse_capture([r],"H","A")[0][:2],("margin",1.5))
        with self.assertRaises(ValueError):
            parse_capture([r,{**r,"market":"Alt Spread"}],"H","A")
        with self.assertRaises(ValueError):
            parse_capture([{**r,"line":"-1"}],"H","A")
        with self.assertRaises(ValueError):
            parse_capture([{**r,"over_price":"-99"}],"H","A")
        with self.assertRaises(ValueError):
            parse_capture([{**r,"game":"X @ H"}],"H","A")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("capture", type=Path)
    ap.add_argument("--home", required=True)
    ap.add_argument("--away", required=True)
    ap.add_argument("--same-settlement-window", action="store_true", required=True)
    ap.add_argument("--cap", type=int, default=160)
    ap.add_argument("--frozen-params", type=Path)
    args = ap.parse_args()
    raw = args.capture.read_bytes()
    events = parse_capture(list(csv.DictReader(raw.decode("utf-8-sig").splitlines())),args.home,args.away)
    report = {"capture_sha256": hashlib.sha256(raw).hexdigest(),
              "diagnostic": audit(events,args.cap),
              "scope":"full game, conditional on matching capture window and settlement; not authentication or predictive validation"}
    if args.frozen_params:
        params_raw = args.frozen_params.read_bytes()
        report["frozen_params_sha256"] = hashlib.sha256(params_raw).hexdigest()
        report["frozen_variance"] = frozen_variance_audit(json.loads(params_raw))
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        unittest.main(argv=[sys.argv[0]])
    else:
        main()
