"""Synthetic, offline. Nothing here is real golf data."""
from fractions import Fraction

import numpy as np
import pytest

from research.pga import dk_settlement_rules as dk
from research.pga_hole_sim import pricing as px
from research.pga_hole_sim.engine import (ASSUMED_BASE, REL, Cut, Event, GolfDraws, Golfer, _moments, _rank,
                                          hole_thresholds, simulate_arrays, simulate_event, standard_course)
from sportsedge.sim import Leg, NoModel

ASOF = "2026-12-26T00:00:00Z"


def event(**kw):
    a = dict(event_id="syn", holes=standard_course(over_par=0.0), cuts=(Cut(2, 20),))
    a.update(kw)
    return Event(**a)


def field(n=40, **kw):
    a = dict(round_sd=2.8)
    a.update(kw)
    return [Golfer(f"p{i:02d}", skill=(n / 2 - i) / 20, **a) for i in range(n)]


# -- engine ----------------------------------------------------------------------------------------
def test_hole_thresholds_hit_the_requested_difficulty():
    holes = ((3, .3), (4, -.1), (5, -.4)) * 6
    t = hole_thresholds(holes)
    for h in (0, 1, 2):
        assert _moments(t[h:h + 1], 0.0, 1.0)[0] == pytest.approx(holes[h][1], abs=1e-6)
    assert all(abs(sum(s) - 1) < 1e-9 for s in ASSUMED_BASE.values())


def test_round_mean_and_sd_match_the_inputs():
    g = [Golfer("a", 1.5, 2.5), Golfer("b", -2.0, 3.1), Golfer("c", 0.0, 2.8)]
    s = simulate_arrays(event(cuts=(), extra_sd=.6, holes=standard_course(over_par=1.0)), g, 20_000, 1)["strokes"]
    assert s.mean((0, 1)) == pytest.approx([72 + 1 - 1.5, 72 + 1 + 2.0, 73], abs=.04)
    assert s.reshape(-1, 3).std(0) == pytest.approx([2.5, 3.1, 2.8], abs=.04)


def test_scores_equal_the_sum_of_their_hole_outcomes():
    d = simulate_event(event(), field(), n=400, seed=2, asof_utc=ASOF)
    for p in d.player_ids[:5]:
        done = d.col(p, "ROUND_STATE", "R1") == 2
        s = d.col(p, "STROKES", "R1")
        low = 72 - 2 * d.col(p, "EAGLES", "R1") - d.col(p, "BIRDIES", "R1") + d.col(p, "BOGEYS", "R1")
        extra = s - low - 2 * d.col(p, "DOUBLES", "R1")
        assert (extra[done] >= 0).all() and (extra[done] <= 2 * d.col(p, "DOUBLES", "R1")[done]).all()
        for stat in ("STROKES", "BIRDIES", "BOGEYS"):
            assert d.reconcile((p, stat), [(p, stat, f"R{r}") for r in (1, 2, 3, 4)])


def test_correlation_sources():
    g = [Golfer(f"p{i}", 0.0, 2.8, wave=(i % 2,) * 4) for i in range(4)]
    s = simulate_arrays(event(cuts=(), common_sd=1.0, wave_sd=1.0, week_sd=1.0), g, 20_000, 3)["strokes"].astype(float)
    c = lambda a, b: np.cov(a, b)[0, 1]
    assert c(s[0, :, 0], s[0, :, 2]) == pytest.approx(2.0, abs=.2)      # same wave: common + wave
    assert c(s[0, :, 0], s[0, :, 1]) == pytest.approx(1.0, abs=.2)      # other wave: common only
    assert c(s[0, :, 0], s[3, :, 0]) == pytest.approx(1.0, abs=.2)      # same golfer, other round: week
    assert c(s[0, :, 0], s[3, :, 1]) == pytest.approx(0.0, abs=.2)


