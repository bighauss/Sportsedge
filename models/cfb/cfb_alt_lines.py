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
  * the runner's own quote sanity on the rung's pair (same rule as every main quote);
  * the owner price scope on the rung's pair (OS.refusal, the +250 cap), per rung.
Rows then go through the runner's unchanged finalize, bowl Over bias, contradiction filter and
lane caps. A rung shares its main market's correlation signal, so an alt and its main line (or two
rungs) can never both be ranked on one game: the existing STACK_CAP_CLUSTER rule keeps the best one.
Whole-point rungs carry their push probability (p_push) and their EV counts the refund.
"""
from __future__ import annotations

from datetime import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import sportsedge_cfb_model as M  # noqa: E402  frozen model, imported unchanged
import alt_line_pricing as ALP  # noqa: E402
import owner_price_scope as OS  # noqa: E402

MARKETS = {"spread": "Alt Spread", "total": "Alt Total"}


def _quote_lineage(line, kind, main, rung):
    """Bind declared origins to the exact normalized rung and main pair.

    No raw CSV is available to this pricer. The status is review-only even
    when all declared fields match; it is not source or clock attestation.
    """
    evidence = line.get("altQuoteLineage")
    if evidence is None:
        return {"status": "NO_RAW_ROW_LINEAGE_REVIEW_ONLY"}
    mismatch = {"status": "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY"}
    if not isinstance(evidence, dict):
        return mismatch
    family = evidence.get("altSpreads" if kind == "spread" else "altTotals")
    if not isinstance(family, dict) or not isinstance(family.get("rungs"), list):
        return mismatch
    def valid_observation(o):
        if (not isinstance(o, dict) or type(o.get("source_row_index")) is not int
                or o["source_row_index"] < 1
                or not isinstance(o.get("parsed_row_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", o["parsed_row_sha256"])
                or not isinstance(o.get("source_clock_ct"), str)
                or not isinstance(o.get("captured_utc"), str)):
            return False
        try:
            return datetime.fromisoformat(o["captured_utc"]).tzinfo is not None
        except ValueError:
            return False
    def matches(record, quote):
        return (isinstance(record, dict) and record.get("normalized_quote") == list(quote)
                and isinstance(record.get("observations"), list) and bool(record["observations"])
                and all(valid_observation(o) for o in record["observations"]))
    anchors = family.get("main")
    offered = [r for r in family["rungs"] if matches(r, rung)]
    if not matches(anchors, main) or len(offered) != 1 or type(evidence.get("orientation_flipped")) is not bool:
        return mismatch
    indices = [o["source_row_index"] for o in anchors["observations"] + offered[0]["observations"]]
    if len(set(indices)) != len(indices):
        return mismatch
    digest = evidence.get("source_csv_sha256")
    if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        return mismatch
    return {"status": "DECLARED_CSV_ROW_REVIEW_ONLY" if digest else "DECLARED_ROW_ONLY_REVIEW_ONLY",
            "source_csv_sha256": digest, "orientation_flipped": evidence["orientation_flipped"],
            "main": anchors, "rung": offered[0]}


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
            why = quote_sanity(pa, pb) or OS.refusal([pa, pb], moneyline=False)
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
            evidence = _quote_lineage(line, kind, main, (l, pa, pb))
            side_names = ("home", "away") if kind == "spread" else ("over", "under")
            for row, side_name in zip(rows[-2:], side_names):
                row["quote_lineage"] = dict(evidence, offered_side=side_name)
    return rows, refused
