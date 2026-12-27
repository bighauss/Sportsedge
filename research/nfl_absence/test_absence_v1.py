import pathlib, sys
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import absence_v1 as M

G = {"r1": "RB", "r2": "RB", "w1": "WR", "w2": "WR", "s1": "S", "s2": "S", "s3": "S", "q": None, "t": float("nan")}
PTS = {"A": 20., "B": 24.}
YARDS = {("g", "A"): {"r1": 50, "r2": 10, "w1": 30, "w2": 10}}
SNAPS = {("g", "A"): {"s1": 60, "s2": 60, "s3": 30, "o": 510}}


def run(outs, active, games=("g",), yards=YARDS):
    return M.adjust("A", "B", outs, active, G, list(games), yards, SNAPS, PTS)


def test_offence_lowers_own_team_only():
    d, rows, _ = run(["r1"], ["r2", "w1", "w2"])
    assert d == {"A": pytest.approx(-(.5 - .1) * 20), "B": 0} and rows[0]["replacement"] == "r2"


def test_defence_uses_added_snaps_and_raises_opponent():
    d, rows, _ = run(["s1"], ["s3"])
    assert rows[0]["share_out"] == pytest.approx(60 / 660)
    assert d == {"A": 0, "B": pytest.approx((60 - 30) / 660 * 24)}


def test_two_outs_sum_and_an_out_player_is_never_the_replacement():
    d, rows, _ = run(["r1", "r2"], ["r1", "r2", "w1"])
    assert all(r["replacement"] is None for r in rows) and d["A"] == pytest.approx(-(.5 + .1) * 20)


def test_literal_rule_can_be_negative_net_when_the_starter_is_the_replacement():
    assert run(["w2"], ["w1"])[0]["A"] == pytest.approx(.2 * 20)


def test_qb_and_line_are_logged_not_adjusted():
    d, rows, un = run(["q", "t"], ["r1"])
    assert not rows and un == ["q", "t"] and set(d.values()) == {0}


def test_window_is_last_eight_team_games():
    y = {("old", "A"): {"r1": 999}, **{(f"g{i}", "A"): {"r2": 1} for i in range(8)}}
    assert M.shares(["old"] + [f"g{i}" for i in range(8)], y, "A") == {"r2": 1}


def test_groups():
    assert [M.group("DB", "FS"), M.group("DB", "CB"), M.group("RB", "FB"), M.group("OL", "G"), M.group("QB", "QB")] == ["S", "DB", "FB", None, None]
