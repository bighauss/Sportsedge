import numpy as np
import pytest

from sportsedge.sim import JointDraws, Leg
from sportsedge.sim.price_board import NoPrice
from sportsedge.sim.risk import Position, combo_position, drawdown_paths, portfolio, position


def draws(ev, n=20_000, seed=1):
    r = np.random.default_rng(seed)
    d = JointDraws(sport="NFL", event_id=ev, n=n, seed=1, model_version="t", asof_utc="2026-01-01T00:00:00Z", inputs_sha256="0" * 64)
    base = r.normal(0, 7, n)
    home, away = (np.maximum(0, np.rint(22 + base + r.normal(0, 7, n))) for _ in range(2))
    return d.add("HOME", "POINTS", home).add("AWAY", "POINTS", away)


def row(ev, market, line, **kw):
    return {"sport": "NFL", "home": "H", "away": "A", "dk_event_id": ev, "market": market, "line": line, "price_a": "-110",
            "price_b": "-110", "period": "FG", **kw}


def test_same_game_overlap_is_measured_and_events_are_independent_even_on_one_seed():
    a, b = draws("a"), draws("b")                       # same seed on purpose
    over = [position(d, row(e, "TOTAL", 43.5), "OVER") for e, d in (("a", a), ("b", b))]
    two = portfolio(over)
    assert two["sd"] == pytest.approx(two["sd_if_independent"], rel=.02)
    assert two["independent_bet_equivalent"] == pytest.approx(2, rel=.04)
    same = portfolio([over[0], position(a, row("a", "TT_HOME", 21.5), "OVER"), position(a, row("a", "TOTAL", 43.5), "UNDER")])
    assert same["exposure"]["group"] == {"a:total": 3.0} and same["cap_flags"] == ["EVENT_CAP:a:3>2"]
    dup = portfolio([over[0], over[0]])
    assert dup["sd"] == pytest.approx(2 * over[0].profit.std(), rel=.02) and dup["independent_bet_equivalent"] == pytest.approx(1, rel=.03)


def test_tail_matches_a_known_binomial():
    even = np.array([1.0, -1.0])
    ps = [Position(f"e{i}", f"g{i}", "", 1.0, even) for i in range(4)]
    r = portfolio(ps, n=200_000, level=1 / 16)
    assert r["p_loss"] == pytest.approx(5 / 16, abs=.01) and r["value_at_risk"] == 4 and r["expected_shortfall"] == 4
    assert r["sd"] == pytest.approx(2, rel=.01) and sum(r["variance_share"].values()) == pytest.approx(1)
    assert r["approved_stake_u"] == 0 and r["expected_if_market_right"] is None


def test_theme_worst_is_worse_than_independent():
    even = np.array([1.0, -1.0])
    r = portfolio([Position(f"e{i}", f"g{i}", "", 1.0, even, theme="wind") for i in range(4)], level=.4)
    worst = r["theme_worst"]["wind"]["expected_shortfall"]
    assert worst == pytest.approx(4) and worst > r["expected_shortfall"]
    assert "THEME_CAP:wind:4>3" in r["cap_flags"]


def test_market_measure_combo_and_gates():
    a = draws("a")
    p = position(a, row("a", "SPREAD", -2.5), "HOME", units=2)
    assert p.ev_if_market_right == pytest.approx(2 * (.5 * 1.90909 - 1), abs=1e-4) and p.profit.min() == -2
    c = combo_position(a, (Leg("ML", "HOME"), Leg("TOTAL", "OVER", 43.5)), 260, event="a", rule="LOSE")
    want = a.joint((Leg("ML", "HOME"), Leg("TOTAL", "OVER", 43.5)))["p_all_win"] * 3.6 - 1
    assert c.profit.mean() == pytest.approx(want)
    with pytest.raises(NoPrice):
        position(a, row("a", "ML", "", price_a="-400", price_b="+320"), "HOME")      # owner price scope still applies
    with pytest.raises(ValueError):
        position(a, row("a", "SPREAD", -2.5), "HOME", units=0)
    assert portfolio([])["state"] == "NO_POSITIONS"


def test_drawdown_paths_known_answer():
    lose = Position("e", "g", "", 1.0, np.array([-1.0]))
    assert drawdown_paths([[lose]] * 5, seasons=10)["median"] == 5
    fair = Position("e", "g", "", 1.0, np.array([1.0, -1.0]))
    r = drawdown_paths([[fair]] * 100, seasons=20_000)
    # expected range of the running maximum of a 100-step walk: median drawdown about 1.2 x sqrt(100)
    assert 10 <= r["median"] <= 14 and r["p_final_loss"] == pytest.approx(.46, abs=.02)
