"""CBB first-half shadow: guards and signs that could be broken unnoticed (mutation check, Dec 26 2026).
Made-up teams and prices."""
import os
import sys
from statistics import NormalDist

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_c1h_shadow as S  # noqa: E402

FIT = {"s_m": .5, "s_t": .48, "sd_m": 8.0, "sd_t": 9.0, "sd_tt": 6.0}
IDS = dict(sport="CBB", away="Aces", home="Bees")


def fg(spread=-8.0, total=150.0, **kw):
    return [dict(IDS, period="FG", market="SPREAD", line=spread, **kw), dict(IDS, period="FG", market="TOTAL", line=total, **kw)]


def h1(market, line=None, a=-110, b=-110, **kw):
    return dict(IDS, period="1H", market=market, line=line, price_a=a, price_b=b, **kw)


def run(*rows, order="ok", anchors=None):
    return S.price([*(fg() if anchors is None else anchors), *rows], totals_order=lambda b: order, fit=FIT)


def why(*rows, **kw):
    out, skipped = run(*rows, **kw)
    assert out == []
    return [s["reason"].split(":")[0] for s in skipped]


def up(mu, sd, x):
    return 1 - NormalDist(mu, sd).cdf(x)


def test_every_market_against_hand_formulas():
    rows, skipped = run(h1("SPREAD", -4, -105, -115), h1("ML", None, -200, 170), h1("TOTAL", 71.5, -120, 100),
                        h1("TT_HOME", 38, 105, -125), h1("TT_AWAY", 33.5, -102, -118))
    assert skipped == []
    m, t = 4.0, 72.0                       # half of -(-8); .48 * 150
    want = [("SPREAD", up(m, 8, 4.5), up(m, 8, 3.5) - up(m, 8, 4.5), m), ("ML", up(m, 8, .5), up(m, 8, -.5) - up(m, 8, .5), m),
            ("TOTAL", up(t, 9, 71.5), 0, t), ("TT_HOME", up(38, 6, 38.5), up(38, 6, 37.5) - up(38, 6, 38.5), 38.0),
            ("TT_AWAY", up(34, 6, 33.5), 0, 34.0)]
    pay = lambda o: o / 100 if o > 0 else 100 / -o
    for r, (market, win, push, mu) in zip(rows, want):
        s = ("home", "away") if market in ("SPREAD", "ML") else ("over", "under")
        assert (r["market"], r["sides"]) == (market, s)
        assert (r["p_a"], r["p_push"], r["p_b"], r["mu"]) == pytest.approx((win, push, 1 - win - push, mu)), market
        a, b = r["price_" + s[0]], r["price_" + s[1]]
        assert r["ev_a"] == pytest.approx(win * pay(a) - (1 - win - push)) and r["ev_b"] == pytest.approx((1 - win - push) * pay(b) - win)
    assert rows[1]["tie_rule"] == S.TIE_RULE and rows[3]["price_over"] == 105


def test_board_order_swap_moves_both_total_prices_and_no_order_skips():
    r = run(h1("TOTAL", 71.5, -120, 100), order="swap")[0][0]
    assert (r["price_over"], r["price_under"]) == (100, -120)
    assert why(h1("TOTAL", 71.5), order=None) == ["TOTALS_ORDER_UNVERIFIED"]


@pytest.mark.parametrize("row,code", [
    (h1("SPREAD", -4, 50, -110), "PRICE_INVALID"), (h1("SPREAD", -4, -99, -110), "PRICE_INVALID"), (h1("SPREAD", -4, -110.5, -110), "PRICE_INVALID"),
    (h1("SPREAD", -4, float("inf"), -110), "PRICE_INVALID"), (h1("SPREAD", -4, "nan", -110), "PRICE_INVALID"), (h1("SPREAD", "x"), "PRICE_INVALID"),
    (h1("SPREAD", -4.25), "LINE_INVALID"), (h1("SPREAD", -40.5), "LINE_INVALID"), (h1("SPREAD", 40.5), "LINE_INVALID"),
    (h1("SPREAD", float("nan")), "LINE_INVALID"), (h1("SPREAD", float("inf")), "LINE_INVALID"),
    (h1("TOTAL", 29.5), "LINE_INVALID"), (h1("TOTAL", 120.5), "LINE_INVALID"), (h1("TT_HOME", 9.5), "LINE_INVALID"),
    (h1("TT_HOME", 65.5), "LINE_INVALID"), (h1("TT_AWAY", 9.5), "LINE_INVALID"), (h1("TT_AWAY", 65.5), "LINE_INVALID"),
    (h1("SPREAD", -4, -5001, 2000), "PRICE_IMPLAUSIBLE"), (h1("SPREAD", -4, 1100, -5100), "PRICE_IMPLAUSIBLE"),
    (h1("SPREAD", -4, -170, -170), "NOVIG_SUM_OUT_OF_RANGE"), (h1("SPREAD", -4, 105, 105), "NOVIG_SUM_OUT_OF_RANGE"),
    (h1("3WAY", -4), "NO_MODEL_C1H_SCOPE")])
def test_a_bad_quote_gives_one_reason_and_no_row(row, code):
    assert why(row) == [code]


def test_quotes_at_the_edges_are_priced():
    for row in (h1("SPREAD", -40), h1("SPREAD", 40, home="Cats"), h1("TOTAL", 30), h1("TOTAL", 120), h1("TT_HOME", 10), h1("TT_AWAY", 65),
                h1("SPREAD", -4, 100, -110), h1("SPREAD", -4, "\u2212110", "-110"), h1("ML", None, -5000, 2200), h1("SPREAD", -4, 100, 101)):
        rows, skipped = run(row, anchors=fg(row["line"] or -8.0 if row["market"] == "SPREAD" else -2.0) if row["home"] == "Bees" else
                            [dict(x, home="Cats") for x in fg(8.0)])
        assert (len(rows), skipped) == (1, []), row


