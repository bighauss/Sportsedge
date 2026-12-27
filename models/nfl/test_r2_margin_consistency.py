"""One win event, one probability: spread and moneyline must agree (#687 spec 8122006732)."""
import pytest
from models.nfl import runit_nfl as R

L = R.L


def priced(margin, spread, total=44.0):
    g = dict(away="AAA", home="BBB", spread=spread, sp_a=-110, sp_h=-110, total=total, o=-110, u=-110, ml_a=100, ml_h=-120,
             h1_spread=spread, h1_a=-110, h1_h=-110, h1_total=21.5, h1_o=-110, h1_u=-110, h1_ml_a=100, h1_ml_h=-120)
    proj = ((total - margin) / 2, (total + margin) / 2)
    rows = R.reprice_r2(L.game_rows(g, proj), {"AAA@BBB": g}, {"AAA@BBB": proj})
    return {(r["market"], "BBB" if r["selection"].startswith("BBB") else "AAA"): r for r in rows if "Total" not in r["market"]}


MARGINS = [m / 4 for m in range(-80, 81, 3)]


@pytest.mark.parametrize("spread_mkt,ml_mkt", [("Spread", "Moneyline"), ("1H Spread", "1H ML")])
def test_same_win_event_has_one_probability(spread_mkt, ml_mkt):
    for m in MARGINS:
        for line, team, other in ((-0.5, "BBB", "AAA"), (0.5, "AAA", "BBB")):
            p = priced(m, line)
            sp, ml, dog = p[spread_mkt, team], p[ml_mkt, team], p[ml_mkt, other]
            assert sp["model_p"] == pytest.approx(ml["model_p"], abs=1e-9)                       # -0.5 wins only on an outright win
            assert p[spread_mkt, other]["model_p"] == pytest.approx(dog["model_p"] + dog["p_push"], abs=1e-9)
        pk = priced(m, 0.0)
        for t in ("AAA", "BBB"):
            assert (pk[spread_mkt, t]["model_p"], pk[spread_mkt, t]["p_push"]) == pytest.approx(
                (pk[ml_mkt, t]["model_p"], pk[ml_mkt, t]["p_push"]), abs=1e-9)


@pytest.mark.parametrize("mkt", ["Spread", "Moneyline", "1H Spread", "1H ML"])
def test_sides_and_push_sum_to_one(mkt):
    for m in MARGINS:
        for line in (-3.0, -2.5, 7.0):
            p = priced(m, line)
            a, b = p[mkt, "AAA"], p[mkt, "BBB"]
            assert a["p_push"] == pytest.approx(b["p_push"]) and a["model_p"] + b["model_p"] + a["p_push"] == pytest.approx(1)


def test_first_half_tie_keeps_the_existing_rate():
    for m in MARGINS:
        assert priced(m, -3.0)["1H ML", "BBB"]["p_push"] == pytest.approx(L.H1_TIE)


def test_ev_is_recomputed_from_the_final_probability():
    for r in priced(4.0, -3.0).values():
        d = L.dec(r["odds"])
        assert r["raw_ev"] == pytest.approx(r["model_p"] * (d - 1) - (1 - r["model_p"] - r["p_push"]))
