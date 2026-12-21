"""CFB alternate spreads and totals: DK ladder rungs -> card rows. PAPER / 0u.

Owner approval (Dec 17 2026, #687): price CFB alternate spreads and totals in a draft PR, reusing
the existing scoring distributions. This module adds no model: each rung is priced from the frozen
model's own projection (proj["margin"], proj["total"]) and its own SDs (M.SD_MARGIN, M.SD_TOTAL),
through the shared ladder math in models/common/alt_line_pricing.py.

Intake (cfb_dk_csv_intake.py) puts the rungs on the game's line record, already oriented to CFBD:
  altSpreads: [[home line, home price, away price], ...]
  altTotals:  [[total, over price, under price], ...]
A rung reaches the card only after:
  * the game has a posted, admitted main line of the same kind (orientation anchor), else ALT_NO_MAIN_LINE;
  * the shared ladder check (bad quote, duplicate of the main line, conflicting duplicate,
    market probabilities that move against the line);
  * the rung's no-vig probability is within MAX_OFF_MAIN of what DK's own main line implies at that
    number (ALT_OFF_MAIN_LINE): a dropped decimal such as -105 for -10.5 is a capture error, not an
    edge. A small typo (-3 for -8) can still
    sit inside the bound. DK is compared with DK here; the model's projection is not used;
  * the runner's own quote sanity on the rung's pair (same rule as every main quote);
  * the owner price scope on the rung's pair (OS.refusal, the +250 cap), per rung.
Rows then go through the runner's unchanged finalize, bowl Over bias, contradiction filter and
lane caps. A rung keeps its main market's correlation signal, and the runner's lane caps also allow
no second play from the same side or points group of a game when either one is an alt (STACK_CAP_ALT):
two rungs can sit on opposite sides, which have different signals.
Whole-point rungs carry their push probability (p_push) and their EV counts the refund.
"""
from __future__ import annotations

import os
import sys
from statistics import NormalDist

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import sportsedge_cfb_model as M  # noqa: E402  frozen model, imported unchanged
import alt_line_pricing as ALP  # noqa: E402
import owner_price_scope as OS  # noqa: E402

MARKETS = {"spread": "Alt Spread", "total": "Alt Total"}
MAX_OFF_MAIN = 0.15     # data-integrity bound on a rung vs DK's main line; not a model threshold


def off_main(kind, line, pa, pb, main, sd):
    """Gap between a rung's no-vig side-a probability and the one DK's main line implies there."""
    ml, mpa = float(main[0]), ALP.novig(main[1], main[2])[0]
    sign = -1 if kind == "spread" else 1        # side a wins when X > sign * line
    center = sign * ml + sd * NormalDist().inv_cdf(mpa)
    win, push, _ = ALP.line_probs(center, sd, sign * line)
    return abs(ALP.novig(pa, pb)[0] - win / (1 - push))


def _row(proj, market, pick, line, odds, side, push, direction, signal, mean):
    return {"gameId": proj["game"]["id"], "game": f"{proj['away']} @ {proj['home']}",
            "market": market, "pick": pick, "line": line, "odds": odds,
            "p_model": side["win"], "p_market": side["market"], "p_blend": side["blend"],
            "p_push": push, "ev_raw": side["ev_raw"], "ev_blend": side["ev_blend"],
            "direction": direction, "proj": mean, "signal": signal}


def price_alts(proj, line, quote_sanity):
    """(rows, refused reasons). quote_sanity is the runner's main-quote rule (pa, pb) -> reason|None."""
    H, A = proj["home"], proj["away"]; gid = proj["game"]["id"]
    rows, refused = [], []
    spec = (("spread", line.get("altSpreads"), ("spread", "spreadHomeOdds", "spreadAwayOdds"),
             proj["margin"], M.SD_MARGIN),
            ("total", line.get("altTotals"), ("overUnder", "overOdds", "underOdds"),
             proj["total"], M.SD_TOTAL))
    for kind, rungs, mkeys, mu, sd in spec:
        market = MARKETS[kind]
        if not rungs:
            continue
        if not isinstance(rungs, list):
            refused.append(f"{market}: ALT_BAD_QUOTE: ladder is not a list"); continue
        main = tuple(line.get(k) for k in mkeys)
        if any(v is None for v in main):
            refused.append(f"{market}: ALT_NO_MAIN_LINE: no admitted main line to orient the ladder"); continue
        kept, bad = ALP.check_ladder(kind, [r if isinstance(r, (list, tuple)) else (r,) for r in rungs], main)
        refused += [f"{market} {l}: {why}" for l, why in bad]
        for l, pa, pb in kept:
            gap = off_main(kind, l, pa, pb, main, sd)
            why = (f"ALT_OFF_MAIN_LINE: market probability is {gap:.2f} away from the main line's"
                   if gap > MAX_OFF_MAIN else None) or quote_sanity(pa, pb) or OS.refusal([pa, pb], moneyline=False)
            if why:
                refused.append(f"{market} {l:g}: {why}"); continue
            q = ALP.price_rung(kind, l, pa, pb, mu, sd, M.P_BLEND_MODEL)
            if kind == "spread":
                rows.append(_row(proj, market, f"{H} {l:+g}", l, pa, q["a"], q["push"], None,
                                 f"{gid}|SIDE|{H}", mu))
                rows.append(_row(proj, market, f"{A} {-l:+g}", -l, pb, q["b"], q["push"], None,
                                 f"{gid}|SIDE|{A}", -mu))
            else:
                rows.append(_row(proj, market, f"Over {l:g}", l, pa, q["a"], q["push"], "over",
                                 f"{gid}|PTS|UP", mu))
                rows.append(_row(proj, market, f"Under {l:g}", l, pb, q["b"], q["push"], "under",
                                 f"{gid}|PTS|DOWN", mu))
    return rows, refused
