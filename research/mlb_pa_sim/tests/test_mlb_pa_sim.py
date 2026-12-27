"""Offline tests on synthetic fixtures only."""
import numpy as np
import pytest

from research.mlb_pa_sim import etl, fit, rates, sim
from research.mlb_pa_sim.etl import ABSENT, AO, BB, D2, GO, HBP, HR, K, S1, T3, apply_moves, pack
from research.mlb_pa_sim.usage import NF, Usage
from sportsedge.sim import Leg


def tables(dp=False, mid=None):
    """Fixed advancement: everyone moves up by the hit's bases; optional double play with a runner on first."""
    move = np.zeros((9, 8, 3, sim.Q), np.int16)
    rbi = np.zeros_like(move, np.int8)
    err = np.zeros_like(move, bool)
    for c in range(9):
        n = {S1: 1, D2: 2, T3: 3, HR: 4}.get(c, 0)
        for b in range(8):
            on = [i for i in (1, 2, 3) if b >> (i - 1) & 1]
            for o in range(3):
                d = {i: i for i in on}
                me = 0
                if n:
                    me, d = n, {i: min(i + n, 4) for i in on}
                elif c in (BB, HBP):
                    me = 1
                    if 1 in d:
                        d[1] = 2
                        if 2 in d:
                            d[2] = 3
                            if 3 in d:
                                d[3] = 4
                elif c == GO and dp and 1 in d and o < 2:
                    d[1] = 0
                move[c, b, o] = pack(me, *[d.get(i, ABSENT) for i in (1, 2, 3)])
                rbi[c, b, o] = sum(v == 4 for v in d.values()) + (me == 4)
    stay = np.zeros((8, 3, sim.Q), np.int16)
    for b in range(8):
        stay[b] = pack(ABSENT, *[i if b >> (i - 1) & 1 else ABSENT for i in (1, 2, 3)])
    if mid is not None:
        stay[mid[0]] = mid[1]
    k = len(sim.sp_x(0, 0, 0, 0, 1, 0, False, 0))
    r = len(sim.rp_x(0, 0, 1, 0, False, 0))
    s = len(sim.sub_x(0, 1, 0, False))
    never = lambda m: np.r_[-50.0, np.zeros(m - 1)]
    sp_new = never(k)
    sp_new[13] = 100.0                                   # always out from the seventh inning
    return sim.Tables(move=move, rbi=rbi, err=err, mid=stay, pitches=np.full((9, sim.Q), 4, np.int8), sp_new=sp_new,
                      sp_mid=never(k), rp_new=never(r), rp_mid=never(r), sub=never(s))


LG = np.array([.22, .08, .01, .145, .045, .004, .031, .22, .245])


def game(p=LG, away=None, gid="g1", **kw):
    t = np.tile(np.asarray(p, float) / np.sum(p), (2, 10, 5, 1))
    if away is not None:
        t[0] = np.asarray(away) / np.sum(away)
    return sim.GameInput(event_id=gid, asof_utc="2026-04-01T17:00:00Z", p=t, rel_w=np.ones((2, 2, 5)),
                         sp_pitches=np.array([90., 90.]), lineup=(tuple(f"a{i}" for i in range(9)),
                                                                  tuple(f"h{i}" for i in range(9))),
                         starters=("pa", "ph"), **kw)


def test_moves_round_trip():
    assert etl.unpack(pack(1, 2, 3, 4)) == (1, 2, 3, 4)
    assert apply_moves(pack(1, 2, 3, 4)) == (0b111, 0, 1)
    assert apply_moves(pack(0, 0, ABSENT, 3)) == (0b100, 2, 0)


def test_etl_follows_steal_then_single_and_extra_runner():
    pa = [dict(idx=0, inning=1, top=True, extra_runner=False, post_base=1),
          dict(idx=1, inning=1, top=True, extra_runner=False, post_base=1),
          dict(idx=2, inning=10, top=True, extra_runner=True, post_base=1)]
    runners = {0: [(7, None, 1, True)],
               1: [(7, 1, 2, False), (7, 2, 3, True), (7, 3, 4, True), (8, None, 1, True)],
               2: [(9, 2, 4, True), (5, None, 1, True)]}
    etl.game_moves(pa, runners)
    assert (pa[1]["base0"], pa[1]["base1"], pa[1]["runs"]) == (1, 2, 1)
    assert etl.unpack(pa[1]["move"]) == (1, ABSENT, 4, ABSENT)
    assert (pa[2]["base0"], pa[2]["runs"]) == (2, 1)


def test_outcome_classes():
    assert etl.outcome_class("field_out", "ground_ball") == GO
    assert etl.outcome_class("field_out", "popup") == AO
    assert etl.outcome_class("sac_bunt", None) == GO
    assert etl.outcome_class("caught_stealing_2b", None) == etl.NO_PA


def test_draws_reconcile_and_repeat_for_any_batch():
    T, g, h = tables(dp=True), game(), game(gid="g2", away=LG * [1, 1, 1, 1.2, 1, 1, 1.5, 1, 1])
    both = sim.simulate([g, h], T, n=400, seed=3)
    alone = sim.simulate([h], T, n=400, seed=3)
    d2, d1 = sim.joint_draws(h, both, 1, T), sim.joint_draws(h, alone, 0, T)
    assert d1.digest() == d2.digest()
    s = both["score"]
    assert (s[..., 0] != s[..., 1]).all()                        # no ties survive
    assert (both["bat"]["RUNS"].sum(-1) == s).all()
    assert (both["bat"]["TOTAL_BASES"] >= both["bat"]["HITS"]).all()
    assert (both["sp"]["PITCHER_OUTS"] <= 18).all()              # the fixture pulls every starter after six
    assert (both["per"]["1IN"] <= both["per"]["F5"]).all() and (both["per"]["F5"] <= s).all()
    d1.reconcile(("AWAY", "POINTS"), [(x, "RUNS") for x in g.lineup[0] + ("AWAY_SUBS",)])


