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


def _policy_row(market, model_p, p_push, market_p, selection="BBB ML", odds=-120, **extra):
    r = L._row("AAA@BBB", market, selection, odds, model_p, p_push, market_p, "")
    r.update(qualifies=True, status="on_card", pricing="R2_KEYWEIGHTED")
    r.update(extra)
    game = dict(away="AAA", home="BBB", spread=-3.0, total=44.0)   # spreads also need a game and a forecast
    R.apply_policy([r], {"AAA@BBB": game}, {"AAA@BBB": (20.0, 24.0)}, {})
    return r


# DK no-vig is a chance of winning given no push, so the gap check must compare that (#687 8122384965, 8122402519)
@pytest.mark.parametrize("market,p,push,mkt,held", [
    ("1H ML", .658454, .07, .550562, True),                  # conditional gap 15.7 points, raw 10.8
    ("Moneyline", .75711187, .02027978, .65116279, True),    # conditional gap 12.2, raw 10.6
    ("Spread", .62, .10, .55, True),                         # push on a whole-number spread: 13.9, raw 7.0
    ("Moneyline", .60, .03, .55, False),                     # conditional gap 6.9
    ("Spread", .66, 0.0, .55, False),                        # no push: 11.0, unchanged
    ("Spread", .68, 0.0, .55, True),                         # no push: 13.0, unchanged
])
def test_gap_hold_compares_chances_given_no_push(market, p, push, mkt, held):
    r = _policy_row(market, p, push, mkt, "BBB -3" if market == "Spread" else "BBB ML")
    gap_holds = [h for h in r["policy_holds"] if "GAP" in h.upper() or "12" in h]
    assert bool(gap_holds) is held and r["card_eligible"] is not held, r["policy_holds"]


def test_moneyline_note_shows_the_final_win_probability():
    for m in MARGINS:
        for t in ("AAA", "BBB"):
            r = priced(m, -3.0)["Moneyline", t]
            assert r["note"] == f"win% {r['model_p']:.0%}"


@pytest.mark.parametrize("pricing,p_used", [("V3_NORMAL", "model_p"), ("R2_KEYWEIGHTED", "given_no_push")])
def test_full_run_v3_keeps_its_own_gap_basis_on_a_synthetic_alternate_spread(pricing, p_used):
    # Alternates stay off the card; this only pins that a frozen V3 run is not changed by the R2 gap check (#687 8125404652)
    g = dict(book="DK", away="AAA", home="BBB", spread=0.0, sp_a=-110, sp_h=-110, total=44.0, o=-110, u=-110, ml_a=100, ml_h=-120,
             h1_spread=0.0, h1_a=-110, h1_h=-110, h1_total=22.0, h1_o=-110, h1_u=-110, h1_ml_a=100, h1_ml_h=-120)
    alt = dict(book="DK", game="AAA@BBB", market="Alt Spread", team="BBB", line=-7, odds=135, opp_odds=-150)
    res = R.run({"games": [g], "extra": [alt]}, {"AAA@BBB": dict(away_pts=22.0, home_pts=22.0, source="synthetic")},
                config={"pricing": pricing})
    r, = [x for x in res["rows"] if x["selection"] == "AAA +7"]
    want = r["model_p"] if p_used == "model_p" else r["model_p"] / (1 - r["p_push"])
    assert r["p_push"] > 0 and float(r["policy"]["general"]["effective_model_p"]) == pytest.approx(want, abs=1e-12)


def test_gap_hold_on_rows_r2_did_not_price_is_unchanged():
    # frozen V3 pricing never sets "pricing", so its policy records must stay exactly as they were
    r = _policy_row("1H ML", .658454, .07, .550562, pricing=None)
    assert r["card_eligible"] and r["policy"]["general"]["effective_model_p"] == "0.658454"


@pytest.mark.parametrize("p,push", [(.5, 1), (.5, 1.5), (.5, float("inf")), (.5, float("nan")), (.5, -.1), (.5, "0.1"),
                                    (.5, True), (.5, None), (.95, .10), (float("nan"), .1), ("0.5", .1), (-.1, .1)])
def test_impossible_probabilities_are_held(p, push):
    r = L._row("AAA@BBB", "Moneyline", "BBB ML", -120, .5, 0, .5, "")
    r.update(qualifies=True, status="on_card", pricing="R2_KEYWEIGHTED", model_p=p, p_push=push)
    R.apply_policy([r], {}, {}, {})
    assert "INVALID_WIN_PUSH_P" in r["policy_holds"] and not r["card_eligible"] and r["approved_stake_u"] == 0
