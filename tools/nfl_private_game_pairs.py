"""Supplemental paper-only DK scores markets from the same retained D2 draws."""
from collections import Counter
from datetime import timedelta

from research.nfl_warehouse.warehouse import _utc
from research.nfl_usage_props.private_pairs import OPAQUE, implied, line_of, odds_valid


ALT_LABELS = {"spread": "Alt Spread", "total": "Alt Total", "team_total": "Alt Team Total"}
ALT_STATUS = "MODEL_ONLY_ALTERNATE"


def identity(row):
    market, period, side = (row.get(k) for k in ("market", "period", "side"))
    game_periods = ("2H", "Q1", "Q2", "Q3", "Q4")
    if row.get("capture_kind") == "ALT_RESEARCH":
        game_periods += ("FG", "1H")
    if market == "team_total" and period in ("FG", "1H", "2H", "Q1", "Q2", "Q3", "Q4") and side in ("home", "away"):
        line = line_of(row.get("line"))
    elif period in game_periods and market == "total" and side == "game":
        line = line_of(row.get("line"))
    elif period in game_periods and market == "spread" and side == "home":
        a, b = row.get("line"), row.get("opposite_line")
        if type(a) not in (int, float) or type(b) not in (int, float) or b != -a:
            return None
        if line_of(abs(a)) is None:
            return None
        line = float(a)
    else:
        return None
    return None if line is None else (market, period, side, line)


def price(rows, *, game_id, dk_event_id, home, away, observed_utc, decision_utc,
          kickoff, model_freeze_utc, draws, d2):
    if not isinstance(dk_event_id, str) or not OPAQUE.fullmatch(dk_event_id):
        raise ValueError("GAME_PAIR_EVENT_ID")
    observed, decision, freeze = map(_utc, (observed_utc, decision_utc, model_freeze_utc))
    if not freeze <= observed <= decision < kickoff or decision - observed > timedelta(minutes=90):
        raise ValueError("GAME_PAIR_RECEIPT_CLOCK")
    out = []
    valid = [r if isinstance(r, dict) else {} for r in rows]
    def scoped_key(row):
        market_key = identity(row)
        return None if market_key is None else (row.get("capture_kind") == "ALT_RESEARCH", market_key)
    keys = Counter(scoped_key(r) for r in valid)
    ids = Counter(r["offer_id"] for r in valid if isinstance(r.get("offer_id"), str))
    for i, r in enumerate(valid, 1):
        key = identity(r)
        oid = r.get("offer_id")
        a, b = r.get("price_a"), r.get("price_b")
        kind, original = r.get("capture_kind"), r.get("original_market")
        research = kind == "ALT_RESEARCH"
        reason, prob = None, None
        if not isinstance(oid, str) or not OPAQUE.fullmatch(oid):
            reason = "GAME_PAIR_ID_MISSING"
        elif ids[oid] > 1 or (key is not None and keys[scoped_key(r)] > 1):
            reason = "DUPLICATE_GAME_PAIR_ALL_COPIES_HELD"
        elif (r.get("book"), r.get("game_id"), r.get("dk_event_id"), r.get("home"), r.get("away")) != (
                "DK", game_id, dk_event_id, home, away):
            reason = "GAME_PAIR_EVENT_OR_ORIENTATION_MISMATCH"
        elif key is None:
            reason = "GAME_PAIR_MARKET_PERIOD_OR_LINE_UNSUPPORTED"
        elif research and ALT_LABELS[key[0]] != original:
            reason = "ALT_ORIGINAL_LABEL_MISMATCH"
        elif kind == "MAIN" and original in ALT_LABELS.values():
            reason = "ALT_LABEL_REQUIRES_EXPLICIT_SCOPE"
        elif r.get("settlement") != "DK_NFL_SCORE_PAIR" or r.get("capture_kind") not in ("MAIN", "ALT_STRAIGHT", "ALT_RESEARCH"):
            reason = "GAME_PAIR_SETTLEMENT_UNVERIFIED"
        elif not odds_valid(a) or not odds_valid(b) or (not research and not .995 <= implied(a) + implied(b) <= 1.25):
            reason = "GAME_PAIR_NEEDS_BOTH_PRICES"
        else:
            try:
                captured = _utc(r["captured_utc"])
            except (KeyError, TypeError, ValueError, AttributeError):
                reason = "GAME_PAIR_CAPTURE_CLOCK"
            else:
                if not freeze <= captured <= observed or decision - captured > timedelta(minutes=90):
                    reason = "GAME_PAIR_CAPTURE_CLOCK"
            if reason is None:
                market, period, side, line = key
                prob = d2.price(draws, market, period=period, side=side, line=line)
                if "status" in prob:
                    reason, prob = "GAME_PAIR_NO_D2_FORECAST", None
        for j, leg in enumerate(("A", "B")):
            sel = ("HOME", "AWAY") if r.get("market") == "spread" else ("OVER", "UNDER")
            row = {"source": "DK_D2_GAME_PAIR", "observed_index": i, "offer_id": oid,
                   "a_or_b": leg, "selection": sel[j], "market": r.get("market"),
                   "period": r.get("period"), "team_side": r.get("side"),
                   "line": (key[-1] * (-1 if j and key[0] == "spread" else 1)) if key else None,
                   "capture_kind": kind, "original_market": original,
                   "status": (ALT_STATUS if research else "PAPER_PRICED") if prob else "HELD",
                   "reason": "NO_VERIFIED_STRAIGHT_OR_JOINT_ELIGIBILITY" if research and prob else reason,
                   "approved_stake_u": 0}
            if prob:
                sides = ("cover", "lose") if key[0] == "spread" else ("over", "under")
                win, loss, push = prob[sides[j]], prob[sides[1-j]], prob["push"]
                row.update(p_win=win, p_push=push)
                if not research:
                    quote = (a, b)[j]
                    profit = quote / 100 if quote > 0 else -100 / quote
                    row.update(odds=quote, paper_ev=win*profit-loss,
                               market_p_novig=implied(quote)/(implied(a)+implied(b)))
            out.append(row)
    return out