def test_home_half_skipped_and_walkoff_margin():
    r = sim.simulate([game()], tables(), n=3000, seed=5)
    a, h = r["score"][0, :, 0].astype(int), r["score"][0, :, 1].astype(int)
    outs = r["sp"]["PITCHER_OUTS"][0]
    late = (r["innings"][0] > 9) & (h > a)
    # the away side always bats; walk-off margins never exceed four (a grand slam)
    assert late.any() and (h - a)[late].max() <= 4
    assert outs[:, 1].max() == 18


def test_no_offence_scores_nothing_before_extras():
    p = np.array([1., 0, 0, 0, 0, 0, 0, 0, 0])
    p2 = np.array([.6, 0, 0, .4, 0, 0, 0, 0, 0])
    r = sim.simulate([game(p, away=p2)], tables(), n=200, seed=1)
    assert (r["score"][0, :, 1] == 0).all() and (r["sp"]["PITCHER_K"][0, :, 0] == 18).all()
    assert (r["bat"]["HITS"][0, :, 1] == 0).all()


def test_auto_runner_is_unearned_and_off_in_postseason():
    from dataclasses import replace
    T = tables()
    T = replace(T, sp_new=np.r_[-50.0, np.zeros(len(T.sp_new) - 1)])           # starters go the distance
    on = sim.simulate([game()], T, n=2000, seed=2)
    off = sim.simulate([game(auto_runner=False)], T, n=2000, seed=2)
    late_on, late_off = on["innings"][0] > 9, off["innings"][0] > 9
    assert on["innings"][0][late_on].mean() < off["innings"][0][late_off].mean()
    unearned = on["score"][0].sum(1) - on["sp"]["PITCHER_ER"][0].sum(1)
    assert (unearned[late_on] >= 1).all() and (unearned[~late_on] == 0).all()
    assert (off["score"][0].sum(1) == off["sp"]["PITCHER_ER"][0].sum(1)).all()


def test_seven_inning_game():
    r = sim.simulate([game(reg_innings=7)], tables(), n=500, seed=2)
    assert r["innings"].min() == 7
    d = sim.joint_draws(game(reg_innings=7), r, 0, tables())
    assert 0 < d.price(Leg("ML", "HOME"))["p_win"] < 1
    assert d.price(Leg("ML", "HOME", period="REG"))["p_push"] > 0


def test_inputs_are_checked():
    g = game()
    bad = g.p.copy()
    bad[0, 0, 0, 0] += .1
    with pytest.raises(ValueError):
        sim.GameInput(**{**g.__dict__, "p": bad}).check()
    with pytest.raises(ValueError):
        sim.GameInput(**{**g.__dict__, "starters": ("x", "x")}).check()


def test_same_game_legs_are_correlated():
    T, g = tables(), game()
    d = sim.joint_draws(g, sim.simulate([g], T, n=4000, seed=9), 0, T)
    j = d.joint([Leg("OU", "OVER", 1.5, subject="h2", stat="TOTAL_BASES"), Leg("TEAM_TOTAL", "OVER", 4.5, subject="HOME")])
    assert j["p_all_win"] > j["p_independent"] * 1.1


def test_rates_use_only_the_past_and_shrink():
    R = rates.Rates({"bat": 3, "pit": 3}, league_tau=80)
    ids = {"bat": np.array([0, 1]), "pit": np.array([0, 0])}
    before = R.predict(np.zeros(2, int), ids)
    assert np.allclose(before[0], before[1]) and np.allclose(before.sum(1), 1)
    R.advance(10)
    many = {"bat": np.zeros(300, int), "pit": np.ones(300, int)}
    R.update(np.zeros(300, int), many, rates.onehot(np.zeros(300, int)))
    R.advance(11)
    after = R.predict(np.zeros(2, int), ids)
    assert after[0, K] > after[1, K] * 1.5 and after[0, K] < 1
    with pytest.raises(ValueError):
        R.advance(10)


def test_logit_and_quantiles():
    rng = np.random.default_rng(0)
    x = np.c_[np.ones(20000), rng.normal(size=20000)]
    y = rng.random(20000) < 1 / (1 + np.exp(-(x @ [-1, .7])))
    assert np.allclose(fit.logit(x, y), [-1, .7], atol=.06)
    q = fit._quantiles([5, 9], [3, 1])
    assert len(q) == sim.Q and abs((q == 9).mean() - .25) < .001


def test_usage_pool_rests_and_drops():
    class A:
        def __init__(self, pitcher, known, pitches, is_sp, team=1, cat=4, bf=4):
            self.__dict__.update(locals())
    u = Usage()
    u.update([A(11, 100, 20, False), A(12, 60, 20, False), A(13, 100, 95, True)])
    ids, X = u.pool(1, 101, starter=99)
    assert ids == [0, 11] and X.shape == (2, NF) and X[1, 1] == 1        # yesterday; 12 is stale, 13 is a starter
    assert u.usual_pitches(13) > u.usual_pitches(11)
    w = Usage.weights(X, np.zeros((5, NF)))
    assert w.shape == (2, 5) and np.allclose(w, 1)


def test_entry_situations():
    assert list(sim.entry_cat(np.array([5, 8, 8, 8, 9]), np.array([1, 2, 0, 7, 1]))) == [0, 1, 2, 3, 4]
