"""Versioned input-order determinism wrapper for frozen PGA tournament_sim.py.

Leaves SHA-frozen models/pga/tournament_sim.py completely untouched and does
not alter any simulation or probability math. Canonicalizes player ordering by
ascending player_id before delegating to frozen tournament_sim.simulate(), and
emits canonically sorted player keys in the output.

Note: Fixing alphabetical tie-breaking in top5/top10/top20 changes output
probabilities and is tracked separately as a slow-track model change in
docs/research/PGA_TOPK_TIE_SYMMETRY_DESIGN_20261223.md.

Research-only. PAPER / 0u. Zero families are validated.
"""
from __future__ import annotations

from typing import Any

try:
    from models.pga import tournament_sim as _frozen_sim
except ImportError:  # pragma: no cover
    import tournament_sim as _frozen_sim  # type: ignore

WRAPPER_SCHEMA = "sportsedge-pga-sim-wrapper-v1"


def simulate_deterministic(
    players: list[dict[str, Any]],
    n: int = 10000,
    seed: int = 17,
    rounds: int = 4,
    cut_after: int | None = 2,
    cut_size: int = 65,
    course_par: float = 72,
    common_sd: float = 0.0,
) -> dict[str, Any]:
    """Validate, canonically sort by player_id, and delegate to frozen simulate().

    cut_after=None is an event without a cut: make_cut is then None (does not apply), never 0."""
    _frozen_sim.validate_field(players, rounds=rounds)
    ordered = sorted(players, key=lambda p: p["player_id"])
    result = _frozen_sim.simulate(
        ordered,
        n=n,
        seed=seed,
        rounds=rounds,
        cut_after=cut_after,
        cut_size=cut_size,
        course_par=course_par,
        common_sd=common_sd,
    )
    canonical_players = {pid: result["players"][pid] for pid in sorted(result["players"].keys())}
    out = dict(result)
    if cut_after is None:
        canonical_players = {pid: {**v, "make_cut": None} for pid, v in canonical_players.items()}
        out["limitations"] = [*result["limitations"], "NO_CUT_EVENT"]
    out["players"] = canonical_players
    out["wrapper_schema"] = WRAPPER_SCHEMA
    out["input_order_canonicalized"] = True
    return out
