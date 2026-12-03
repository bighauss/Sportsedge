"""CBB card guard (PAPER / 0u / NON_COUNTED). Stdlib only; does not touch any frozen model.

Post-processes already-priced rows so a card can't headline raw, unvalidated model EV:
  1. Rank by BLENDED EV at the configured experimental weight (default 0.25 model / 0.75 no-vig
     market), never by raw model EV.
  2. Model-vs-market disagreement guard (owner-approved 2026-11-15, every sport): HOLD a play when
     model_p > 1.5x or < 0.67x the no-vig market probability, or the gap exceeds 12 points.
  3. Blowout guard: full-game spreads with |line| > 15 are HELD (matches cbb_pricing).
  4. Same-game, same-direction plays are one exposure: only the best-EV row per group is PRIMARY,
     the rest are CORRELATED and never count as separate plays.
Held and correlated rows are kept and shown with reasons; nothing is deleted or invented.

Row keys: game_id, market, side, line, price (American), model_p, market_p (no-vig, same
conditional non-push basis as model_p), push_p (optional, default 0).
"""
from __future__ import annotations
import math

DEFAULTS = dict(blend_weight_model=0.25, ratio_hi=1.5, ratio_lo=0.67, gap_pts=12.0, blowout_spread_abs=15.0)
TOTALISH = ("total", "team_total", "h1_total", "alt_total", "team_total_home", "team_total_away")


def dec(american):
    a = float(american)
    if not math.isfinite(a) or abs(a) < 100:
        raise ValueError("INVALID_AMERICAN_PRICE")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def blended_ev(row, w):
    """Unconditional EV of the blended probability (model/market blended on the non-push basis)."""
    push = float(row.get("push_p") or 0.0)
    pb = w * row["model_p"] + (1 - w) * row["market_p"]
    return (1 - push) * (pb * dec(row["price"]) - 1)


def raw_ev(row):
    push = float(row.get("push_p") or 0.0)
    return (1 - push) * (row["model_p"] * dec(row["price"]) - 1)


def hold_reasons(row, cfg):
    out = []
    m, k = row["model_p"], row["market_p"]
    if k > 0 and (m / k > cfg["ratio_hi"] or m / k < cfg["ratio_lo"]):
        out.append("DISAGREE_RATIO")
    if abs(m - k) * 100 > cfg["gap_pts"]:
        out.append("DISAGREE_GAP")
    if row.get("market") in ("spread", "alt_spread") and row.get("line") is not None \
            and abs(float(row["line"])) > cfg["blowout_spread_abs"]:
        out.append("BLOWOUT_SPREAD")
    return out


def exposure_key(row):
    side = str(row.get("side", "")).lower()
    if row.get("market") in TOTALISH and side in ("over", "under"):
        return (row["game_id"], side)
    return (row["game_id"], "side:" + side + ":" + str(row.get("market")))


def apply_guard(rows, **over):
    cfg = {**DEFAULTS, **over}
    w = cfg["blend_weight_model"]
    if not 0 <= w <= 1:
        raise ValueError("BLEND_WEIGHT_OUT_OF_RANGE")
    out = []
    for r in rows:
        x = dict(r)
        x["raw_ev"] = raw_ev(r)
        x["blend_ev"] = blended_ev(r, w)
        x["hold"] = hold_reasons(r, cfg)
        x["status"] = "HELD" if x["hold"] else "RANKED"
        out.append(x)
    best = {}
    for x in out:
        if x["status"] == "RANKED" and x["blend_ev"] > 0:
            k = exposure_key(x)
            if k not in best or x["blend_ev"] > best[k]["blend_ev"]:
                best[k] = x
    for x in out:
        if x["status"] == "RANKED":
            if x["blend_ev"] <= 0:
                x["status"] = "NO_POSITIVE_BLEND_EV"
            elif best.get(exposure_key(x)) is not x:
                x["status"] = "CORRELATED"
    ranked = sorted((x for x in out if x["status"] == "RANKED"), key=lambda x: -x["blend_ev"])
    for i, x in enumerate(ranked, 1):
        x["rank"] = i
    return dict(config=cfg, ranked=ranked,
                correlated=sorted((x for x in out if x["status"] == "CORRELATED"), key=lambda x: -x["blend_ev"]),
                held=sorted((x for x in out if x["status"] == "HELD"), key=lambda x: -x["raw_ev"]),
                no_edge=[x for x in out if x["status"] == "NO_POSITIVE_BLEND_EV"])
