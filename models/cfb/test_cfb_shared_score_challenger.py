"""PAPER/0u CFB joint probability contracts."""
import copy
import statistics

import pytest

from models.cfb import cfb_shared_score_challenger as S


def test_same_integer_scores_price_all_sides_and_exact_pushes():
    draws = [(31,24),(28,24),(24,27),(28,21)]
    d = S.ScoreDistribution(draws)
    h = d.price("spread","home",-7)
    a = d.price("spread","away",7)
    assert h == {"win":0,"push":2,"loss":2,"draws":4}
    assert a == {"win":2,"push":2,"loss":0,"draws":4}
    assert d.price("moneyline","home")["win"]==3
    assert d.price("total","over",52)["push"]==1
    assert d.price("home_total","over",28)["push"]==2
    assert d.price("away_total","under",24.5)["win"]==3
    assert d.price("total","over",52.5)["push"]==0
    assert d.price("total","over",48.5)["win"]>=d.price("total","over",52.5)["win"]
    assert S.fair_decimal(h) is None and S.fair_decimal(a)==1


def test_shared_draws_are_deterministic_and_variance_identity_holds():
    a = S.simulate(31,24,draws=2000,seed=77)
    b = S.simulate(31,24,draws=2000,seed=77)
    assert a.pairs==b.pairs and a.digest==b.digest
    assert all(type(h) is int and type(v) is int and h>=0 and v>=0 and h!=v for h,v in a.pairs)
    h,v = zip(*a.pairs)
    variance = statistics.pvariance
    left = variance([p-q for p,q in a.pairs])+variance([p+q for p,q in a.pairs])
    assert left == pytest.approx(2*(variance(h)+variance(v)),abs=1e-10)
    assert a.price("moneyline","home")["win"]+a.price("moneyline","away")["win"]==2000


def test_shadow_is_market_blind_and_never_mutates_frozen_card():
    doc={"model_projections":{"games":[{"cfbd_game_id":1,"game":"Visiting Team @ Home Team",
                                       "pts_home":30,"pts_away":24}]},
         "card":{"rows":[{"gameId":1,"game":"Visiting Team @ Home Team","market":"Spread",
                          "pick":"Home Team -6","line":-6,"odds":-110,"p_model":0.51},
                         {"gameId":1,"game":"Visiting Team @ Home Team","market":"1H Total",
                          "pick":"Over 28","direction":"over","line":28,"odds":-130}]}}
    old=copy.deepcopy(doc)
    first=S.shadow_report(doc, draws=1000)
    assert doc==old
    assert first["official_counted"]==0 and first["rows"][0]["status"]=="MODEL_ONLY"
    assert first["rows"][1]["status"]=="HELD" and first["rows"][1]["reason"]=="NO_PERIOD_DISTRIBUTION"
    doc["card"]["rows"][0].update(odds=175,p_model=0.01,p_market=0.9)
    assert S.shadow_report(doc, draws=1000)==first


@pytest.mark.parametrize("market,side,line", [
    ("spread","under",-3),("total","over",True),("total","over","49.50000000000000001"),
    ("moneyline","home",0),("1h_total","over",20),("home_total","over",-1),
])
def test_unknown_or_malformed_market_not_priced(market,side,line):
    with pytest.raises(ValueError):
        S.ScoreDistribution([(31,24)]).price(market,side,line)


@pytest.mark.parametrize("malformed", [None, [], {"cfbd_game_id": []}, {"cfbd_game_id": True}])
def test_bad_forecast_rows_do_not_abort_unrelated_valid_draws(malformed):
    fixture = {"cfbd_game_id": 1, "game": "Visiting Team @ Home Team", "pts_home": 30, "pts_away": 24}
    doc = {"model_projections": {"games": [malformed, fixture]}, "card": {"rows": [
        {"gameId": 1, "game": fixture["game"], "market": "Spread", "pick": "Home Team -6", "line": -6},
    ]}}
    result = S.shadow_report(doc, draws=32)["rows"][0]
    assert result["status"] == "MODEL_ONLY"
    assert result["draw_sha256"] == "b447fd1d7a39dc59e587d75e4476c2c9ac7951bf30f5b3c07960e72830e1188b"


def test_missing_forecast_fields_and_incomplete_duplicate_never_price():
    fixture = {"cfbd_game_id": 1, "game": "Visiting Team @ Home Team", "pts_home": 30, "pts_away": 24}
    doc = {"card": {"rows": [
        {"gameId": 1, "game": fixture["game"], "market": "Spread", "pick": "Home Team -6", "line": -6},
    ]}}
    incomplete = {"cfbd_game_id": 1}
    for games, reason in [
        (None, "UNBOUND_OR_UNSUPPORTED_ROW"), ([incomplete], "INVALID_FORECAST_ROW"),
        ([fixture, incomplete], "UNBOUND_OR_UNSUPPORTED_ROW"),
        ([incomplete, fixture], "UNBOUND_OR_UNSUPPORTED_ROW"),
    ]:
        doc["model_projections"] = {"games": games}
        result, = S.shadow_report(doc, draws=32)["rows"]
        assert (result["status"], result["reason"]) == ("HELD", reason)
