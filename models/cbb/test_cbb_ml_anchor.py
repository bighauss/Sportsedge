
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


def test_pricing_preserves_market_blind_probability_and_labels_anchor(monkeypatch):
    import cbb_pricing as P

    raw = {"home": .8, "away": .2, "push": 0.0}
    market = {"home": .88, "away": .12}

    def base_price(proj, quote):
        return {"model_prob": raw.copy(), "market_novig_prob": market.copy(),
                "sides": ("home", "away"), "paper_ev_per_1u_at_price": {}}

    monkeypatch.setattr(P.PC, "_price_market", base_price)
    cfg = P.make_config()
    with P.patched_card(cfg):
        a = P.PC._price_market({}, {"market": "moneyline", "price_a": -700,
                                    "price_b": 600, "line": None})
        b = P.PC._price_market({}, {"market": "spread", "price_a": -110,
                                    "price_b": -110, "line": -3})
    assert a["probability_basis"] == "MARKET_ANCHORED"
    assert a["independent_model_prob"] == raw
    assert a["model_prob"] == P.market_anchored_ml(raw, market, ("home", "away"), cfg)
    assert a["independent_model_prob"] is not a["model_prob"]
    assert a["independent_paper_ev_per_1u_at_price"] == {
        "home": P.NM.ev_per_unit(raw["home"], 0.0, -700),
        "away": P.NM.ev_per_unit(raw["away"], 0.0, 600),
    }
    assert a["independent_paper_ev_per_1u_at_price"] != a["paper_ev_per_1u_at_price"]
    assert b["probability_basis"] == "MODEL_INDEPENDENT"
    assert b["independent_model_prob"] == b["model_prob"] == raw
    assert b["independent_paper_ev_per_1u_at_price"] == {
        "home": P.NM.ev_per_unit(raw["home"], 0.0, -110),
        "away": P.NM.ev_per_unit(raw["away"], 0.0, -110),
    }