def test_the_full_game_anchor_must_be_whole_single_and_finite():
    row = h1("ML", None, -200, 170)
    assert why(row, anchors=fg()[:1]) == why(row, anchors=fg()[1:]) == why(row, anchors=[]) == ["NO_FG_ANCHOR"]
    assert why(row, anchors=fg(float("nan"))) == why(row, anchors=fg("x")) == ["NO_FG_ANCHOR"]
    assert why(row, anchors=fg() + fg(-7.5)[:1]) == ["FG_ANCHOR_AMBIGUOUS"]
    assert why(row, anchors=[dict(x, sport="NBA") for x in fg()]) == why(row, anchors=[dict(x, period="2H") for x in fg()]) == ["NO_FG_ANCHOR"]
    assert len(run(row, anchors=fg() + [dict(x, sport="NBA", line=1.0) for x in fg()] + [dict(IDS, period="FG", market="ML", line=3)])[0]) == 1
    assert run(dict(row, sport="NBA"), dict(row, period="2H")) == ([], [])


def test_a_repeated_rung_is_refused_but_other_rungs_periods_and_sports_do_not_count():
    a = h1("TOTAL", 71.5)
    assert why(a, dict(a, price_a=-105)) == ["DUPLICATE_1H_RUNG"] * 2
    assert len(run(a, h1("TOTAL", 72.5), dict(a, period="2H"), dict(a, sport="NBA"))[0]) == 2
    ml = h1("ML", None, -200, 170)
    assert why(ml, dict(ml, line=5)) == ["DUPLICATE_1H_RUNG"] * 2


def test_games_are_told_apart_by_game_id_then_event_id_then_names():
    assert S._key({"game_id": "g1", "event_id": "e"}) == ("GAME", "g1")
    assert S._key({"dk_event_id": "d", "event_id": "e"}) == "d" and S._key({"event_id": "e"}) == "e"
    assert S._key({"away": " Aces", "home": "BEES "}) == ("aces", "bees")
    for ident in ({"game_id": "g"}, {"dk_event_id": "d"}, {"event_id": "e"}):
        assert len(run(h1("ML", None, -200, 170, **ident), anchors=fg(**ident))[0]) == 1
        other = {k: v + "2" for k, v in ident.items()}
        assert why(h1("ML", None, -200, 170, **ident), anchors=fg(**other)) == ["NO_FG_ANCHOR"]
    r = run(h1("ML", None, -200, 170, game_id="g", captured_utc="t"), anchors=fg(game_id="g"))[0][0]
    assert (r["game_id"], r["captured_utc"]) == ("g", "t")


CONFLICT = S.SIDE_CONFLICT.split(":")[0]


@pytest.mark.parametrize("spread,rows", [          # full game favours one team by 3 or more, the half the other
    (-3.0, [h1("SPREAD", 1.0)]), (3.0, [h1("SPREAD", -1.0)]), (-8.0, [h1("ML", None, 130, -150)]), (8.0, [h1("ML", None, -150, 130)]),
    (-8.0, [h1("TT_HOME", 34.5), h1("TT_AWAY", 35.5)]), (8.0, [h1("TT_HOME", 35.5), h1("TT_AWAY", 34.5)])])
def test_a_half_that_favours_the_other_side_is_refused(spread, rows):
    assert why(*rows, anchors=fg(spread)) == [CONFLICT] * len(rows)
    out, skipped = run(*rows, h1("TOTAL", 71.5), anchors=fg(spread))
    assert [r["market"] for r in out] == ["TOTAL"] and len(skipped) == len(rows)          # a total has no side
    assert len(run(*rows, anchors=fg(-spread))[0]) == len(rows)


@pytest.mark.parametrize("spread,rows", [
    (-2.5, [h1("SPREAD", 1.0)]), (-8.0, [h1("SPREAD", 0.5)]), (-8.0, [h1("SPREAD", 0)]), (-8.0, [h1("ML", None, -105, -115)]),
    (-8.0, [h1("TT_HOME", 35), h1("TT_AWAY", 35.5)]), (-8.0, [h1("TT_HOME", 35.5)]), (-8.0, [h1("TT_AWAY", 35.5)]), (0.0, [h1("SPREAD", 2.0)])])
def test_a_small_or_lone_difference_is_not_a_conflict(spread, rows):
    assert len(run(*rows, anchors=fg(spread))[0]) == len(rows)


def test_the_most_even_rung_speaks_and_unreadable_rungs_do_not():
    main, alt = h1("SPREAD", -4), h1("SPREAD", 4, -450, 340)
    for rows in ((main, alt), (alt, main)):
        assert len(run(*rows)[0]) == 2
    main, alt = h1("SPREAD", 4), h1("SPREAD", -4, 340, -450)
    for rows in ((main, alt), (alt, main)):
        assert why(*rows) == [CONFLICT] * 2
    assert why(h1("SPREAD", -4.25), h1("SPREAD", 4, -120, 100)) == [CONFLICT, CONFLICT]
    out, skipped = run(h1("SPREAD", 4.25), h1("SPREAD", -4, -120, 100))
    assert (len(out), [s["reason"] for s in skipped]) == (1, ["LINE_INVALID"])
    for noise in ({"sport": "NBA"}, {"period": "2H"}):
        assert len(run(h1("SPREAD", -4), dict(h1("SPREAD", 6), **noise))[0]) == 1
