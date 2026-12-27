"""Price golf markets from GolfDraws under the repo's DraftKings rules module. PAPER / 0u, no odds used.

Every draw is reduced to the few facts a rule needs (rounds played, tie size, places left, ...). Each
distinct combination is settled once by research/pga/dk_settlement_rules.py and mapped back to its
draws, so a simulated result cannot settle differently from a real one. A combination the rules module
calls RULE_GAP is never guessed: its share of draws is reported and it is left out of the price.

`share` is the expected fraction of the stake settled at full odds (1 for a win, 1/3 for a three-way
dead heat on one place). `p_no_action` is voids plus pushes. Fair decimal odds solve share * odds = P(action), so with no voids and no dead
heats `fair_prob` is the plain win probability.
"""
from __future__ import annotations

import math

import numpy as np

from research.pga import dk_settlement_rules as dk
from research.pga_hole_sim.engine import COMPLETED, NOT_STARTED, UNOFFICIAL
from sportsedge.sim.draws import STATUS, NoModel, fair_american

O = dk.Outcome
NO_ACTION, GAP = -1.0, -2.0     # codes beside a stake share in [0, 1]


def _code(s):
    if s.outcome == O.WON:
        return 1.0
    if s.outcome == O.DEAD_HEAT:
        return float(s.stake_factor)
    if s.outcome == O.LOST:
        return 0.0
    return GAP if s.outcome == O.RULE_GAP else NO_ACTION


def _settle(facts, rule):
    """Apply a scalar rule to each distinct row of integer facts."""
    m = np.stack([np.asarray(f, dtype=np.int64) for f in facts], 1)
    u, inv = np.unique(m, axis=0, return_inverse=True)
    return np.array([_code(rule(*map(int, row))) for row in u])[inv.reshape(-1)]


def _result(draws, code, market, **info):
    act = code >= 0
    p_act, share = float(act.mean()), float(np.where(act, code, 0).mean())
    fair = share / p_act if p_act > 0 else None
    se = float(np.std(code[act]) / math.sqrt(act.sum())) if act.any() else None
    return {"status": STATUS, "stake_u": 0, "market": market, **info, "n": draws.n,
            "p_full_win": float((code == 1).mean()), "p_dead_heat": float(((code > 0) & (code < 1)).mean()),
            "p_no_action": float((code == NO_ACTION).mean()), "p_rule_gap": float((code == GAP).mean()),
            "share": share, "fair_prob": fair, "mc_se": se, "fair_american": fair_american(fair)}


def expected_net(result, decimal_odds):
    """Expected profit per unit staked at a price, rule-gap draws left out."""
    if isinstance(decimal_odds, bool) or not isinstance(decimal_odds, (int, float)) \
            or not math.isfinite(decimal_odds) or decimal_odds <= 1:
        raise ValueError("ODDS_INVALID")
    known = 1 - result["p_rule_gap"]
    if known <= 0:
        raise ValueError("RULE_GAP_HAS_NO_RETURN")
    return (result["share"] * decimal_odds - (known - result["p_no_action"])) / known


def _not_started(rule):
    """Never teed off settles as void before any market rule is read."""
    return lambda started, *rest: rule(*rest) if started else dk.settle_withdrawn(took_a_stroke=False)


# -- finishing position ------------------------------------------------------------------------------
def winner_codes(d, pid):
    return _settle((d.col(pid, "STARTED"), d.col(pid, "WIN"), d.col(pid, "PLAYOFF")),
                   _not_started(lambda win, po: dk.settle_outright(is_winner=bool(win), playoff_held=bool(po))))


def top_k_codes(d, pid, k, *, inc_ties=False):
    if type(k) is not int or k < 1:
        raise ValueError("INVALID_TOP_K")
    fin, ties = d.col(pid, "FINISH"), d.col(pid, "FINISH_TIES")
    inside = (fin <= k) & (fin < UNOFFICIAL)
    split = inside & (fin + ties - 1 > k)               # the tie runs past the last paid place
    tied, slots = np.where(split, ties, 1), np.where(split, k - fin + 1, 1)
    return _settle((d.col(pid, "STARTED"), inside, tied, slots), _not_started(
        lambda i, t, s: dk.settle_top_x(inside_paid_places=bool(i), tied_at_cutoff=t, paid_slots_left=s,
                                        inc_ties=inc_ties)))


def price_winner(d, pid):
    return _result(d, winner_codes(d, pid), "WINNER", player_id=pid)


def price_top_k(d, pid, k, *, inc_ties=False):
    return _result(d, top_k_codes(d, pid, k, inc_ties=inc_ties),
                   f"TOP_{k}" + ("_INC_TIES" if inc_ties else ""), player_id=pid)


