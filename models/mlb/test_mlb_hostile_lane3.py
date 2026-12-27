"""Hostile inputs for the MLB shared-inning research runner: duplicate games, conflicting lines,
NaN/Infinity lines and prices. Every case must fail closed. SYNTHETIC inputs only (make_samples)."""
import copy

import pytest

from models.mlb import make_samples, shared_inning_sim as S, sportsedge_mlb_model as N


@pytest.fixture(scope="module")
def inp(tmp_path_factory):
    out = tmp_path_factory.mktemp("mlb_samples")
    old = make_samples.OUT
    make_samples.OUT = str(out)
    try:
        make_samples.main()
    finally:
        make_samples.OUT = old
    x = N.load_inputs(str(out))
    # The committed generator can emit HR rates above the ISO budget (fixed on another branch,
    # 6e73e5d0, not merged); cap them here so the games are simulatable.
    for b in x["batters"].values():
        b["hr_per_pa"] = str(min(float(b["hr_per_pa"]), round(float(b["iso"]) * 0.917 / 3 - 0.001, 3)))
    assert all(g["status"] == "SIMULATED_RESEARCH" for g in S.run_research(copy.deepcopy(x), draws=32)["games"])
    return x


def offers(report, gid, market):
    return [o for g in report["games"] if g["game_id"] == gid for o in g.get("offers", []) if o["market"] == market]


def test_duplicate_game_row_holds_every_copy(inp):
    """Regression: a repeated game row was simulated twice and its offers counted twice."""
    x = copy.deepcopy(inp); x["games"].append(dict(x["games"][0]))
    r = S.run_research(x, draws=32)
    dup = [g for g in r["games"] if g["game_id"] == x["games"][0]["game_id"]]
    assert len(dup) == 2 and all(g["status"] == "NO_FORECAST" for g in dup)
    assert all(g["reason"] == "DUPLICATE_OR_MISSING_GAME_ID" for g in dup)
    assert all(o["status"] == "NO_FORECAST" and o.get("raw_ev") is None for g in dup for o in g["offers"])
    other = [g for g in r["games"] if g["game_id"] != x["games"][0]["game_id"]]
    assert other and all(g["status"] == "SIMULATED_RESEARCH" for g in other)


def test_conflicting_prices_for_one_offer_hold_all_copies(inp):
    """Regression: two prices for the same over 8.5 were both given a raw EV."""
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "TOTAL" and o["selection"] == "over" and o["game_id"] == "G1")
    x["odds"].append(dict(t, price="+150"))
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["selection"] == "over"]
    assert len(rows) == 2 and {o["status"] for o in rows} == {"CONFLICTING_QUOTE"}
    assert all(o["raw_ev"] is None for o in rows)
    under = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["selection"] == "under"]
    assert under and under[0]["status"] == "RESEARCH_RAW_EV_ONLY"


def test_identical_duplicate_offer_is_not_a_conflict(inp):
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "TOTAL" and o["selection"] == "over" and o["game_id"] == "G1")
    x["odds"].append(dict(t))
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["selection"] == "over"]
    assert {o["status"] for o in rows} == {"RESEARCH_RAW_EV_ONLY"}


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "", None])
def test_non_finite_or_missing_line_is_unresolved(inp, bad):
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "TOTAL" and o["game_id"] == "G1")
    t["line"] = bad
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["line"] == bad]
    assert rows and all(o["status"] == "UNRESOLVED_MARKET" and o["raw_ev"] is None for o in rows)


@pytest.mark.parametrize("bad", ["nan", "inf", "1e400", "99", "0", "", None, "abc"])
def test_invalid_price_never_gets_an_ev(inp, bad):
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "ML" and o["game_id"] == "G1")
    t["price"] = bad
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "ML") if o["price"] == bad]
    assert rows and all(o["raw_ev"] is None and o["status"] != "RESEARCH_RAW_EV_ONLY" for o in rows)


def test_report_never_claims_clock_or_validation(inp):
    r = S.run_research(copy.deepcopy(inp), draws=32)
    assert (r["source_clock_verified"], r["model_validated"], r["official_counted"], r["approved_stake_u"]) == (False, False, 0, 0)


@pytest.mark.parametrize("change", [dict(line="8.50", price="+150"), dict(selection="OVER", price="+150"),
                                    dict(book=" dk ", price="+150"), dict(price="abc")])
def test_conflict_is_found_however_the_line_side_or_price_is_written(inp, change):
    """Regression: 8.5 at -110 and 8.50 at +150 were two offers and both got a raw EV."""
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "TOTAL" and o["selection"] == "over" and o["game_id"] == "G1")
    t.update(line="8.5", price="-110", book="DK")
    x["odds"].append(dict(t, **change))
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["selection"].lower() == "over"]
    assert len(rows) == 2 and all(o["raw_ev"] is None for o in rows) and "CONFLICTING_QUOTE" in {o["status"] for o in rows}


@pytest.mark.parametrize("line,price", [("8.50", "-110"), ("8.5", " -110 "), (8.5, -110)])
def test_the_same_quote_written_differently_is_not_a_conflict(inp, line, price):
    x = copy.deepcopy(inp)
    t = next(o for o in x["odds"] if o["market"] == "TOTAL" and o["selection"] == "over" and o["game_id"] == "G1")
    t.update(line="8.5", price="-110")
    x["odds"].append(dict(t, line=line, price=price))
    rows = [o for o in offers(S.run_research(x, draws=32), "G1", "TOTAL") if o["selection"] == "over"]
    assert {o["status"] for o in rows} == {"RESEARCH_RAW_EV_ONLY"}