def test_wave_and_round_shifts_move_only_their_golfers():
    g = [Golfer("a", 0., 2.8, wave=(0, 1, 0, 0)), Golfer("b", 0., 2.8, wave=(1, 0, 0, 0))]
    m = simulate_arrays(event(cuts=(), wave_shift=(1.5, 1.5, 0, 0), shift=(0, 0, 2, 0)), g, 20_000, 4)["strokes"].mean(1)
    assert m - 72 == pytest.approx(np.array([[0, 1.5], [1.5, 0], [2, 2], [0, 0]]), abs=.08)


def test_cut_keeps_top_and_ties_and_stops_the_rest():
    a = simulate_arrays(event(), field(), 1000, 5)
    two = a["strokes"][:2].sum(0)
    line = np.sort(two, 1)[:, 19]
    assert (a["made_cut"] == (two <= line[:, None])).all()
    assert (a["state"][2] == np.where(a["made_cut"], 2, 0)).all()
    assert (a["finish"][a["made_cut"] == 0] > 1000).all() and (a["finish"][a["made_cut"] == 1] < 1000).all()


def test_within_lead_rule_and_second_cut():
    a = simulate_arrays(event(cuts=(Cut(2, 5, within=10), Cut(3, 10))), field(), 1000, 5)
    two = a["strokes"][:2].sum(0)
    line = np.maximum(np.sort(two, 1)[:, 4], two.min(1) + 10)
    assert (a["made_cut"] == (two <= line[:, None])).all()
    assert (a["state"][3] <= a["state"][2]).all() and (a["state"][3].sum(1) < a["state"][2].sum(1)).any()


def test_no_cut_event_and_cut_rule_is_mandatory():
    d = simulate_event(event(cuts=()), field(), n=200, seed=1, asof_utc=ASOF, count_players=[])
    assert all((d.col(p, "ROUNDS") == 4).all() for p in d.player_ids)
    with pytest.raises(NoModel):
        px.price_cut(d, "p00")
    with pytest.raises(TypeError):
        Event("e", standard_course())
    for bad in (None, (Cut(4, 65),), (Cut(2, 0),), (Cut(2, 5), Cut(2, 5))):
        with pytest.raises(ValueError):
            simulate_arrays(event(cuts=bad), field(), 10, 1)


def test_finish_positions_ties_and_one_winner():
    a = simulate_arrays(event(), field(), 1500, 6)
    tot = a["strokes"].sum(0)
    assert (a["win"].sum(1) == 1).all() and a["playoff"].any()
    for i in range(1500):
        m = a["made_cut"][i] == 1
        t, f, k = tot[i][m], a["finish"][i][m], a["ties"][i][m]
        rank = np.array([(t < x).sum() + 1 for x in t])
        size = np.array([(t == x).sum() for x in t])
        if (t == t.min()).sum() == 1:
            assert (f == rank).all() and (k == size).all()
        else:                                           # one playoff winner, the losers share 2nd
            lead = t == t.min()
            assert sorted(f[lead]) == [1] + [2] * (lead.sum() - 1) and (k[lead & (f == 2)] == lead.sum() - 1).all()
            assert (f[~lead] == rank[~lead]).all()
            assert (a["playoff"][i][m] == lead).all()


def test_playoff_favours_the_better_golfer_and_never_adds_strokes():
    g = [Golfer("a", 3.0, 2.8), Golfer("b", 0.0, 2.8)]
    a = simulate_arrays(event(cuts=()), g, 60_000, 7)
    po = a["playoff"][:, 0] == 1
    assert (a["strokes"].sum(0)[po, 0] == a["strokes"].sum(0)[po, 1]).all()
    assert .51 < a["win"][po, 0].mean() < .75


def test_withdrawals():
    g = field(p_no_start=.1, p_wd_round=.05)
    d = simulate_event(event(), g, n=2000, seed=8, asof_utc=ASOF, count_players=[])
    st = np.concatenate([d.col(p, "STARTED") for p in d.player_ids])
    r1 = np.concatenate([d.col(p, "ROUND_STATE", "R1") for p in d.player_ids])
    fin = np.concatenate([d.col(p, "FINISH") for p in d.player_ids])
    assert 1 - st.mean() == pytest.approx(.1, abs=.01)
    assert (r1 == 1).mean() == pytest.approx(.045, abs=.005) and (r1[st == 0] == 0).all()
    assert (fin[r1 < 2] > 1000).all()
    assert px.price_winner(d, "p00")["p_no_action"] == pytest.approx(.1, abs=.02)


