import pytest

from research.nfl_drive_sim import drive_opportunities as O


E = O.Event
TAPE = (E(0, attempts=1, targets=1), E(21, carries=1),
        E(29, carries=1, offense_points=7, terminal="TD"))


def test_complete_and_clipped_opportunities_follow_plays():
    assert O.replay(TAPE, 30, "TD", (7, 0)) == (1, 1, 2)
    assert O.replay(TAPE, 25, "EOH", (0, 0)) == (1, 1, 1)
    assert O.replay((E(5, terminal="PUNT"),), 2, "EOH", (0, 0)) == (0, 0, 0)


@pytest.mark.parametrize(("events", "budget", "category", "score", "code"), [
    (TAPE, 25, "TD", (7, 0), "CLOCK_REMOVES_TERMINAL"),
    ((E(1, terminal="FG"),), 20, "FG", (3, 0), "OUTCOME_MISMATCH"),
    (TAPE, 29, "TD", (7, 0), "AMBIGUOUS_BOUNDARY"),
    (TAPE[::-1], 30, "TD", (7, 0), "INVALID_CLOCK"),
    ((E(1, targets=1, terminal="EOH"),), 30, "EOH", (0, 0), "INVALID_PLAY"),
    ((E(1, carries=0.5, terminal="EOH"),), 30, "EOH", (0, 0), "INVALID_PLAY"),
    ((E(1, offense_points=-1, terminal="EOH"),), 30, "EOH", (0, 0), "INVALID_PLAY"),
    ((E(1),), 30, "EOH", (0, 0), "AMBIGUOUS_TERMINAL"),
])
def test_rejects_unsupported_clock_play_or_outcome(events, budget, category, score, code):
    with pytest.raises(ValueError, match=code):
        O.replay(events, budget, category, score)


def test_trace_bridge_holds_whole_draw_if_one_tape_is_missing():
    one = {"source": ("game", "A", 1), "team_index": 0, "category": "TD",
           "effective_elapsed": 30, "offense_points": 7, "opponent_points": 0}
    two = {**one, "source": ("game", "B", 2), "team_index": 1}
    with pytest.raises(ValueError, match="MISSING_VERIFIED_PLAY_TAPE"):
        O.replay_trace([one, two], {one["source"]: TAPE})
    assert O.replay_trace([one, two], {one["source"]: TAPE, two["source"]: TAPE}) == (
        (1, 1, 2), (1, 1, 2))
