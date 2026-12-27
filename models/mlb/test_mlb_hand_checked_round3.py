"""Exact edges of the MLB odds guard and weather receipts that deliberate breaks passed unseen (synthetic data)."""
import os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import mlb_odds_guard as G
import mlb_weather_receipts as W


def row(sel="over", price=-110, market="TOTAL", line="8.5", **kw):
    return {**dict(game_id="G1", book="DK", market=market, selection=sel, line=line, price=price), **kw}


def reasons(*rows, **kw):
    return [r["reason"] for r in G.audit_pair_game_odds(list(rows), "G1", **kw)["rejected"]]


@pytest.mark.parametrize("price,fits", [(100, True), (-100, True), (99, False), (-99, False), (100.5, False), (True, False), (None, False), ("", False)])
def test_american_price_edges(price, fits):
    out = G.audit_pair_game_odds([row(price=price), row("under")], "G1")
    assert bool(out["pairs"]) == fits
    assert G._price(price) == (int(price) if fits else None)


@pytest.mark.parametrize("bad,why", [
    (dict(market=["TOTAL"]), "UNSUPPORTED_MARKET"), (dict(market="ALT_TOTAL"), "UNSUPPORTED_MARKET"), (dict(selection="yes"), "INVALID_SELECTION"),
    (dict(selection=None), "INVALID_SELECTION"), (dict(line=True), "MISSING_OR_INVALID_LINE"), (dict(line=" "), "MISSING_OR_INVALID_LINE"),
    (dict(line=0), "IMPOSSIBLE_LINE"), (dict(line=8.25), "IMPOSSIBLE_LINE"), (dict(book=" "), "BLANK_BOOK")])
def test_refusal_names(bad, why):
    assert G.validate_odds_row(row(**bad)) == (None, why)


def test_half_run_line_belongs_to_nrfi_only():
    assert G.validate_odds_row(row("nrfi", market="NRFI", line=0.5))[1] is None
    assert G.validate_odds_row(row("home", market="ML", line=0.5))[1] == "LINE_ON_A_MARKET_WITHOUT_ONE"


def test_rejected_offer_keeps_its_book_and_side():
    out = G.audit_pair_game_odds([row("draw")], "G1")["rejected"]
    assert out == [{"reason": "INVALID_SELECTION", "market": "TOTAL", "book": "DK", "selection": "draw"}]
    out = G.audit_pair_game_odds([row(None, book=None)], "G1")["rejected"]
    assert (out[0]["book"], out[0]["selection"]) == ("", "")


def test_two_copies_of_one_side_are_not_a_pair():
    assert reasons(row(), row(price=-105)) == ["INCOMPLETE_OR_AMBIGUOUS_PAIR"]


# -- weather ------------------------------------------------------------------------------------------
GAME = dict(game_id="7", start_utc="2026-07-04T23:00:00Z", roof="open", temp_f="", wind_mph="", wind_dir="")
REP = dict(sport="MLB", source_local_capture_utc="2026-07-04T15:00:00Z", event_start_utc="2026-07-04T23:00:00Z", roof_status_owner_claim="OPEN",
           event_hour_forecast=dict(temperature_2m=81.26, wind_speed_10m=9.44))


def weather(asof="2026-07-04T16:00:00Z", game=None, temp=81.26, wind=9.44, **rep):
    r = {**REP, **rep, "event_hour_forecast": dict(temperature_2m=temp, wind_speed_10m=wind)}
    (g,), notes = W.apply_weather_reports([{**GAME, **(game or {})}], {"7": r}, asof)
    return g["temp_f"], g["wind_mph"], " ".join(notes)


def test_weather_fill_is_rounded_to_a_tenth():
    assert weather()[:2] == ("81.3", "9.4")
    assert W.apply_weather_reports([GAME], None, "2026-07-04T16:00:00Z") == ([GAME], [])


@pytest.mark.parametrize("temp,wind,used", [(-20, 5, True), (125, 5, True), (70, 0, True), (70, 80, True), (-20.5, 5, False), (125.5, 5, False),
                                            (70, -0.5, False), (70, 80.5, False), (float("nan"), 5, False), (70, float("nan"), False)])
def test_weather_range(temp, wind, used):
    assert (weather(temp=temp, wind=wind)[0] != "") == used


def test_weather_clock_edges():
    start = REP["event_start_utc"]
    assert weather(asof=REP["source_local_capture_utc"])[0] == "81.3"
    assert "after asof or first pitch" in weather(asof="2026-07-05T01:00:00Z", source_local_capture_utc=start)[2]


def test_weather_direction_note_only_when_direction_is_missing():
    assert "wind direction not in receipt" in weather()[2] and "wind direction not in receipt" in weather(game=dict(wind_dir=None))[2]
    assert "wind direction" not in weather(game=dict(wind_dir="Out"))[2]
    assert "wind direction" not in weather(game=dict(wind_mph="6"))[2]
    assert "roof not confirmed open" in weather(game=dict(roof=None))[2]


def test_a_batter_belongs_to_the_game_whose_lineup_lists_him():
    inp = dict(games=[dict(game_id="G1", away_sp_id="p1"), dict(game_id="G2", home_sp_id="p2")],
               lineups=[dict(game_id="G1", player_id="b1"), dict(game_id="G2", player_id="b2")],
               prop_odds=[dict(game_id=g, player_id=p, market=m, line="0.5", over_price="+110", under_price="-140", book="DK")
                          for g, p, m in (("G1", "b1", "HITS"), ("G1", "b2", "HITS"), ("G1", "p1", "K"), ("G1", "p2", "K"), ("G2", "b2", "HITS"))])
    good, held = G.clean_props(inp, {"G1", "G2"}, ("DK",))
    assert [(r["game_id"], r["player_id"]) for r in good] == [("G1", "b1"), ("G1", "p1"), ("G2", "b2")]
    assert [(h["player_id"], h["reason"]) for h in held] == [("b2", "PLAYER_NOT_IN_THIS_GAME"), ("p2", "PLAYER_NOT_IN_THIS_GAME")]