def cut_codes(d, pid, side="YES"):
    """YES = makes the cut. NO after a mid-round withdrawal is not decided by the rules module: RULE_GAP."""
    if side not in ("YES", "NO"):
        raise ValueError("INVALID_SIDE")
    if not d.has_cut:
        raise NoModel("NO_MODEL:EVENT_HAS_NO_CUT")

    def rule(started, made, wd):
        s = dk.settle_make_cut(started=bool(started), made_cut=bool(made))
        if side == "YES" or s.outcome == O.VOID:
            return s
        if wd and not made:
            return dk.Settlement(O.RULE_GAP, reason="withdrew before the cut: NO side wording not verified")
        return dk.Settlement(O.LOST if s.outcome == O.WON else O.WON, reason="opposite of YES")

    states = np.stack([d.col(pid, "ROUND_STATE", f"R{r + 1}") for r in range(d.rounds)])
    wd = ((states != COMPLETED) & (states != NOT_STARTED)).any(0)
    return _settle((d.col(pid, "STARTED"), d.col(pid, "MADE_CUT"), wd), rule)


def price_cut(d, pid, side="YES"):
    return _result(d, cut_codes(d, pid, side), "MAKE_CUT", player_id=pid, side=side)


# -- matchups and groups -----------------------------------------------------------------------------
def matchup_codes(d, a, b, *, tie_offered=False):
    """72-hole matchup on golfer a: more completed rounds first, then fewer strokes; playoff ignored."""
    if a == b:
        raise ValueError("SAME_PLAYER")
    return _settle((d.col(a, "STARTED"), d.col(b, "STARTED"), d.col(a, "ROUNDS"), d.col(b, "ROUNDS"),
                    np.sign(d.col(a, "STROKES") - d.col(b, "STROKES"))),
                   lambda sa, sb, ra, rb, diff: dk.settle_matchup(
                       a_started=bool(sa), b_started=bool(sb), a_rounds=ra, b_rounds=rb,
                       a_score=diff, b_score=0, tie_offered=tie_offered))


def round_matchup_codes(d, a, b, rnd, *, tie_offered=False):
    if a == b:
        raise ValueError("SAME_PLAYER")
    done = [d.col(p, "ROUND_STATE", rnd) == COMPLETED for p in (a, b)]
    diff = np.where(done[0] & done[1], np.sign(d.col(a, "STROKES", rnd) - d.col(b, "STROKES", rnd)), 0)
    return _settle((*done, diff), lambda fa, fb, s: dk.settle_round_matchup(
        a_finished_round=bool(fa), b_finished_round=bool(fb), a_score=s, b_score=0, tie_offered=tie_offered))


def price_matchup(d, a, b, *, tie_offered=False):
    return _result(d, matchup_codes(d, a, b, tie_offered=tie_offered), "TOURNAMENT_MATCHUP", player_id=a, versus=b)


def price_round_matchup(d, a, b, rnd, *, tie_offered=False):
    return _result(d, round_matchup_codes(d, a, b, rnd, tie_offered=tie_offered), "ROUND_MATCHUP",
                   player_id=a, versus=b, period=rnd)


def three_ball_codes(d, pid, others, rnd):
    """Lowest round score of the three, dead heat inside the group. An unfinished round is RULE_GAP."""
    group = (pid, *others)
    if len(set(group)) != 3:
        raise ValueError("THREE_DIFFERENT_PLAYERS_REQUIRED")
    state = np.stack([d.col(p, "ROUND_STATE", rnd) for p in group])
    s = np.stack([d.col(p, "STROKES", rnd) for p in group])
    low = s == s.min(0)

    def rule(started, finished, lowest, tied):
        if not started:
            return dk.settle_group_market(all_started=False, any_official_result=True)
        if not finished:
            return dk.Settlement(O.RULE_GAP, reason="a golfer did not complete the round")
        return dk.settle_top_x(inside_paid_places=bool(lowest), tied_at_cutoff=tied if lowest else 1)

    return _settle(((state != NOT_STARTED).all(0), (state == COMPLETED).all(0), low[0], low.sum(0)), rule)


def price_three_ball(d, pid, others, rnd):
    return _result(d, three_ball_codes(d, pid, others, rnd), "THREE_BALL", player_id=pid,
                   versus=tuple(others), period=rnd)


def first_round_leader_codes(d, pid):
    """Lowest completed first round, dead heat among ties."""
    if not hasattr(d, "_r1_low"):
        s = np.stack([np.where(d.col(p, "ROUND_STATE", "R1") == COMPLETED, d.col(p, "STROKES", "R1"), 999)
                      for p in d.player_ids])
        low = s.min(0)
        d._r1_low = (low, (s == low).sum(0))
    low, tied = d._r1_low
    lead = (d.col(pid, "ROUND_STATE", "R1") == COMPLETED) & (d.col(pid, "STROKES", "R1") == low)
    return _settle((d.col(pid, "STARTED"), lead, np.where(lead, tied, 1)), _not_started(
        lambda i, t: dk.settle_top_x(inside_paid_places=bool(i), tied_at_cutoff=t)))


def price_first_round_leader(d, pid):
    return _result(d, first_round_leader_codes(d, pid), "FIRST_ROUND_LEADER", player_id=pid)


