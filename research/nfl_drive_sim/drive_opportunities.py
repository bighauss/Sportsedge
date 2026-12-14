"""Clock/score consistency check for a caller-verified shadow play tape.

No ingestion, roster inference or pricing. Rejected drives must not be silently
dropped to build a selected probability sample.
"""

from dataclasses import dataclass
from math import isfinite

from research.nfl_drive_sim.drive_sim import CATS


@dataclass(frozen=True)
class Event:
    elapsed: float
    attempts: int = 0
    targets: int = 0
    carries: int = 0
    offense_points: int = 0
    opponent_points: int = 0
    terminal: str | None = None


def replay(events, budget, expected_category, expected_score):
    """Count plays strictly before the budget, or reject mismatched outcomes."""
    if not isfinite(budget) or budget <= 0 or not events:
        raise ValueError("CLOCK_OR_EMPTY")
    previous = -1
    for event in events:
        if not isfinite(event.elapsed) or event.elapsed < 0 or event.elapsed < previous:
            raise ValueError("INVALID_CLOCK")
        previous = event.elapsed
        a, t, c = event.attempts, event.targets, event.carries
        if (any(type(v) is not int or v not in (0, 1) for v in (a, t, c))
                or t > a or a + c > 1
                or any(type(v) is not int or not 0 <= v <= 8
                       for v in (event.offense_points, event.opponent_points))):
            raise ValueError("INVALID_PLAY")
    if ([i for i, event in enumerate(events) if event.terminal is not None] != [len(events)-1]
            or events[-1].terminal not in CATS):
        raise ValueError("AMBIGUOUS_TERMINAL")
    if any(event.elapsed == budget for event in events):
        raise ValueError("AMBIGUOUS_BOUNDARY")
    prefix = [event for event in events if event.elapsed < budget]
    if events[-1].elapsed < budget:
        category = events[-1].terminal
    elif expected_category == "EOH":
        category = "EOH"
    else:
        raise ValueError("CLOCK_REMOVES_TERMINAL")
    score = (sum(event.offense_points for event in prefix),
             sum(event.opponent_points for event in prefix))
    if category != expected_category or score != expected_score:
        raise ValueError("OUTCOME_MISMATCH")
    return tuple(sum(getattr(event, field) for event in prefix)
                 for field in ("attempts", "targets", "carries"))


def replay_trace(trace, verified_tapes):
    """Return both team pools for a whole shadow draw; never partial pools."""
    if not trace:
        raise ValueError("MISSING_SHADOW_TRACE")
    counts = [[0, 0, 0], [0, 0, 0]]
    for drive in trace:
        key = drive["source"]
        if key is None or key not in verified_tapes:
            raise ValueError("MISSING_VERIFIED_PLAY_TAPE")
        team = drive["team_index"]
        if type(team) is not int or team not in (0, 1):
            raise ValueError("INVALID_TEAM_INDEX")
        values = replay(verified_tapes[key], drive["effective_elapsed"], drive["category"],
                        (drive["offense_points"], drive["opponent_points"]))
        for i, value in enumerate(values):
            counts[team][i] += value
    return tuple(map(tuple, counts))
