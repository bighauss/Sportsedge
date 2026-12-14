"""Isolated U1 preregistration arithmetic; no live enrollment or pricing."""

from dataclasses import dataclass
from datetime import datetime
from math import fsum, isclose, isfinite
import re

# Channel order: targets, carries, red-zone targets, red-zone carries.
Counts = tuple[float, float, float, float]
_SKILL = {"RB", "WR", "TE"}
_ID = re.compile(r"00-[0-9]{7}")


@dataclass(frozen=True)
class Share:
    player_id: str
    position: str
    status: str
    counts: Counts


@dataclass(frozen=True)
class Receipt:
    allocations: dict[str, Counts]
    baseline_residual: Counts
    unallocated_removed: Counts


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        raise ValueError("EXPECTED_UTC")
    return datetime.fromisoformat(value)


def _validate(counts):
    if len(counts) != 4 or any(type(x) not in (int, float) or not isfinite(x) or x < 0
                              for x in counts):
        raise ValueError("INVALID_CHANNEL_COUNTS")
    if counts[2] > counts[0] or counts[3] > counts[1]:
        raise ValueError("RED_ZONE_EXCEEDS_CHANNEL")


def allocate(rows, pool, *, expected_ids, observed_utc, cutoff_utc, kickoff_utc):
    """Allocate only from fixture-bound inputs supplied by a verified caller.

    Status is explicit, not inferred from omission on an inactive list. The
    caller must independently attest the complete projected roster, roles,
    locked U1 baseline and actual source clocks before any future enrollment.
    """
    if not _utc(observed_utc) < _utc(cutoff_utc) < _utc(kickoff_utc):
        raise ValueError("INVALID_PREGAME_ORDERING")
    _validate(pool)
    players = {}
    for row in rows:
        if not _ID.fullmatch(row.player_id):
            raise ValueError("INVALID_PLAYER_ID")
        if row.player_id in players:
            raise ValueError("DUPLICATE_PLAYER")
        if row.status not in ("ACTIVE", "INACTIVE"):
            raise ValueError("STATUS_UNVERIFIED")
        if row.position == "QB" and row.status == "INACTIVE":
            raise ValueError("INACTIVE_QB")
        _validate(row.counts)
        if row.position not in _SKILL | {"QB"} and any(row.counts):
            raise ValueError("ROLE_MISMATCH")
        players[row.player_id] = row
    if not players or players.keys() != set(expected_ids):
        raise ValueError("ROSTER_CENSUS_MISMATCH")

    rows = list(players.values())
    active = [r for r in rows if r.position in _SKILL and r.status == "ACTIVE"]
    removed_rows = [r for r in rows if r.position in _SKILL and r.status == "INACTIVE"]
    attr = tuple(fsum(r.counts[i] for r in rows) for i in range(4))
    residual = tuple(p - a for p, a in zip(pool, attr))
    if any(x < 0 for x in residual):
        raise ValueError("OVERALLOCATED_BASELINE")
    removed = tuple(fsum(r.counts[i] for r in removed_rows) for i in range(4))
    active_shares = tuple(fsum(r.counts[i] for r in active) for i in range(4))
    unallocated = tuple(loss if not share else 0 for loss, share in zip(removed, active_shares))
    allocations = {}
    for r in rows:
        if r in removed_rows:
            counts = (0, 0, 0, 0)
        elif r in active:
            counts = tuple(x + (x / share * loss if share else 0)
                           for x, share, loss in zip(r.counts, active_shares, removed))
        else:
            counts = r.counts
        _validate(counts)
        allocations[r.player_id] = counts
    for i, total in enumerate(pool):
        accounted = fsum([x[i] for x in allocations.values()] + [residual[i], unallocated[i]])
        if not isclose(accounted, total, rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("POOL_NOT_CONSERVED")
    return Receipt(allocations, residual, unallocated)
