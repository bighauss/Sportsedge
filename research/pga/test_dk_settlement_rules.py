import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dk_settlement_rules import (  # noqa: E402
    Outcome as O, american_to_decimal, dead_heat_factor, event_status, settle_group_market, settle_make_cut,
    settle_matchup, settle_outright, settle_round_market, settle_round_matchup, settle_top_x, settle_withdrawn)


def test_top_x_nonqualifier_loses_and_dhr_on_stake():
    assert settle_top_x(inside_paid_places=False, tied_at_cutoff=3).outcome == O.LOST
    r = settle_top_x(inside_paid_places=True, tied_at_cutoff=3, paid_slots_left=1)
    assert r.outcome == O.DEAD_HEAT and r.stake_factor == Fraction(1, 3)
    assert abs(r.net_return(11.0) - (11.0 / 3 - 1)) < 1e-12        # 1/3 stake at full odds
    assert settle_top_x(inside_paid_places=True, tied_at_cutoff=2, paid_slots_left=2).outcome == O.WON
    assert settle_top_x(inside_paid_places=True, tied_at_cutoff=3, inc_ties=True).outcome == O.WON


def test_dhr_factor_bounded():
    with pytest.raises(ValueError):
        dead_heat_factor(tied=2, slots=3)
    with pytest.raises(ValueError):
        dead_heat_factor(tied=True, slots=1)


def test_outright_playoff_loser_loses():
    assert settle_outright(is_winner=False, playoff_held=True, tied_first=2).outcome == O.LOST
    assert settle_outright(is_winner=True, playoff_held=True, tied_first=2).outcome == O.WON
    assert settle_outright(is_winner=True, playoff_held=False, tied_first=2).outcome == O.RULE_GAP


def test_withdrawal_and_determined_outcome_preserved():
    assert settle_withdrawn(took_a_stroke=False).outcome == O.VOID
    assert settle_withdrawn(took_a_stroke=True).outcome == O.LOST
    assert settle_withdrawn(took_a_stroke=True, determined=O.LOST).outcome == O.LOST
    assert settle_round_market(par_changed_after_bet=True, determined=O.LOST).outcome == O.LOST
    with pytest.raises(ValueError):
        settle_withdrawn(took_a_stroke=True, determined=O.PUSH)


def test_matchups():
    kw = dict(a_started=True, b_started=True)
    assert settle_matchup(**kw, a_rounds=3, b_rounds=2, a_score=220, b_score=139).outcome == O.WON
    assert settle_matchup(**kw, a_rounds=4, b_rounds=4, a_score=275, b_score=278).outcome == O.WON
    assert settle_matchup(**kw, a_rounds=4, b_rounds=4, a_score=276, b_score=276).outcome == O.PUSH
    assert settle_matchup(**kw, a_rounds=4, b_rounds=4, a_score=276, b_score=276, tie_offered=True).outcome == O.LOST
    assert settle_matchup(a_started=True, b_started=False, a_rounds=1, b_rounds=0, a_score=70, b_score=None).outcome == O.VOID
    assert settle_matchup(**kw, a_rounds=2, b_rounds=2, a_score=145, b_score=None).outcome == O.RULE_GAP
    with pytest.raises(ValueError):
        settle_matchup(**kw, a_rounds=2, b_rounds=2, a_score=float("nan"), b_score=140)
    with pytest.raises(ValueError):
        settle_matchup(**kw, a_rounds=-1, b_rounds=2, a_score=1, b_score=1)
    assert settle_round_matchup(a_finished_round=True, b_finished_round=True, a_score=69, b_score=69).outcome == O.PUSH


def test_cut_event_and_group():
    assert settle_make_cut(started=True, made_cut=False).outcome == O.LOST
    assert settle_make_cut(started=False, made_cut=False).outcome == O.VOID
    assert settle_make_cut(started=True, made_cut=True).outcome == O.WON
    assert event_status(holes_completed=27, official_result=False) == "VOID"
    assert event_status(holes_completed=54, official_result=True) == "STANDS"
    assert event_status(holes_completed=45, official_result=False) == "RULE_GAP"
    assert settle_group_market(all_started=False, any_official_result=True).outcome == O.VOID


def test_odds_and_rule_gap_has_no_return():
    assert american_to_decimal(150) == 2.5 and american_to_decimal(-200) == 1.5
    with pytest.raises(ValueError):
        american_to_decimal(50)
    with pytest.raises(ValueError):
        settle_outright(is_winner=True, playoff_held=False, tied_first=2).net_return(5.0)


def test_top_x_counts_validated_on_every_path():
    """Hostile: a zero/negative/bool tie count used to settle WON on the Inc.-ties and LOST paths."""
    for kw in ({"tied_at_cutoff": 0, "inc_ties": True}, {"tied_at_cutoff": -3, "inc_ties": True},
               {"tied_at_cutoff": True}, {"paid_slots_left": 0}, {"tied_at_cutoff": 1.0}):
        for inside in (True, False):
            with pytest.raises(ValueError):
                settle_top_x(inside_paid_places=inside, **kw)


def test_yes_no_facts_must_be_real_booleans():
    """Regression: a text flag such as "False" (a CSV cell) is truthy, so a golfer who missed the cut,
    finished outside the places or did not win settled WON."""
    from research.pga import dk_settlement_rules as R
    ok = {
        R.settle_top_x: dict(inside_paid_places=True, inc_ties=False),
        R.settle_outright: dict(is_winner=True, playoff_held=False),
        R.settle_withdrawn: dict(took_a_stroke=True),
        R.settle_matchup: dict(a_started=True, b_started=True, tie_offered=False),
        R.settle_round_matchup: dict(a_finished_round=True, b_finished_round=True, tie_offered=False),
        R.settle_make_cut: dict(started=True, made_cut=True),
        R.event_status: dict(official_result=True),
        R.settle_round_market: dict(par_changed_after_bet=True),
        R.settle_group_market: dict(all_started=True, any_official_result=True),
    }
    other = {R.settle_matchup: dict(a_rounds=4, b_rounds=4, a_score=280, b_score=281),
             R.settle_round_matchup: dict(a_score=70, b_score=71), R.event_status: dict(holes_completed=72)}
    for fn, flags in ok.items():
        fn(**flags, **other.get(fn, {}))
        for name in flags:
            for bad in ("False", "0", "no", 0, 1, None, float("nan")):
                with pytest.raises(ValueError):
                    fn(**{**flags, name: bad}, **other.get(fn, {}))


def test_outright_needs_at_least_one_leader():
    """Regression: tied_first=0 (nobody led) with is_winner=True settled WON."""
    for playoff in (True, False):
        with pytest.raises(ValueError):
            settle_outright(is_winner=True, playoff_held=playoff, tied_first=0)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 1.0, 0.5, -110, True, "3.5", None])
def test_a_return_needs_real_decimal_odds(bad):
    """Regression: American -110 passed as decimal odds paid a winner -111 units, and NaN paid NaN."""
    for s in (settle_outright(is_winner=True, playoff_held=True), settle_outright(is_winner=False, playoff_held=True),
              settle_top_x(inside_paid_places=True, tied_at_cutoff=3)):
        with pytest.raises(ValueError, match="ODDS_INVALID"):
            s.net_return(bad)