def test_deterministic_and_input_order_free():
    g = field()
    a = simulate_event(event(), g, n=600, seed=9, asof_utc=ASOF)
    b = simulate_event(event(), g[::-1], n=600, seed=9, asof_utc=ASOF)
    assert a.digest() == b.digest() and a.inputs_sha256 == b.inputs_sha256
    assert a.digest() != simulate_event(event(), g, n=600, seed=10, asof_utc=ASOF).digest()


def test_equal_golfers_get_equal_prices_whatever_their_id():
    """The frozen engine gives a boundary tie to the alphabetically first id; this one must not."""
    d = simulate_event(event(), [Golfer(f"p{i:02d}", 0., 2.8) for i in range(40)], n=20_000, seed=11,
                       asof_utc=ASOF, count_players=[])
    s = np.array([px.price_top_k(d, p, 10)["share"] for p in d.player_ids])
    assert s.sum() == pytest.approx(10) and abs(s[:20].mean() - s[20:].mean()) < .004 and np.ptp(s) < .02


def test_bad_inputs_fail_closed():
    ok = field()
    for g in (ok[:1], ok + ok[:1], [*ok, Golfer("z", float("nan"), 2.8)], [*ok, Golfer("z", 0., 2.8, wave=(0, 2, 0, 0))],
              [*ok, Golfer("z", 0., 9.0)], [*ok, Golfer(" ", 0., 2.8)]):
        with pytest.raises(ValueError):
            simulate_arrays(event(), g, 10, 1)
    for kw in ({"holes": standard_course()[:17]}, {"common_sd": -1}, {"rounds": 5}, {"extra_sd": 3.0}):
        with pytest.raises(ValueError):
            simulate_arrays(event(**kw), ok, 10, 1)
    with pytest.raises(ValueError):
        simulate_arrays(event(), ok, 0, 1)


# -- settlement ------------------------------------------------------------------------------------
def hand(rows, *, rounds=2, cut=False, r1_state=None):
    """GolfDraws from {player: [(r1, r2), ...]} with ranks worked out here, not by the engine.
    None for a round means not played."""
    ids = sorted(rows)
    n = len(rows[ids[0]])
    d = GolfDraws(sport="PGA", event_id="h", n=n, seed=1, model_version="hand", asof_utc=ASOF, inputs_sha256="0" * 64)
    d.rounds, d.has_cut, d.player_ids = rounds, cut, tuple(ids)
    for p in ids:
        s = [[x or 0 for x in row] for row in rows[p]]
        nr = [sum(x is not None for x in row) for row in rows[p]]
        fin, tie = [], []
        for i in range(n):
            tot = {q: sum(rows[q][i]) for q in ids if None not in rows[q][i]}
            if p in tot:
                fin.append(1 + sum(v < tot[p] for v in tot.values()))
                tie.append(sum(v == tot[p] for v in tot.values()))
            else:
                fin.append(1050), tie.append(1)
        for r in range(rounds):
            d.add(p, "STROKES", [x[r] for x in s], f"R{r + 1}")
            d.add(p, "ROUND_STATE", [2 if row[r] is not None else 0 for row in rows[p]], f"R{r + 1}")
        d.add(p, "STROKES", [sum(x) for x in s]).add(p, "ROUNDS", nr).add(p, "STARTED", [int(k > 0) for k in nr])
        d.add(p, "FINISH", fin).add(p, "FINISH_TIES", tie)
    return d


