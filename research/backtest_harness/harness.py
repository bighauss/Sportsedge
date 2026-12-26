#!/usr/bin/env python3
"""SportsEdge market-comparison + selection-bias backtest harness (PAPER research only).

Input CSV, one row per priced selection, all prices captured PREGAME:
  event_id, date, market, selection, line, model_p, push_p, price, opp_price, outcome[, close_price, close_opp_price]
  model_p  = model P(win) (unconditional), push_p = model P(push) (0 if half-point)
  price/opp_price = DraftKings American odds for this side and the opposite side
  outcome  = W / L / P (V = void, dropped and counted)

Outputs (JSON):
  * scoring on decided rows: Brier, log loss, ECE for model (conditional on no push) vs no-vig market
  * paired log-loss and Brier difference (model - market) with a BLOCK bootstrap CI;
    blocks = event_id by default (or date), so same-game selections are not independent
  * flat-stake ROI and max drawdown for selections with EV > threshold
  * CLV diagnostic when close prices are present (not proof of profit)
  * descriptive top-k EV and ROI; permutation inference withheld without verified exchangeability
  * minimum detectable ROI given n, effective n under clustering, alpha .05, power .80
"""
from __future__ import annotations
import argparse, csv, json, math, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared_bootstrap import mean_difference
from collections import defaultdict
from decimal import Decimal, InvalidOperation

EPS = 1e-6


def dec(a):
    a = float(a)
    if not math.isfinite(a) or abs(a) < 100 or not a.is_integer():
        raise ValueError("INVALID_AMERICAN_ODDS")
    return 1 + a / 100 if a > 0 else 1 + 100 / -a


def parse_odds(value):
    """Validate the original numeric odds before converting to int."""
    dec(value)
    return int(float(value))


def imp(a):
    return 1 / dec(a)


def novig(a, b):
    x, y = imp(a), imp(b)
    return x / (x + y)


class Row:
    __slots__ = ("event", "sport", "date", "market", "sel", "line", "p", "push", "price", "opp", "out",
                 "close", "close_opp", "close_invalid", "q")


def _selection_key(r):
    def norm(k):
        return str(r.get(k) or "").strip().casefold()
    event = str(r.get("event_id") or "").strip()
    market = norm("market").replace(" ","").replace("_","").replace("-","")
    market = {"spreads":"spread","totals":"total","moneyline":"ml"}.get(market,market)
    sel = norm("selection")
    if not all((event,market,sel)):
        raise ValueError("MISSING_SELECTION_IDENTITY")
    raw_line = str(r.get("line") or "").strip()
    try:
        value = Decimal(raw_line) if raw_line else None
        if value is not None and not value.is_finite():
            raise ValueError("INVALID_MARKET_LINE")
        line = ("0" if value == 0 else format(value.normalize(),"f")) if value is not None else ""
    except (InvalidOperation, OverflowError):
        raise ValueError("INVALID_MARKET_LINE") from None
    if market == "ml" and line in ("","0"):
        line = ""
    if (market in ("spread","total","teamtotal") or "prop" in market) and not line:
        raise ValueError("MISSING_MARKET_LINE")
    return (norm("sport"),event,norm("period"),market,sel,line,
            norm("player_id"),norm("team_id"),norm("stat"),norm("settlement"))


def load(path):
    rows, rejected = [], defaultdict(int)
    with open(path, newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("DUPLICATE_OR_MISSING_CSV_HEADER")
        source_rows = list(reader)
    # Check canonical decision identity before probability/return admission:
    # a bad first copy cannot disappear and leave the next copy to win.
    keys = set()
    for r in source_rows:
        try:
            key = _selection_key(r)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            continue
        if key in keys:
            raise ValueError("DUPLICATE_SELECTION_ROWS")
        keys.add(key)
    for r in source_rows:
        try:
            if None in r:
                raise ValueError("EXTRA_CSV_FIELDS")
            key = _selection_key(r)
            x = Row()
            x.sport, x.event, period, x.market, x.sel, x.line = key[:6]
            x.date = str(r.get("date") or "").strip()
            x.p = float(r["model_p"])
            raw_push = str(r.get("push_p") or "").strip()
            potential_push = ((x.market == "ml" and (x.sport == "nfl" or period not in ("fg","fullgame","full game")))
                              or (x.market != "ml" and x.line and Decimal(x.line)==Decimal(x.line).to_integral_value()))
            if not raw_push and potential_push:
                raise ValueError("MISSING_PUSH_PROBABILITY")
            x.push = float(raw_push or 0)
            if not (0 <= x.p <= 1 and 0 <= x.push < 1 and x.p + x.push <= 1):
                raise ValueError("INVALID_PROBABILITY")
            x.price, x.opp = parse_odds(r["price"]), parse_odds(r["opp_price"])
            x.q = novig(x.price, x.opp)
            x.out = r["outcome"].strip().upper()
            if x.out not in ("W", "L", "P", "V"):
                raise ValueError("INVALID_OUTCOME")
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError) as e:
            rejected[str(e).split(":")[0][:40] or "INVALID_ROW"] += 1
            continue
        # Optional close fields must not select the entry-time sample.
        c, co = r.get("close_price"), r.get("close_opp_price")
        x.close_invalid = False
        try:
            x.close = parse_odds(c) if c not in (None, "") else None
            x.close_opp = parse_odds(co) if co not in (None, "") else None
        except (ValueError, TypeError, OverflowError):
            x.close = x.close_opp = None
            x.close_invalid = True
        rows.append(x)
    return rows, dict(rejected)


