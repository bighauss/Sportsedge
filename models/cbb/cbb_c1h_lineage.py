"""Native C1H display lineage: preserve the two full-game anchor observations.

Uses the existing shadow pricer, without changing its frozen fit, price math,
or forward enrollment. Caller must already have applied converter, identity,
freeze and tip guards. All outputs remain unvalidated PAPER/0u.
"""
from datetime import datetime
import math
import cbb_c1h_shadow as C1H


def _origin(row):
    capture = row.get("capture_id")
    return {"captured_utc":row.get("captured_utc"),
            "capture_id":capture if isinstance(capture,str) and capture else None,
            "clock_basis":row.get("_c1h_clock_basis","ROW")}


def _clock(origin):
    stamp = origin["captured_utc"]
    dt = datetime.fromisoformat(stamp.replace("Z","+00:00"))
    if dt.tzinfo is None:
        raise ValueError("unqualified clock")
    return dt


def price_with_lineage(board_rows, *, totals_order, fit=None):
    """Price each 1H quote with its explicit, unambiguous FG anchor pair."""
    fit = fit or C1H.load_fit()
    fg = {}
    for row in board_rows:
        if (row.get("sport")!="CBB" or row.get("period","FG")!="FG"
                or row.get("market") not in ("SPREAD","TOTAL")):
            continue
        try:
            line = float(row["line"])
            if not math.isfinite(line):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        slot = fg.setdefault(C1H._key(row),{}).setdefault(row["market"],[])
        # Identical duplicate observations may collapse, but a changed
        # anchor/capture/price may never win by input ordering.
        identity = (line,_origin(row),row.get("price_a"),row.get("price_b"))
        if not any(key==identity for key,_ in slot):
            slot.append((identity,row))

    rows, skipped = [], []
    for quote in board_rows:
        if quote.get("sport")!="CBB" or quote.get("period")!="1H":
            continue

        def skip(reason):
            skipped.append({"game":f"{quote.get('away')} @ {quote.get('home')}",
                            "market":quote.get("market"),"line":quote.get("line"),"reason":reason})

        if quote.get("market") not in C1H.MARKETS:
            skip("NO_MODEL_C1H_SCOPE")
            continue
        slots = fg.get(C1H._key(quote),{})
        if any(len(v)>1 for v in slots.values()):
            skip("FG_ANCHOR_CONFLICT")
            continue
        if not all(slots.get(k) for k in ("SPREAD","TOTAL")):
            skip("NO_FG_ANCHOR")
            continue
        spread,total = (slots[k][0][1] for k in ("SPREAD","TOTAL"))
        origins = [_origin(r) for r in (quote,spread,total)]
        bases = {x["clock_basis"] for x in origins}
        if bases not in ({"ROW"},{"BOARD_FALLBACK"}):
            skip("CAPTURE_LINEAGE_INCOMPLETE")
            continue
        try:
            q,s,t = map(_clock,origins)
        except (AttributeError, TypeError, ValueError):
            skip("CAPTURE_TIME_INVALID")
            continue
        if max(s,t)>q:
            skip("FG_ANCHOR_AFTER_1H_CAPTURE")
            continue
        if bases=={"BOARD_FALLBACK"}:
            status = "BOARD_CLOCK_NOT_ROW_ATTESTED"
        elif not all(o["capture_id"] for o in origins):
            status = "ROW_CLOCK_ONLY_NOT_ATTESTED"
        elif origins[0]==origins[1]==origins[2]:
            status = "SAME_DECLARED_CAPTURE_NOT_ATTESTED"
        else:
            status = "MIXED_DECLARED_REVIEW_ONLY"
        priced,held = C1H.price([spread,total,quote], totals_order=totals_order,fit=fit)
        for row in priced:
            row["capture_lineage"] = {"status":status, "quote":origins[0],
                                      "fg_spread":dict(origins[1],line=float(spread["line"])),
                                      "fg_total":dict(origins[2],line=float(total["line"]))}
        rows.extend(priced)
        skipped.extend(held)
    return rows,skipped