# -- round numbers -----------------------------------------------------------------------------------
def round_ou_codes(d, pid, stat, rnd, side, line):
    """Over/under on a completed round's STROKES or counts. A round never started is void; one started
    and not finished is RULE_GAP. Whole-number lines push. stat may be a tuple to add counts, e.g.
    ("BIRDIES", "EAGLES") for a birdies-or-better market."""
    if side not in ("OVER", "UNDER") or isinstance(line, bool) or not isinstance(line, (int, float)) \
            or not math.isfinite(line):
        raise ValueError("INVALID_LINE_OR_SIDE")
    state = d.col(pid, "ROUND_STATE", rnd)
    v = np.sign(d.col(pid, stat, rnd) - line).astype(int) * (1 if side == "OVER" else -1)

    def rule(st, s):
        if st == NOT_STARTED:
            return dk.settle_withdrawn(took_a_stroke=False)
        if st != COMPLETED:
            return dk.Settlement(O.RULE_GAP, reason="round started, not completed")
        return dk.Settlement(O.WON if s > 0 else O.LOST if s < 0 else O.PUSH, reason="score against line")

    return _settle((state, v), rule)


def price_round_ou(d, pid, stat, rnd, side, line):
    return _result(d, round_ou_codes(d, pid, stat, rnd, side, line), "ROUND_OU", player_id=pid, stat=stat,
                   period=rnd, side=side, line=float(line))


# -- board settler -----------------------------------------------------------------------------------
TOP_K = {f"top_{k}": k for k in (5, 10, 20, 30, 40)}
COUNT_MARKETS = {"round_strokes": "STROKES", "birdies": "BIRDIES", "bogeys": "BOGEYS",       # exactly one under / over
                 "birdies_or_better": ("BIRDIES", "EAGLES"), "bogeys_or_worse": ("BOGEYS", "DOUBLES")}
ROUNDS = ("R1", "R2", "R3", "R4")


class _Sides:
    """Two (stake share, stake returned) pairs; a side is settled only when it is read, so a side the rules
    do not decide cannot block the other one and is refused only if the board quotes it."""

    def __init__(self, sides, max_rule_gap):
        self._sides, self._max = sides, max_rule_gap

    def __len__(self):
        return 2

    def __getitem__(self, i):
        make = self._sides[i]
        if make is None:
            raise NoModel("NO_MODEL:NO_SIDE_NOT_COVERED_BY_RULES")
        code = make()
        gap = float((code == GAP).mean())
        if gap > self._max:
            raise NoModel(f"NO_MODEL:RULE_GAP_IN_{gap:.4f}_OF_DRAWS")
        return np.where(code > 0, code, 0.0), code < 0


def board_settler(draws, market, period, line, player, opponents, *, max_rule_gap=0.0):
    """price_board(..., settlers={"PGA": board_settler}): every golf market through the rules module.

    An unfinished round is never read as a score. A row is refused when the rules leave more than
    `max_rule_gap` of its draws undecided; a caller who allows some (functools.partial) gets those draws as
    stake returned. The NO side exists for make_cut only (NO = misses the cut); on outright, top-k,
    first-round-leader and three-ball rows it is refused, because the rules do not cover it.
    """
    if player is None:
        raise NoModel("NO_MODEL:PLAYER_NOT_RESOLVED")
    pid, others = str(player), [str(x) for x in opponents]
    if not hasattr(draws, "player_ids") or {pid, *others} - set(draws.player_ids):
        raise NoModel("NO_MODEL:GOLFER_NOT_IN_SIMULATED_FIELD")
    sides = None
    if market == "matchup" and len(others) == 1:
        b = others[0]
        f = matchup_codes if period == "FG" else lambda d, x, y: round_matchup_codes(d, x, y, period)
        sides = (lambda: f(draws, pid, b), lambda: f(draws, b, pid))
    elif market == "three_ball" and len(others) == 2 and period in ROUNDS:
        sides = (lambda: three_ball_codes(draws, pid, others, period), None)
    elif market == "first_round_leader" and period in ("FG", "R1"):
        sides = (lambda: first_round_leader_codes(draws, pid), None)
    elif period == "FG" and market == "outright":
        sides = (lambda: winner_codes(draws, pid), None)
    elif period == "FG" and market in TOP_K:
        sides = (lambda: top_k_codes(draws, pid, TOP_K[market]), None)
    elif period == "FG" and market == "make_cut":
        sides = tuple(lambda s=s: cut_codes(draws, pid, s) for s in ("YES", "NO"))
    elif market.removesuffix("_at_least") in COUNT_MARKETS and period in ROUNDS:
        stat = COUNT_MARKETS[market.removesuffix("_at_least")]
        at = float(line) - .5 if market.endswith("_at_least") else float(line)      # "n or more" is over n - 0.5
        sides = tuple(lambda s=s: round_ou_codes(draws, pid, stat, period, s, at) for s in ("OVER", "UNDER"))
    if sides is None:
        raise NoModel(f"NO_MODEL:GOLF_MARKET:{market}|{period}")
    return _Sides(sides, max_rule_gap)
