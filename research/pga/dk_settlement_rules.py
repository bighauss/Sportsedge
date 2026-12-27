"""DraftKings golf settlement rules, fail-closed. Research only; PAPER / 0u.

Drafted by Mistral from DK's public Golf Sport Rules and General Betting Rules (Dead Heat Reduction,
Settlement, Voided Bets), cross-read against the DK Massachusetts House Rules filing (Oct 7 2026,
massgaming.com). It was repaired after ChatGPT's independent review: non-qualifiers lose, a playoff
loser loses, the DHR factor is bounded and applies to the stake, event eligibility is kept apart from
the selection outcome, and malformed input is rejected.

Every function returns a Settlement. A rule the public wording does not decide is RULE_GAP, never a
guess. Live DK page text has not been verified from this environment (host not allowed).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction


class Outcome(str, Enum):
    WON = "WON"
    LOST = "LOST"
    PUSH = "PUSH"            # stake returned
    VOID = "VOID"            # leg treated as not placed
    DEAD_HEAT = "DEAD_HEAT"  # stake_factor of the stake is settled at full odds, the rest lost
    RULE_GAP = "RULE_GAP"    # public rules do not decide this; needs an owner ruling


@dataclass(frozen=True)
class Settlement:
    outcome: Outcome
    stake_factor: Fraction | None = None   # DEAD_HEAT only
    reason: str = ""

    def net_return(self, decimal_odds: float) -> float:
        """Profit per unit stake (a loss is -1)."""
        if isinstance(decimal_odds, bool) or not isinstance(decimal_odds, (int, float)) \
                or not math.isfinite(decimal_odds) or decimal_odds <= 1:
            raise ValueError("ODDS_INVALID")
        if self.outcome == Outcome.WON:
            return decimal_odds - 1
        if self.outcome == Outcome.DEAD_HEAT:
            return float(self.stake_factor) * decimal_odds - 1
        if self.outcome == Outcome.LOST:
            return -1.0
        if self.outcome in (Outcome.PUSH, Outcome.VOID):
            return 0.0
        raise ValueError("RULE_GAP_HAS_NO_RETURN")


def american_to_decimal(odds: int) -> float:
    if isinstance(odds, bool) or not isinstance(odds, int) or -100 < odds < 100:
        raise ValueError("ODDS_INVALID")
    return 1 + (odds / 100 if odds > 0 else 100 / -odds)


def _count(x, name):
    if isinstance(x, bool) or not isinstance(x, int) or x < 0:
        raise ValueError(f"{name}_INVALID")
    return x


def _flags(**facts):
    """A yes/no fact must be a real bool: text like "False" is truthy and would settle WON."""
    for name, x in facts.items():
        if not isinstance(x, bool):
            raise ValueError(f"{name.upper()}_INVALID")


def _score(x, name):
    if x is None:
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError(f"{name}_INVALID")
    return x


def _determined(outcome):
    if outcome not in (Outcome.WON, Outcome.LOST):
        raise ValueError("DETERMINED_OUTCOME_MUST_BE_WON_OR_LOST")
    return Settlement(outcome, reason="Unconditionally Determined before the event changed: stands")


def dead_heat_factor(*, tied: int, slots: int) -> Fraction:
    """Share of the stake settled at full odds when `tied` golfers share `slots` paid places."""
    tied, slots = _count(tied, "TIED"), _count(slots, "SLOTS")
    if tied < 1 or slots < 1 or slots > tied:
        raise ValueError("TIED_OR_SLOTS_INVALID")
    return Fraction(slots, tied)


def settle_top_x(*, inside_paid_places: bool, tied_at_cutoff: int = 1, paid_slots_left: int = 1,
                 inc_ties: bool = False) -> Settlement:
    """Top-5/10/20 on a golfer. tied_at_cutoff = golfers sharing the last paid position;
    paid_slots_left = paid places left for that group."""
    _flags(inside_paid_places=inside_paid_places, inc_ties=inc_ties)
    if _count(tied_at_cutoff, "TIED") < 1 or _count(paid_slots_left, "SLOTS") < 1:
        raise ValueError("TIED_OR_SLOTS_INVALID")      # checked on every path, not only the dead-heat one
    if not inside_paid_places:
        return Settlement(Outcome.LOST, reason="finished outside the paid places")
    if inc_ties or tied_at_cutoff == 1:
        return Settlement(Outcome.WON, reason="(Inc. ties) market or no tie at the cutoff")
    f = dead_heat_factor(tied=tied_at_cutoff, slots=paid_slots_left)
    if f == 1:
        return Settlement(Outcome.WON, reason="tie fits inside the paid places")
    return Settlement(Outcome.DEAD_HEAT, f, "Dead Heat Reduction at the cutoff")


def settle_outright(*, is_winner: bool, playoff_held: bool, tied_first: int = 1) -> Settlement:
    """Outright winner on a golfer. A playoff decides the winner; losers of the playoff lose."""
    _flags(is_winner=is_winner, playoff_held=playoff_held)
    if _count(tied_first, "TIED_FIRST") < 1:
        raise ValueError("TIED_FIRST_INVALID")
    if playoff_held or tied_first <= 1:
        return Settlement(Outcome.WON if is_winner else Outcome.LOST,
                          reason="playoff (or single leader) decides the winner")
    if not is_winner:
        return Settlement(Outcome.LOST, reason="not among those tied first")
    return Settlement(Outcome.RULE_GAP,
                      reason="tied first with no playoff (e.g. shortened event): DHR wording not verified")


def settle_withdrawn(*, took_a_stroke: bool, determined: Outcome | None = None) -> Settlement:
    _flags(took_a_stroke=took_a_stroke)
    if determined is not None:
        return _determined(determined)
    if not took_a_stroke:
        return Settlement(Outcome.VOID, reason="never teed off: void")
    return Settlement(Outcome.LOST, reason="teed off then WD/DQ: lost")


def settle_matchup(*, a_started: bool, b_started: bool, a_rounds: int, b_rounds: int,
                   a_score: float | None, b_score: float | None, tie_offered: bool = False) -> Settlement:
    """Tournament matchup, bet on golfer A."""
    _flags(a_started=a_started, b_started=b_started, tie_offered=tie_offered)
    a_rounds, b_rounds = _count(a_rounds, "A_ROUNDS"), _count(b_rounds, "B_ROUNDS")
    a_score, b_score = _score(a_score, "A_SCORE"), _score(b_score, "B_SCORE")
    if not (a_started and b_started):
        return Settlement(Outcome.VOID, reason="both golfers must tee off")
    if a_rounds != b_rounds:
        return Settlement(Outcome.WON if a_rounds > b_rounds else Outcome.LOST,
                          reason="more completed rounds ranks ahead")
    if a_score is None or b_score is None:
        return Settlement(Outcome.RULE_GAP, reason="equal rounds but a score is missing")
    if a_score != b_score:
        return Settlement(Outcome.WON if a_score < b_score else Outcome.LOST, reason="lower score wins")
    if tie_offered:
        return Settlement(Outcome.LOST, reason="tie was a separate selection; golfer A did not win")
    return Settlement(Outcome.PUSH, reason="equal rounds and score, no tie option: push")


def settle_round_matchup(*, a_finished_round: bool, b_finished_round: bool, a_score: float | None,
                         b_score: float | None, tie_offered: bool = False) -> Settlement:
    """Single-round matchup on golfer A; playoff holes never count."""
    _flags(a_finished_round=a_finished_round, b_finished_round=b_finished_round, tie_offered=tie_offered)
    a_score, b_score = _score(a_score, "A_SCORE"), _score(b_score, "B_SCORE")
    if not (a_finished_round and b_finished_round):
        return Settlement(Outcome.RULE_GAP, reason="a golfer did not complete the round: wording not verified")
    if a_score is None or b_score is None:
        return Settlement(Outcome.RULE_GAP, reason="missing round score")
    if a_score != b_score:
        return Settlement(Outcome.WON if a_score < b_score else Outcome.LOST, reason="lower round score wins")
    return Settlement(Outcome.LOST if tie_offered else Outcome.PUSH, reason="equal round scores")


def settle_make_cut(*, started: bool, made_cut: bool) -> Settlement:
    """Make-the-cut YES on a golfer. A later WD does not undo a made cut."""
    _flags(started=started, made_cut=made_cut)
    if not started:
        return Settlement(Outcome.VOID, reason="never teed off: void")
    return Settlement(Outcome.WON if made_cut else Outcome.LOST, reason="cut decides")


def event_status(*, holes_completed: int, official_result: bool) -> str:
    """Whether tournament bets stand at all: STANDS, VOID or RULE_GAP. It never says who won."""
    _flags(official_result=official_result)
    holes_completed = _count(holes_completed, "HOLES")
    if holes_completed < 36:
        return "VOID"
    return "STANDS" if official_result else "RULE_GAP"


def settle_round_market(*, par_changed_after_bet: bool, determined: Outcome | None = None) -> Settlement:
    _flags(par_changed_after_bet=par_changed_after_bet)
    if determined is not None:
        return _determined(determined)
    if par_changed_after_bet:
        return Settlement(Outcome.VOID, reason="par changed after the bet: void")
    return Settlement(Outcome.RULE_GAP, reason="caller must supply the result")


def settle_group_market(*, all_started: bool, any_official_result: bool) -> Settlement:
    _flags(all_started=all_started, any_official_result=any_official_result)
    if not all_started:
        return Settlement(Outcome.VOID, reason="a listed selection did not tee off")
    if not any_official_result:
        return Settlement(Outcome.VOID, reason="no listed selection received an official result")
    return Settlement(Outcome.RULE_GAP, reason="grade with per-selection results (DHR inside the group)")
