import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d2_board as B  # noqa: E402
import drive_sim as D  # noqa: E402


def sim(h, a):  # per-quarter points + OT slot
    return {"pts": [h + [0], a + [0]]}


SIMS = [sim([7, 7, 3, 7], [3, 3, 7, 0])] * 3 + [sim([0, 3, 0, 7], [7, 7, 7, 7])]  # home +11 x3, home -18 x1


def row(**k):
    base = {"home": "KC", "away": "LV", "period": "FG", "side": "home", "line": "", "price_a": "-110", "price_b": "-110"}
    base.update(k)
    return base


def run(rows, f=lambda h, a: SIMS):
    return B.price_board(rows, f)


def test_spread_and_ev():
    (p,), s = run([row(market="spread", line="-10.5")])
    assert s == [] and p["p_a"] == 0.75 and p["p_b"] == 0.25 and p["market_a"] == 0.5
    assert abs(p["ev_a"] - (0.75 * (100 / 110) - 0.25)) < 1e-3


def test_moneyline_away_side():
    (p,), _ = run([row(market="moneyline", side="away")])
    assert p["p_a"] == 0.25 and p["p_push"] == 0


def test_total_whole_line_push():
    (p,), _ = run([row(market="total", line="37")])  # home win sims total 37
    assert p["p_push"] == 0.75 and p["p_a"] == 0.25


def test_period_team_total():
    (p,), _ = run([row(market="team_total", period="1H", line="13.5")])
    assert p["p_a"] == 0.75


def test_unsupported_and_bad_price_and_nodata():
    def nod(h, a):
        raise D.NoData("NO_DATA: x")
    _, s = run([row(market="exact_score"), row(market="spread", line="-3", price_a="50")])
    assert [x["reason"][:8] for x in s] == ["NO_MODEL", "PRICE_IN"]
    p, s = run([row(market="spread", line="-3")], nod)
    assert p == [] and s[0]["reason"] == "NO_DATA: x"


def test_sims_cached_per_game():
    calls = []
    run([row(market="spread", line="-3"), row(market="total", line="40")], lambda h, a: calls.append(1) or SIMS)
    assert len(calls) == 1


def test_q4_includes_ot_per_dk_rule():
    o = {"pts": [[0, 0, 0, 7, 3], [0, 0, 0, 7, 0]]}
    assert D.period_points(o, 0, "Q4") == 10
    assert D.period_points(o, 0, "Q4", ot_in_2h=False) == 7


def test_bad_board_rows_skip_without_contaminating_valid_rows():
    cases = [
        (row(market="spread", line="-3", price_a="nan"), "PRICE_INVALID"),
        (row(market="spread", line="-3", price_b="inf"), "PRICE_INVALID"),
        (row(market="spread", line="-3", price_a="+110.5"), "PRICE_INVALID"),
        (row(market="spread", line="nan"), "LINE_INVALID"),
        (row(market="total", line="inf"), "LINE_INVALID"),
        (row(market="spread", line=""), "LINE_INVALID"),
        (row(market="moneyline", side=""), "SIDE_INVALID"),
        (row(market="team_total", line="20.5", side="game"), "SIDE_INVALID"),
    ]
    for bad, reason in cases:
        priced, skipped = run([bad, row(market="moneyline")])
        assert len(priced) == 1 and len(skipped) == 1, bad
        assert skipped[0]["reason"] == reason, bad