def ev(x):
    return x.p * (dec(x.price) - 1) - (1 - x.p - x.push)


def cond_p(x):
    d = 1 - x.push
    return min(max(x.p / d, 0.0), 1.0) if d > 0 else 0.5


def score(pairs):
    n = len(pairs)
    if not n:
        return None
    br = sum((p - o) ** 2 for p, o in pairs) / n
    ll = -sum(o * math.log(max(p, EPS)) + (1 - o) * math.log(max(1 - p, EPS)) for p, o in pairs) / n
    bins = defaultdict(lambda: [0, 0.0, 0])
    for p, o in pairs:
        b = bins[min(int(p * 10), 9)]; b[0] += 1; b[1] += p; b[2] += o
    ece = sum(abs(s - h) for c, s, h in bins.values()) / n
    return {"n": n, "brier": br, "logloss": ll, "ece": ece}


def _ll(p, o):
    return -(o * math.log(max(p, EPS)) + (1 - o) * math.log(max(1 - p, EPS)))


def block_bootstrap(diffs_by_block, reps=2000, seed=7, block_unit="event"):
    return mean_difference(diffs_by_block, reps=reps, seed=seed, block_unit=block_unit)


def returns(rows):
    r = []
    for x in rows:
        if x.out == "W":
            r.append(dec(x.price) - 1)
        elif x.out == "L":
            r.append(-1.0)
        elif x.out == "P":
            r.append(0.0)
    return r


def roi_dd(rows):
    r = returns(rows)
    if not r:
        return {"n": 0}
    eq = peak = dd = 0.0
    for v in r:
        eq += v; peak = max(peak, eq); dd = max(dd, peak - eq)
    return {"n": len(r), "units": eq, "roi": eq / len(r), "max_drawdown_u": dd}


def clv(rows):
    # Closing two-way odds identify conditional-on-decision probabilities only.
    # Model push mass is a proxy, not an independently observed closing push rate.
    eligible = [x for x in rows if x.out != "V" and x.close is not None and x.close_opp is not None]
    conditional = [novig(x.close, x.close_opp) * dec(x.price) - 1 for x in eligible]
    adjusted = [v * (1 - x.push) for x, v in zip(eligible, conditional)]
    return {"n": len(eligible),
            "invalid_closing_odds_rows": sum(x.close_invalid for x in rows if x.out != "V"),
            "mean_clv_ev": sum(adjusted) / len(adjusted) if adjusted else None,
            "mean_conditional_clv_ev": sum(conditional) / len(conditional) if conditional else None,
            "push_source": "MODEL_PROXY_NOT_CLOSING_PUSH_RATE",
            "quote_identity": "ASSUMED_SAME_LINE_NOT_AUTHENTICATED"}


def selection_null(rows, k, reps=500, seed=11):
    """Descriptive top-k only; withhold invalid permutation inference."""
    if not isinstance(k, int) or not 1 <= k <= len(rows) or not isinstance(reps, int) or reps < 2:
        raise ValueError("INVALID_SELECTION_NULL_PARAMETERS")
    # Legacy CSV has no authenticated exchangeability strata or joint outcome
    # structure. Shuffling raw probabilities across unequal market prices
    # manufactures apparent edge even when the model equals the market.
    obs = sorted(rows, key=ev, reverse=True)[:k]
    return {"k": k, "M": len(rows),
            "observed_topk_mean_ev": sum(ev(x) for x in obs) / k,
            "observed_topk_roi": roi_dd(obs).get("roi"),
            "null_expected_topk_ev": None,
            "ev_net_of_selection_bias": None,
            "null_topk_roi_mean": None,
            "p_value_roi_vs_null": None,
            "state": "WITHHELD_UNVERIFIED_EXCHANGEABILITY"}


