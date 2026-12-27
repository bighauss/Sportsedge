import numpy as np
import pytest

from sportsedge.sim import JointDraws, Leg, NoModel
from sportsedge.sim.evaluate import holm, score_binary, score_numeric


def draws(n=4, **kw):
    a = dict(sport="NFL", event_id="g", n=n, seed=1, model_version="t", asof_utc="2026-12-26T00:00:00Z",
             inputs_sha256="0" * 64)
    a.update(kw)
    return JointDraws(**a)


def game():
    d = draws()
    d.add("HOME", "POINTS", [24, 20, 17, 21]).add("AWAY", "POINTS", [21, 20, 20, 10])
    d.add("p1", "REC_YDS", [50, 60, 70, 10]).add("p1", "RUSH_YDS", [0, 5, 5, 0])
    return d


def test_moneyline_spread_total_and_pushes():
    d = game()
    assert d.price(Leg("ML", "HOME"))["p_win"] == .5 and d.price(Leg("ML", "HOME"))["p_push"] == .25
    r = d.price(Leg("SPREAD", "HOME", -3))
    assert (r["p_win"], r["p_push"], r["p_loss"]) == (.25, .25, .5)
    o, u = d.price(Leg("TOTAL", "OVER", 40)), d.price(Leg("TOTAL", "UNDER", 40))
    assert o["p_win"] == u["p_loss"] and o["p_push"] == u["p_push"] == .25


def test_opposite_spread_sides_mirror():
    d = game()
    a, b = d.grade(Leg("SPREAD", "HOME", -2.5)), d.grade(Leg("SPREAD", "AWAY", 2.5))
    assert (a == -b).all()


def test_combo_stats_sum_inside_the_same_draw():
    d = game()
    leg = Leg("OU", "OVER", 64.5, subject="p1", stat=("REC_YDS", "RUSH_YDS"))
    assert list(d.grade(leg)) == [-1, 1, 1, -1]


def test_joint_uses_shared_draws_not_a_product():
    d = game()
    r = d.joint([Leg("ML", "AWAY"), Leg("OU", "OVER", 65.5, subject="p1", stat="REC_YDS")])
    assert r["p_all_win"] == .25 and r["p_independent"] == .0625 and r["p_any_push"] == .25


def test_missing_quantity_is_no_model_and_bad_input_is_refused():
    d = game()
    with pytest.raises(NoModel):
        d.price(Leg("OU", "OVER", 1.5, subject="p2", stat="SACKS"))
    with pytest.raises(NoModel):
        d.price(Leg("ML", "HOME", period="1H"))
    with pytest.raises(ValueError):
        d.add("HOME", "POINTS", [1, 2, 3, 4])
    with pytest.raises(ValueError):
        d.add("p3", "REC_YDS", [1, 2, 3])
    with pytest.raises(ValueError):
        d.add("p3", "REC_YDS", [1.5, 2, 3, 4])
    with pytest.raises(ValueError):
        d.price(Leg("TOTAL", "OVER", float("nan")))


def test_digest_is_reproducible_and_callers_cannot_edit_columns():
    a, b = game(), game()
    assert a.digest() == b.digest()
    b.add("p9", "SACKS", [0, 0, 0, 1])
    assert a.digest() != b.digest()
    before = a.digest()
    a.col("HOME", "POINTS")[0] = 5
    assert a.digest() == before


def test_reconcile():
    d = game().add("HOME", "REC_YDS", [50, 60, 70, 10])
    assert d.reconcile(("HOME", "REC_YDS"), [("p1", "REC_YDS")])
    with pytest.raises(ValueError):
        d.reconcile(("HOME", "REC_YDS"), [("p1", "REC_YDS"), ("p1", "RUSH_YDS")])


def test_constant_column_correlation_is_nan():
    d = game().add("p1", "SACKS", [0, 0, 0, 0])
    c = d.correlation([("p1", "REC_YDS"), ("p1", "RUSH_YDS"), ("p1", "SACKS")])
    assert np.isclose(c[0, 0], 1) and np.isnan(c[0, 2])


def test_scoring_is_blocked_by_game():
    rows = [{"p": .6, "won": i % 2 == 0, "p_dk": .5, "dec": 1.91, "g": i // 4} for i in range(40)]
    s = score_binary(rows, block="g", reps=200)
    assert s["vs_dk"]["log_loss_diff"]["blocks"] == 10 and s["flat_stake"]["n"] == 40
    m = score_numeric([{"pred": 3, "actual": 5, "dk": 4, "g": i} for i in range(6)], block="g", reps=100)
    assert m["mae"] == 2 and m["vs_dk"]["diff"]["mean"] == 1 and m["bias"] == -2
    assert score_binary([], block="g")["state"] == "NO_DATA"


def test_holm():
    assert holm([.01, .04, .03]) == pytest.approx([.03, .06, .06])
