"""Opt-in shadow targets/carries fair probabilities; never a card or U1 enrollment."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite
from random import Random

from research.nfl_drive_sim.drive_opportunities import replay_trace
from research.nfl_usage_props.inactive_allocation import Counts, Share, allocate


@dataclass(frozen=True)
class Team:
    rows: tuple[Share, ...]
    baseline_pool: Counts
    expected_ids: frozenset[str]


def run(draws, verified_tapes, teams, offers, *, seed, **clocks):
    """Use caller-attested fixture inputs. Reject the batch, never drop a draw."""
    if len(teams) != 2 or teams[0].expected_ids & teams[1].expected_ids:
        raise ValueError("ROSTER_OVERLAP_OR_MISSING_TEAM")
    roster = {r.player_id: r for team in teams for r in team.rows}
    receipts = [allocate(t.rows, t.baseline_pool, expected_ids=t.expected_ids, **clocks)
                for t in teams]
    if not offers or len(set(offers)) != len(offers):
        raise ValueError("EMPTY_OR_DUPLICATE_OFFER_SET")
    for player, stat, line in offers:
        if (player not in roster or stat not in ("targets", "carries")
                or not isfinite(line) or line < 0):
            raise ValueError("UNSUPPORTED_OFFER")
    counts = [[0, 0, 0] if roster[p].status == "ACTIVE" else None for p, _, _ in offers]
    rng = Random(seed)
    n = 0
    for trace, expected_score in draws:
        pools = replay_trace(trace, verified_tapes)
        score = [0, 0]
        for d in trace:
            k = d["team_index"]
            score[k] += d["offense_points"]
            score[1-k] += d["opponent_points"]
        if tuple(score) != expected_score:
            raise ValueError("SCORE_MISMATCH")
        workloads = {}
        for k, receipt in enumerate(receipts):
            ids = sorted(receipt.allocations)
            for i, stat in enumerate(("targets", "carries")):
                volume = pools[k][i+1]
                weights = [receipt.allocations[p][i] for p in ids]
                weights += [receipt.baseline_residual[i] + receipt.unallocated_removed[i]]
                if volume and not any(weights):
                    raise ValueError("NO_BASELINE_TEAM_POOL")
                # None preserves unattributed counts; they are not player opportunities.
                assignments = Counter(rng.choices(ids + [None], weights=weights, k=volume)) if volume else {}
                workloads[stat, k] = assignments
        teams_by_id = {p: k for k, t in enumerate(teams) for p in t.expected_ids}
        for tally, (player, stat, line) in zip(counts, offers):
            if tally is not None:
                x = workloads[stat, teams_by_id[player]].get(player, 0)
                tally[0 if x > line else 1 if x == line else 2] += 1
        n += 1
    if not n:
        raise ValueError("EMPTY_DRAW_BATCH")
    return {"status": "PAPER_0U_SEPARATE_D2_U1_SHADOW", "draws": n,
            "counts": [tuple(c) if c is not None else None for c in counts],
            "probabilities": [tuple(v / n for v in c) if c is not None else None for c in counts],
            "dispositions": ["RESEARCH_ONLY" if c is not None else "INACTIVE_HELD" for c in counts]}