def mde(rows, block_key):
    """Minimum detectable ROI (alpha .05 two-sided, power .80) with clustering design effect."""
    r = returns(rows)
    n = len(r)
    if n < 2:
        return {"n": n, "mde_roi": None, "state": "INSUFFICIENT_ROWS"}
    m = sum(r) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in r) / (n - 1))
    groups = defaultdict(list)
    for x, v in zip([x for x in rows if x.out in ("W", "L", "P")], r):
        groups[block_key(x)].append(v)
    # one-way ANOVA estimate of intra-block correlation
    g = len(groups); mbar = n / g
    if g < 2:
        return {"n": n, "blocks": g, "mde_roi": None, "state": "INSUFFICIENT_BLOCKS"}
    if sd == 0:
        return {"n": n, "blocks": g, "mde_roi": None,
                "state": "INSUFFICIENT_RETURN_VARIATION"}
    sum_size_sq = sum(len(v)**2 for v in groups.values())
    # Unequal-size random-effects ANOVA effective group size, and
    # size-weighted design effect for the row-weighted return mean.
    m0 = (n - sum_size_sq/n)/(g-1)
    size_weighted = sum_size_sq/n
    if g > 1 and mbar > 1:
        msb = sum(len(v) * (sum(v) / len(v) - m) ** 2 for v in groups.values()) / (g - 1)
        msw = sum(sum((u - sum(v) / len(v)) ** 2 for u in v) for v in groups.values()) / max(n - g, 1)
        icc = max(0.0, (msb - msw) / (msb + (m0 - 1) * msw)) if (msb + (m0 - 1) * msw) > 0 else 0.0
    else:
        icc = 0.0
    deff = 1 + (size_weighted - 1) * icc
    neff = n / deff
    return {"n": n, "blocks": g, "icc": icc, "design_effect": deff, "n_effective": neff,
            "size_weighted_cluster_size": size_weighted, "icc_anova_effective_cluster_size": m0,
            "state": "EXPLORATORY_FEW_BLOCKS" if g < 30 else "RESEARCH_ONLY",
            "sd_per_bet_u": sd, "mde_roi": (1.96 + 0.8416) * sd / math.sqrt(neff)}


def run(rows, k=20, ev_threshold=0.0, block="event", reps=2000):
    if not isinstance(k, int) or k < 1 or not isinstance(reps, int) or reps < 2:
        raise ValueError("INVALID_BACKTEST_PARAMETERS")
    if not math.isfinite(ev_threshold) or block not in ("event", "date"):
        raise ValueError("INVALID_BACKTEST_PARAMETERS")
    if block == "date" and any(not x.date.strip() for x in rows):
        raise ValueError("MISSING_BLOCK_DATE")
    key = (lambda x: (getattr(x,"sport",""),x.event)) if block == "event" else (lambda x: x.date)
    dec_rows = [x for x in rows if x.out in ("W", "L")]
    mp = [(cond_p(x), 1 if x.out == "W" else 0) for x in dec_rows]
    qp = [(x.q, 1 if x.out == "W" else 0) for x in dec_rows]
    dll, dbr = defaultdict(list), defaultdict(list)
    for x, (p, o), (q, _) in zip(dec_rows, mp, qp):
        dll[key(x)].append(_ll(p, o) - _ll(q, o)); dbr[key(x)].append((p - o) ** 2 - (q - o) ** 2)
    picked = [x for x in rows if ev(x) > ev_threshold]
    # Input order is not a settlement-time series. Preserve legacy drawdown as
    # descriptive only; consumers must not interpret it as chronological risk.
    return {
        "schema": "sportsedge-backtest-harness-v1", "status": "PAPER_RESEARCH_ONLY",
        "rows": len(rows), "voids": sum(x.out == "V" for x in rows), "block": block,
        "model": score(mp), "market_novig": score(qp),
        "paired_logloss_model_minus_market": block_bootstrap(dll, reps, block_unit=block),
        "paired_brier_model_minus_market": block_bootstrap(dbr, reps, block_unit=block),
        "flat_stake_ev_gt_threshold": {"threshold": ev_threshold, **roi_dd(picked),
                                        "drawdown_order": "INPUT_ORDER_NOT_VERIFIED_CHRONOLOGICAL"},
        "clv_diagnostic": clv(picked),
        "selection_bias": selection_null(rows, min(k, len(rows))) if rows else None,
        "selection_bias_limit": "WITHHELD_UNVERIFIED_EXCHANGEABILITY",
        "power": mde(picked,key) if picked else {"n":0,"mde_roi":None,"state":"NO_QUALIFYING_ROWS"},
        "power_all_rows_descriptive": mde(rows,key),
        "interpretation": "Negative paired difference = model scores better than no-vig market. "
                          "CLV is a diagnostic, not proof. PAPER / 0u.",
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("csv"); ap.add_argument("--k", type=int, default=20)
    ap.add_argument("--ev-threshold", type=float, default=0.0)
    ap.add_argument("--block", choices=("event", "date"), default="event")
    ap.add_argument("--reps", type=int, default=2000)
    a = ap.parse_args(argv)
    rows, rejected = load(a.csv)
    out = run(rows, a.k, a.ev_threshold, a.block, a.reps)
    out["rejected_rows"] = rejected
    print(json.dumps(out, indent=1, default=lambda v: round(v, 6) if isinstance(v, float) else v))


if __name__ == "__main__":
    sys.exit(main())