def test_top_k_dead_heat_on_hand_built_ties():
    # draw 0: a 140, b/c/d 142, e 150 -> three share 2nd; top 3 leaves two places for three golfers
    # draw 1: no ties
    d = hand({"a": [(70, 70), (70, 70)], "b": [(71, 71), (71, 70)], "c": [(70, 72), (71, 71)],
              "d": [(72, 70), (75, 75)], "e": [(75, 75), (72, 72)]})
    assert list(px.top_k_codes(d, "b", 3)) == [pytest.approx(2 / 3), 1]
    assert list(px.top_k_codes(d, "b", 2)) == [pytest.approx(1 / 3), 1]
    assert list(px.top_k_codes(d, "d", 4)) == [1, 0]
    assert list(px.top_k_codes(d, "b", 3, inc_ties=True)) == [1, 1]
    assert list(px.top_k_codes(d, "e", 4)) == [0, 1]
    want = dk.settle_top_x(inside_paid_places=True, tied_at_cutoff=3, paid_slots_left=2)
    assert want.stake_factor == Fraction(2, 3)
    r = px.price_top_k(d, "b", 3)
    assert px.expected_net(r, 4.0) == pytest.approx((want.net_return(4.0) + 3.0) / 2)
    assert r["share"] == pytest.approx(5 / 6) and r["p_dead_heat"] == .5


def test_matchups_on_hand_built_scores():
    d = hand({"a": [(70, 70), (70, 70), (70, None), (70, 70), (None, None)],
              "b": [(71, 70), (70, 70), (75, 75), (69, None), (70, 70)]})
    # lower score wins; equal score pushes; fewer rounds loses; more rounds wins; a no-show voids
    assert list(px.matchup_codes(d, "a", "b")) == [1, px.NO_ACTION, 0, 1, px.NO_ACTION]
    assert list(px.matchup_codes(d, "a", "b", tie_offered=True)) == [1, 0, 0, 1, px.NO_ACTION]
    assert list(px.round_matchup_codes(d, "a", "b", "R1")) == [1, px.NO_ACTION, 1, 0, px.GAP]
    r = px.price_matchup(d, "a", "b")
    assert r["fair_prob"] == pytest.approx(2 / 3) and px.expected_net(r, 1.5) == pytest.approx(0.0)


def test_three_ball_first_round_leader_and_round_totals():
    d = hand({"a": [(68, 70), (68, 70), (68, 70), (70, 70)], "b": [(70, 70), (68, 70), (68, 70), (69, 70)],
              "c": [(71, 70), (72, 70), (68, 70), (None, None)], "d": [(67, 70), (68, 70), (72, 70), (75, 70)]})
    assert list(px.three_ball_codes(d, "a", ("b", "c"), "R1")) == [1, .5, pytest.approx(1 / 3), px.NO_ACTION]
    assert list(px.first_round_leader_codes(d, "a")) == [0, pytest.approx(1 / 3), pytest.approx(1 / 3), 0]
    assert list(px.first_round_leader_codes(d, "c")) == [0, 0, pytest.approx(1 / 3), px.NO_ACTION]
    assert list(px.round_ou_codes(d, "a", "STROKES", "R1", "UNDER", 68.5)) == [1, 1, 1, 0]
    assert list(px.round_ou_codes(d, "a", "STROKES", "R1", "OVER", 68)) == [px.NO_ACTION] * 3 + [1]
    assert list(px.round_ou_codes(d, "c", "STROKES", "R1", "UNDER", 71.5)) == [1, 0, 1, px.NO_ACTION]


def _brute(d, code):
    """One draw at a time through the scalar rules module."""
    return [code(i) for i in range(d.n)]


