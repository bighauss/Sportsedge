"""Track record: a market family's grade must EARN its score from closing-line results.

PAPER / 0u / UNVALIDATED. This only rescales the EV of card lines from
research/leans/every_market.py; it never proves a market wins.

CLV per bet (documented, kept simple): clv = decimal(odds_placed) / decimal(odds_close) - 1,
same side, raw (with vig) prices. Positive = the bet beat DraftKings' close.
A bet with odds_close None is NO_CLOSE: it counts in n but not in the CLV mean.

n counts every bet in the history for a (sport, market_family), as the spec says.
Results W/L/P give units at 1u; result None is reported as pending.
"""
from datetime import datetime
import random

# --- Fixed constants. Set 2026-12-26 BEFORE any results were seen; do not tune on outcomes. ---
MIN_N = 50              # bets WITH a DK close; below this a family is "new" (PREREG_LEAN3: n >= 50 with closes)
FACTOR_PROVEN = 1.25    # CI lower bound of mean CLV > 0
FACTOR_RETIRED = 0.0    # CI upper bound of mean CLV < 0 -> no bet
FACTOR_NEUTRAL = 1.0    # "new" and "unproven"
BOOT_SEED = 20261226
BOOT_RESAMPLES = 2000
CI_LEVEL = 0.95
from every_market import EV_FLOOR  # BET only if EV >= 2%
RETIRED_CALL = "NO BET: market retired by track record"


def _dec(a):
    a = float(a)
    if -100 < a < 100:
        raise ValueError("BAD_AMERICAN_ODDS")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def _utc(t):
    if isinstance(t, str):
        t = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return t


def clv(odds_placed, odds_close):
    """decimal(placed)/decimal(close) - 1; None when NO_CLOSE."""
    if odds_close is None:
        return None
    return _dec(odds_placed) / _dec(odds_close) - 1


def bootstrap_ci(xs, seed=BOOT_SEED, b=BOOT_RESAMPLES, level=CI_LEVEL):
    """Percentile bootstrap CI of the mean. Deterministic for a fixed seed. None if < 2 values."""
    if len(xs) < 2:
        return None
    rng, n = random.Random(seed), len(xs)
    means = sorted(sum(xs[rng.randrange(n)] for _ in range(n)) / n for _ in range(b))
    a = (1 - level) / 2
    return means[int(a * b)], means[min(b - 1, int((1 - a) * b))]


def _tag(n, ci):
    if n < MIN_N:
        return FACTOR_NEUTRAL, "new"
    if ci is not None and ci[0] > 0:
        return FACTOR_PROVEN, "proven"
    if ci is not None and ci[1] < 0:
        return FACTOR_RETIRED, "retired"
    return FACTOR_NEUTRAL, "unproven"


def build_table(history):
    """Per (sport, market_family): n, n_with_close, no_close, mean_clv, ci, W/L/P, pending, units, factor, tag."""
    groups = {}
    for b in history:
        if b.get("result") not in ("W", "L", "P", None):
            raise ValueError("BAD_RESULT")
        groups.setdefault((b["sport"], b["market_family"]), []).append(b)
    table = {}
    for key, bets in groups.items():
        cl = [c for c in (clv(b["odds_placed"], b.get("odds_close")) for b in bets) if c is not None]
        res = [b.get("result") for b in bets]
        units = sum(_dec(b["odds_placed"]) - 1 if b["result"] == "W" else -1.0 if b["result"] == "L" else 0.0
                    for b in bets if b.get("result") is not None)
        ci = bootstrap_ci(cl)
        factor, tag = _tag(len(cl), ci)
        table[key] = dict(n=len(bets), n_with_close=len(cl), no_close=len(bets) - len(cl),
                          mean_clv=sum(cl) / len(cl) if cl else None, ci=ci,
                          W=res.count("W"), L=res.count("L"), P=res.count("P"), pending=res.count(None),
                          units=units, factor=factor, tag=tag)
    return table


def table_asof(history, asof_utc):
    """No look-ahead: only bets with placed_utc strictly before asof_utc."""
    asof = _utc(asof_utc)
    return build_table([b for b in history if _utc(b["placed_utc"]) < asof])


def grade(ev):
    """Same formula as every_market.grade."""
    g = min(99, round(50 + ev * 500))
    return g, ("🔥" if g >= 90 else "🟢" if g >= 70 else "🟡")


def adjust(card_line, table):
    """card_line needs sport, ev, and market_family (falls back to market). Returns a new dict.
    A family absent from the table is "new" (factor 1.0)."""
    fam = card_line.get("market_family") or card_line["market"]
    row = table.get((card_line["sport"], fam))
    factor, tag = (row["factor"], row["tag"]) if row else (FACTOR_NEUTRAL, "new")
    out = dict(card_line, track_tag=tag, track_factor=factor, ev_adj=card_line["ev"] * factor)
    call = card_line.get("call", "")
    if tag == "retired":
        out.update(call=RETIRED_CALL, grade=None, icon=None)
        return out
    out["grade"], out["icon"] = grade(out["ev_adj"])
    # Only EV-based calls are recomputed; guard / backtest / price-range NO BETs are kept as they were.
    if call.startswith("BET") or call == "NO BET: too close to DK":
        out["call"] = "BET (paper 0.25u)" if out["ev_adj"] >= EV_FLOOR else "NO BET: too close to DK"
    return out
