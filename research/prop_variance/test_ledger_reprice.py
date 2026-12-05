import os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import empirical_ratio_pricer as P  # noqa: E402
import ledger_reprice as L  # noqa: E402


def _table():
    rng = random.Random(3)
    rows = [(f, float(round(f * rng.gammavariate(2.0, 0.5))))
            for f in (rng.uniform(30, 90) for _ in range(3000))]
    return P.fit_table({"rec_yds": rows}, train_seasons=[2018])


def _prop(market="Rec Yds", mean=60.0, line=60):
    return {"kind": "prop", "market": market, "model_mean": mean, "line": line, "model_p": 0.5}


def test_default_off_is_noop():
    rows = [_prop(), {"kind": "game", "market": "Spread"}]
    assert L.reprice_rows(rows, _table()) == rows


def test_enabled_adds_columns_and_keeps_original_model_p():
    r = L.reprice_rows([_prop()], _table(), enabled=True)[0]
    assert r["model_p"] == 0.5 and r["mean_source"] == "MARKET_DERIVED"
    assert r["empirical_flag"] == "OK" and 0 < r["p_model_empirical"] < 1


def test_skew_lowers_p_at_mean_vs_ledger_normal():
    r = L.reprice_rows([_prop(mean=60.0, line=60)], _table(), enabled=True)[0]
    assert r["p_model_empirical"] < L.ledger_normal_p_at_least(0.65, 60.0, 60)


def test_unfitted_market_flagged_not_dropped():
    rows = [_prop(market="Pass TDs", line=2), _prop(market="Pass Yds", mean=250, line=250)]
    out = L.reprice_rows(rows, _table(), enabled=True)
    assert len(out) == 2 and [r["empirical_flag"] for r in out] == ["NO_TABLE", "NO_TABLE"]


def test_k_plus_equals_half_line_below():
    t = _table()
    assert L.p_at_least(t, "rec_yds", 55.0, 50)[0] == P.price(t, "rec_yds", 55.0, 49.5)["p_over"]


def test_game_rows_untouched_when_enabled():
    g = {"kind": "game", "market": "Spread", "model_p": 0.4}
    assert L.reprice_rows([g], _table(), enabled=True) == [g]


def test_ledger_cv_copy_matches_frozen_ledger():
    from models.nfl import runit_ledger as R
    got = {name: cv for name, cv, _, _ in R.PROP_MARKETS.values() if name in L.LEDGER_CV}
    assert got == L.LEDGER_CV
