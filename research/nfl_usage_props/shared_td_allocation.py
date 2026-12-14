"""Research-only, shared offensive TD allocation. PAPER / 0u.

Each offensive TD is credited to exactly one scoring player or an explicit
unassigned bucket. The passing QB is not credited as the scorer. No inferred
rush/receiving mode, defensive scorer, or first scorer without ordered events.
Weights must be independently derived PIT and roster-bound by the caller.
"""
from collections import Counter
from math import isfinite, fsum

STATUS = "PAPER_0U_UNVALIDATED_SHARED_TD"


class TDError(ValueError):
    pass


def _pair(draw, key):
    values = draw.get(key)
    if not isinstance(values, (tuple, list)) or len(values) != 2 or any(
        type(n) is not int or n < 0 for n in values
    ):
        raise TDError("TD_COUNTS_INVALID")
    return tuple(values)


def _weights(mapping):
    if not isinstance(mapping, dict) or None not in mapping:
        raise TDError("TD_RESIDUAL_WEIGHT_REQUIRED")
    if any(
        (k is not None and (not isinstance(k, str) or not k.strip()))
        or type(v) not in (int, float) or not isfinite(v) or v < 0
        for k, v in mapping.items()
    ):
        raise TDError("TD_WEIGHTS_INVALID")
    ids = sorted(k for k in mapping if k is not None)
    ids.append(None)
    weights = [mapping[k] for k in ids]
    try:
        total = fsum(weights)
    except OverflowError:
        raise TDError("TD_WEIGHTS_INVALID") from None
    if not isfinite(total) or total <= 0:
        raise TDError("TD_WEIGHTS_EMPTY")
    return ids, [w / total for w in weights]


def allocate(draw, *, team_weights, rng, ordered_events=None):
    """Allocate per-draw D2 offensive TD budgets; never invent event order.

    team_weights: length-2 sequence of {player_id: scorer weight, None:
    explicit residual weight}. One ID may not occur on both sides.
    ordered_events: optional sequence of (side_index, "offense"|"other")
    covering all TDs in chronological order. If supplied, the events must
    reconcile with draw counts and first_td side; if absent, first player
    TD is withheld (except a deterministic no-TD outcome).
    """
    total, other = _pair(draw, "tds"), _pair(draw, "opp_tds")
    if any(o > n for o, n in zip(other, total)):
        raise TDError("TD_OTHER_EXCEEDS_TOTAL")
    offense = tuple(n - o for n, o in zip(total, other))
    if not isinstance(team_weights, (tuple, list)) or len(team_weights) != 2:
        raise TDError("TD_WEIGHTS_INVALID")
    choices = [_weights(w) for w in team_weights]
    if (set(team_weights[0]) & set(team_weights[1])) - {None}:
        raise TDError("TD_PLAYER_ON_BOTH_SIDES")

    first_side = draw.get("first_td")
    if (sum(total) == 0 and first_side is not None) or (
        sum(total) > 0 and (type(first_side) is not int or first_side not in (0, 1)
                            or total[first_side] == 0)
    ):
        raise TDError("FIRST_TD_SIDE_INVALID")

    if ordered_events is not None:
        if not isinstance(ordered_events, (tuple, list)):
            raise TDError("TD_ORDER_INVALID")
        events = []
        for event in ordered_events:
            if (not isinstance(event, (tuple, list)) or len(event) != 2
                    or type(event[0]) is not int or event[0] not in (0, 1)
                    or event[1] not in ("offense", "other")):
                raise TDError("TD_ORDER_INVALID")
            events.append(tuple(event))
        actual = Counter(events)
        if any(actual[i, kind] != expected[i] for kind, expected in
               (("offense", offense), ("other", other)) for i in (0, 1)):
            raise TDError("TD_ORDER_COUNTS_MISMATCH")
        if events and events[0][0] != first_side:
            raise TDError("TD_ORDER_FIRST_SIDE_MISMATCH")

    allocated = [rng.choices(*choices[i], k=offense[i]) for i in (0, 1)]
    counters = [dict(Counter(ids)) for ids in allocated]
    first_scorer = None
    if sum(total) == 0:
        first_status = "NO_TOUCHDOWN"
    elif ordered_events is None:
        first_status = "FIRST_TD_ORDER_UNAVAILABLE"
    elif events[0][1] == "other":
        first_status = "FIRST_TD_NON_OFFENSIVE_UNASSIGNED"
    else:
        first_scorer = allocated[first_side][0]
        first_status = "FIRST_TD_ALLOCATED" if first_scorer is not None else "FIRST_TD_RESIDUAL"
    return {"status": STATUS, "offensive_tds": offense,
            "supported_player_ids": tuple(tuple(k for k in ids if k is not None)
                                          for ids, _ in choices),
            "player_td_counts": tuple({k: n for k, n in c.items() if k is not None}
                                      for c in counters),
            "residual_tds": tuple(c.get(None, 0) for c in counters),
            "first_td_scorer": first_scorer, "first_td_status": first_status}


def probabilities(allocations, *, side, player_id):
    """Unconditional empirical proportions; no dropping unknown first events."""
    if type(side) is not int or side not in (0, 1) or not player_id or not allocations:
        raise TDError("TD_PRICE_INPUT_INVALID")
    if any(player_id not in a["supported_player_ids"][side] for a in allocations):
        raise TDError("TD_PLAYER_NOT_SUPPORTED")
    n = len(allocations)
    counts = [a["player_td_counts"][side].get(player_id, 0) for a in allocations]
    known = all(a["first_td_status"] in ("FIRST_TD_ALLOCATED", "NO_TOUCHDOWN")
                for a in allocations)
    return {"status": STATUS, "n": n, "p_anytime": sum(c > 0 for c in counts) / n,
            "p_two_plus": sum(c > 1 for c in counts) / n,
            "p_first": (sum(a["first_td_scorer"] == player_id for a in allocations) / n
                        if known else None),
            "first_status": "PRICED" if known else "FIRST_TD_UNRESOLVED_DRAWS"}
