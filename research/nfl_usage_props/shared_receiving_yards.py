"""Research-only allocation of verified gross receiving yards to receiver counts.

This is a structural allocation proxy, not a calibrated player-yard model. A
caller must supply gross receiving yards (not net passing yards), completions,
and receiver-level reception counts from the *same* simulation draw. ``None``
is the explicit unbound receiver bucket, never an inferred player ID.
"""
from fractions import Fraction
from numbers import Integral, Real
import math
from typing import Mapping


def _integer(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(f"{label} must be an integer")
    return int(value)


def allocate_receiving_yards(
    gross_yards: int,
    completions: int,
    reception_counts: Mapping[str | None, int],
    yards_per_reception: Mapping[str | None, float],
) -> dict[str | None, int]:
    """Reconcile one draw; fail closed on incomplete counts or missing rates.

    Allocate integer yards by historical expected yards (count times rate),
    with exact largest-remainder conservation and stable ID tie breaks. A
    nonpositive team yard budget is allowed: zero is conserved and negative
    budgets are allocated by magnitude. The proxy does not model mixed-sign
    individual catches, yard variance or catch-level mechanics.
    """
    budget = _integer(gross_yards, "gross_yards")
    total = _integer(completions, "completions")
    counts = {pid: _integer(count, "reception count") for pid, count in reception_counts.items()}
    if any(pid is not None and (not isinstance(pid, str) or not pid.strip()) for pid in counts):
        raise ValueError("receiver IDs must be nonempty strings or the explicit residual None")
    if total < 0 or any(count < 0 for count in counts.values()) or sum(counts.values()) != total:
        raise ValueError("receiver counts must reconcile to nonnegative completions")
    result = dict.fromkeys(counts, 0)
    if not total:
        if budget:
            raise ValueError("nonzero receiving yards without a completion")
        return result
    weights = {}
    for pid, count in counts.items():
        if not count:
            continue
        rate = yards_per_reception.get(pid)
        if isinstance(rate, bool) or not isinstance(rate, Real) or not math.isfinite(rate) or rate <= 0:
            raise ValueError(f"missing or invalid yards per reception for {pid!r}")
        weights[pid] = count * Fraction(str(rate))
    weight_total = sum(weights.values())
    quotas = {pid: abs(budget) * weight / weight_total for pid, weight in weights.items()}
    for pid, quota in quotas.items():
        result[pid] = int(quota)
    left = abs(budget) - sum(result.values())
    order = sorted(quotas, key=lambda pid: (-(quotas[pid] - result[pid]), pid is None, pid or ""))
    for pid in order[:left]:
        result[pid] += 1
    return {pid: -yards if budget < 0 else yards for pid, yards in result.items()}
