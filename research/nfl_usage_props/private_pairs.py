"""Paper-only U1 pricing for exact, two-sided, roster-bound NFL prop offers."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import re

from research.nfl_warehouse.warehouse import _utc
from . import usage_props as U

GSIS = re.compile(r"[0-9]{2}-[0-9]{7}")
OPAQUE = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


def line_of(v):
    if type(v) not in (str, int, float):
        return None
    try:
        n = Decimal(str(v))
        if n.is_finite() and 0 <= n <= 1200 and n * 2 == (n * 2).to_integral_value():
            return float(n)
    except (InvalidOperation, ValueError):
        pass
    return None


def identify(r):
    keys = [r.get(k) for k in ("game_id", "dk_event_id", "team", "gsis_id", "period")]
    mk = U.market_of(r["market"]) if isinstance(r.get("market"), str) else None
    line = line_of(r.get("line"))
    if any(not isinstance(x, str) or not x for x in keys) or not mk or line is None:
        return None
    return (*keys, mk, line)


def odds_valid(n):
    return type(n) is int and 100 <= abs(n) <= 10000


def implied(n):
    return 100 / (100 + n) if n > 0 else -n / (100 - n)


def price(rows, *, game_id, dk_event_id, observed_utc, decision_utc, kickoff,
          bound_roster, engine, params):
    """Two dispositions per attempted pair. IDs and receipts come from private intake."""
    if (not isinstance(rows, list) or not isinstance(dk_event_id, str)
            or not OPAQUE.fullmatch(dk_event_id)):
        raise ValueError("PAIRED_PROP_MANIFEST_SCHEMA")
    observed, decision = _utc(observed_utc), _utc(decision_utc)
    if not observed <= decision < kickoff or decision - observed > timedelta(minutes=90):
        raise ValueError("PAIRED_PROP_RECEIPT_CLOCK")
    keys = Counter(identify(r) for r in rows if isinstance(r, dict))
    offers = Counter(r["offer_id"] for r in rows if isinstance(r, dict)
                     and isinstance(r.get("offer_id"), str))
    result = []
    for i, rr in enumerate(rows, 1):
        r = rr if isinstance(rr, dict) else {}
        key = identify(r)
        oid = r.get("offer_id")
        team, pid = r.get("team"), r.get("gsis_id")
        bound = bound_roster.get(team) if isinstance(team, str) else None
        model = None
        if ((key is not None and keys[key] > 1) or (isinstance(oid, str) and offers[oid] > 1)):
            why = "DUPLICATE_PAIR_ALL_COPIES_HELD"
        elif not isinstance(oid, str) or not OPAQUE.fullmatch(oid):
            why = "PAIR_ID_MISSING"
        elif r.get("book") != "DK" or r.get("game_id") != game_id or r.get("dk_event_id") != dk_event_id:
            why = "PAIR_EVENT_OR_BOOK_MISMATCH"
        elif r.get("period") != "FG" or r.get("capture_kind") != "MAIN":
            why = "NO_FULL_GAME_MAIN_PROP_MODEL"
        elif key is None:
            why = "PAIR_MARKET_OR_LINE_INVALID"
        elif r.get("settlement") != "DK_FG_STAT_OU":
            why = "PROP_SETTLEMENT_UNVERIFIED"
        elif key[-2] not in U.MARKETS:
            why = "NO_U1_MARKET_MODEL"
        elif key[-2] in ("anytime_td", "td_2plus") and key[-1] != (
            .5 if key[-2] == "anytime_td" else 1.5
        ):
            why = "BINARY_TOUCHDOWN_LINE_INVALID"
        elif bound is None or not isinstance(pid, str) or not GSIS.fullmatch(pid) or pid not in bound["roster_roles"]:
            why = "PLAYER_ID_NOT_ON_EXACT_ROSTER"
        elif pid in bound["inactive_ids"]:
            why = "OFFICIALLY_INACTIVE"
        elif bound["roster_roles"][pid] == "QB":
            why = "STARTING_QB_NOT_VERIFIED_FOR_PRICING"
        elif bound["inactive_ids"]:
            why = "UNVALIDATED_INACTIVE_TEAM_WORKLOAD"
        else:
            try:
                captured = _utc(r["captured_utc"])
                if not captured <= observed or decision - captured > timedelta(minutes=90):
                    raise ValueError("PAIR_CAPTURE_CLOCK")
            except (ValueError, TypeError, AttributeError, KeyError):
                why = "PAIR_CAPTURE_CLOCK"
            else:
                po, pu = r.get("price_over"), r.get("price_under")
                if not (odds_valid(po) and odds_valid(pu)):
                    why = "NO_VALID_TWO_SIDED_PRICE"
                else:
                    a, b = implied(po), implied(pu)
                    m = engine.project(pid, team) if engine.meta.get(pid, {}).get("team") == team else None
                    if not 0.995 <= a + b <= 1.25:
                        why = "PAIR_IMPLAUSIBLE_OVERROUND"
                    elif m is None:
                        why = "NO_U1_PLAYER_PROJECTION"
                    else:
                        try:
                            win, push = U.prob_over(key[-2], m[0], key[-1], params)
                        except U.NoData:
                            why = "NO_U1_MARGINAL_SUPPORT"
                        else:
                            if not (0 <= win <= 1 and 0 <= push <= 1 and win+push <= 1):
                                why = "INVALID_U1_PROBABILITIES"
                            else:
                                why = None
                                model = ((win, push, a/(a+b), po), (1-win-push, push, b/(a+b), pu))
        for j, side in enumerate(("OVER", "UNDER")):
            row = {"source": "DK_BOUND_PAIR", "observed_index": i, "offer_id": oid,
                   "market": r.get("market"), "period": r.get("period"), "team": team, "gsis_id": pid,
                   "line": line_of(r.get("line")), "side": side, "status": "PAPER_PRICED" if model else "HELD",
                   "reason": why, "approved_stake_u": 0}
            if model:
                win, push, market, quote = model[j]
                profit = quote / 100 if quote > 0 else 100 / -quote
                row.update(odds=quote,p_win=win,p_push=push,market_p_novig=market,
                           paper_ev=win*profit-(1-win-push))
            result.append(row)
    return result