def test_simulated_draws_settle_exactly_as_the_rules_module():
    g = field(30, p_no_start=.05, p_wd_round=.04)
    d = simulate_event(event(cuts=(Cut(2, 12),)), g, n=600, seed=12, asof_utc=ASOF)
    c = {(p, s): d.col(p, s) for p in d.player_ids for s in ("STARTED", "FINISH", "ROUNDS", "STROKES", "MADE_CUT")}
    code = lambda s: {dk.Outcome.WON: 1., dk.Outcome.LOST: 0., dk.Outcome.RULE_GAP: px.GAP}.get(
        s.outcome, px.NO_ACTION) if s.outcome != dk.Outcome.DEAD_HEAT else float(s.stake_factor)
    for p in ("p00", "p07", "p25"):
        for k in (1, 5, 10):
            def top(i):
                if not c[p, "STARTED"][i]:
                    return code(dk.settle_withdrawn(took_a_stroke=False))
                f = c[p, "FINISH"][i]
                inside = bool(f <= k)
                tied = sum(int(c[q, "FINISH"][i] == f) for q in d.player_ids) if inside else 1
                return code(dk.settle_top_x(inside_paid_places=inside, tied_at_cutoff=tied,
                                            paid_slots_left=min(tied, k - int(f) + 1) if inside else 1))
            assert list(px.top_k_codes(d, p, k)) == pytest.approx(_brute(d, top))
        cut = lambda i: code(dk.settle_make_cut(started=bool(c[p, "STARTED"][i]), made_cut=bool(c[p, "MADE_CUT"][i])))
        assert list(px.cut_codes(d, p)) == _brute(d, cut)
        match = lambda i: code(dk.settle_matchup(
            a_started=bool(c[p, "STARTED"][i]), b_started=bool(c["p10", "STARTED"][i]),
            a_rounds=int(c[p, "ROUNDS"][i]), b_rounds=int(c["p10", "ROUNDS"][i]),
            a_score=int(c[p, "STROKES"][i]), b_score=int(c["p10", "STROKES"][i])))
        assert list(px.matchup_codes(d, p, "p10")) == _brute(d, match)


def test_books_balance():
    d = simulate_event(event(), field(), n=1500, seed=13, asof_utc=ASOF)
    ids = d.player_ids
    for k in (1, 5, 10, 20):
        assert sum(px.price_top_k(d, p, k)["share"] for p in ids) == pytest.approx(k)
    assert sum(px.price_winner(d, p)["share"] for p in ids) == pytest.approx(1)
    assert sum(px.price_first_round_leader(d, p)["share"] for p in ids) == pytest.approx(1)
    trio = ids[:3]
    assert sum(px.price_three_ball(d, p, [q for q in trio if q != p], "R1")["share"] for p in trio) == pytest.approx(1)
    a, b = px.price_matchup(d, "p00", "p05"), px.price_matchup(d, "p05", "p00")
    assert a["share"] + b["share"] + a["p_no_action"] == pytest.approx(1)
    y, n = px.price_cut(d, "p05"), px.price_cut(d, "p05", "NO")
    assert y["share"] + n["share"] == pytest.approx(1)
    o, u = (px.price_round_ou(d, "p05", "BIRDIES", "R1", s, 3) for s in ("OVER", "UNDER"))
    assert o["share"] + u["share"] + o["p_no_action"] == pytest.approx(1) and o["p_no_action"] > .1


def test_miss_cut_after_a_withdrawal_is_a_rule_gap_not_a_guess():
    d = simulate_event(event(), field(p_wd_round=.2), n=800, seed=14, asof_utc=ASOF, count_players=[])
    assert px.price_cut(d, "p05", "NO")["p_rule_gap"] > .1 and px.price_cut(d, "p05")["p_rule_gap"] == 0


def test_unplayed_rounds_never_win_an_under_through_the_shared_contract():
    d = simulate_event(event(), field(), n=800, seed=15, asof_utc=ASOF)
    played = d.col("p39", "ROUND_STATE", "R3") == 2
    g = d.grade(Leg("OU", "UNDER", 90.5, "R3", "p39", "STROKES"))
    assert 0 < played.sum() < 800 and (g[~played] == 0).all() and (g[played] == 1).all()
    assert (d.grade(Leg("OU", "UNDER", 400.5, "FG", "p39", "STROKES"))[~played] == 0).all()
    j = d.joint([Leg("AT_MOST", "YES", 10, subject="p00", stat="FINISH"),
                 Leg("AT_LEAST", "YES", 1, subject="p00", stat="MADE_CUT")])
    assert j["p_all_win"] > j["p_independent"]


def test_rank_helper():
    r, t = _rank(np.array([[5, 3, 3, 9], [1, 1, 1, 1]]))
    assert r.tolist() == [[3, 1, 1, 4], [1, 1, 1, 1]] and t.tolist() == [[1, 2, 2, 1], [4, 4, 4, 4]]
    assert len(REL) == 7
