
def test_market_anchored_ml_shrinks_dog_edge():
    from cbb_pricing import market_anchored_ml
    cfg = {"sd_margin": 12.5}
    pm = {"home": 0.80, "away": 0.20, "push": 0.0}
    mk = {"home": 0.88, "away": 0.12}
    out = market_anchored_ml(pm, mk, ("home", "away"), cfg)
    assert mk["away"] < out["away"] < pm["away"]
    assert abs(out["home"] + out["away"] - 1) < 1e-9
    same = market_anchored_ml({"home": .6, "away": .4, "push": 0}, {"home": .6, "away": .4}, ("home", "away"), cfg)
    assert abs(same["home"] - 0.6) < 1e-9
