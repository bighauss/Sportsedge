"""Hostile offers against the MLB odds guard and the guarded card. Made-up prices only. PAPER / 0u."""
import copy
import os

import pytest

from models.mlb import make_samples, mlb_odds_guard as G, sportsedge_mlb_model as N


def row(market="TOTAL", selection="over", line="8.5", price="-110", book="DK", gid="G1", **more):
    return dict(game_id=gid, market=market, selection=selection, line=line, price=price, book=book, **more)


def pair(market="TOTAL", line="8.5", **more):
    a, b = ("home", "away") if market in ("ML", "RL", "F5_ML") else ("over", "under")
    other = str(-float(line)) if market == "RL" else line
    return [row(market, a, line, **more), row(market, b, other, **more)]


def reasons(res):
    return {r["reason"] for r in res["rejected"]}


@pytest.mark.parametrize("bad", ["-110.5", "abc", "", None, "nan", True, "95"])
def test_bad_price_copy_holds_the_whole_offer(bad):
    """Regression: the unreadable copy was dropped and the other price was priced as if undisputed."""
    for rows in (pair() + [row(price=bad)], [row(price=bad)] + pair()):
        res = G.audit_pair_game_odds(rows, "G1")
        assert res["pairs"] == {} and "CONFLICTING_UNREADABLE_COPY" in reasons(res)
    assert len(G.safe_pair_game_odds(pair() + pair(line="9.5")[:1] + [row(line="9.5", price=bad)], "G1")) == 1


@pytest.mark.parametrize("market", ["TOTAL", "TT_AWAY", "TT_HOME", "F5_TOTAL"])
@pytest.mark.parametrize("line", ["-8.5", "0", "-0.5", "8.25", "8.3"])
def test_impossible_total_is_refused(market, line):
    """Regression: over -8.5 was a sure win and was priced."""
    res = G.audit_pair_game_odds(pair(market, line), "G1")
    assert res["pairs"] == {} and reasons(res) == {"IMPOSSIBLE_LINE"}


@pytest.mark.parametrize("line", ["1.25", "-1.4"])
def test_run_line_off_the_half_run_grid_is_refused(line):
    assert reasons(G.audit_pair_game_odds(pair("RL", line), "G1")) == {"IMPOSSIBLE_LINE"}


def test_moneyline_with_a_handicap_is_refused():
    """Regression: home -1.5 labelled ML was priced as a straight win."""
    for m in ("ML", "F5_ML"):
        rows = [row(m, "home", "-1.5"), row(m, "away", "1.5")]
        assert reasons(G.audit_pair_game_odds(rows, "G1")) == {"LINE_ON_A_MARKET_WITHOUT_ONE"}
        assert len(G.safe_pair_game_odds([row(m, "home", ""), row(m, "away", "0")], "G1")) == 1


@pytest.mark.parametrize("market,period", [("TOTAL", "F5"), ("ML", "1st 5 Innings"), ("RL", "1st Inning"), ("TT_HOME", "H1"),
                                           ("F5_TOTAL", "FG"), ("F5_ML", "Full Game"), ("TOTAL", "3rd inning")])
def test_period_label_that_contradicts_the_market_is_refused(market, period):
    """Regression: a first-five total carried in as TOTAL was priced against nine innings."""
    res = G.audit_pair_game_odds(pair(market, "1.5" if market == "RL" else "" if market.endswith("ML") else "4.5", period=period), "G1")
    assert res["pairs"] == {} and reasons(res) == {"PERIOD_CONTRADICTS_MARKET"}


@pytest.mark.parametrize("market,period", [("TOTAL", "FG"), ("TOTAL", ""), ("TOTAL", None), ("TOTAL", "Game"), ("F5_TOTAL", "F5"),
                                           ("F5_TOTAL", "1st 5 Innings")])
def test_agreeing_or_absent_period_passes(market, period):
    assert len(G.safe_pair_game_odds(pair(market, "4.5", period=period), "G1")) == 1


def test_draftkings_spellings_are_one_book_and_other_books_can_be_shut_out():
    rows = [row(book="DraftKings"), row(selection="under", book="dk")]
    assert list(G.safe_pair_game_odds(rows, "G1")) == [("TOTAL", 8.5, "DK")]
    res = G.audit_pair_game_odds(rows + pair(book="FD"), "G1", books=("DK",))
    assert [k[2] for k in res["pairs"]] == ["DK"] and reasons(res) == {"BOOK_NOT_ALLOWED"}


# -- the whole card ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    old, make_samples.OUT = make_samples.OUT, str(tmp_path_factory.mktemp("mlb"))
    try:
        make_samples.main()
        x = N.load_inputs(make_samples.OUT)
    finally:
        make_samples.OUT = old
    for r in x["odds"] + x["prop_odds"]:
        r["book"] = "DraftKings"
    x["prop_odds"] = x["prop_odds"][:2]
    return x


def card(sample, change=lambda x: None, **kw):
    x = copy.deepcopy(sample)
    change(x)
    before = copy.deepcopy(x)
    rows, md, held = G.run_guarded_card(x, min_ev=-9, **kw)
    assert x == before
    return rows, md, {(h["game_id"], h["market"], h["reason"]) for h in held}


def props(rows):
    return [(r["game_id"], r["market"], r["selection"], r["line"], r["price"]) for r in rows if r["type"] == "prop"]


def test_clean_draftkings_offers_price_exactly_as_the_frozen_card(sample, tmp_path):
    x = copy.deepcopy(sample)
    for r in x["odds"] + x["prop_odds"]:
        r["book"] = "DK"
    want, _ = N.run_card(x, out_dir=str(tmp_path / "a"), min_ev=-9)
    rows, md, held = card(sample, out_dir=str(tmp_path / "b"))
    key = lambda r: (r["ev_blend"], r["game_id"], r["market"], r["selection"])
    assert sorted(rows, key=key) == sorted(want, key=key) and held == set() and rows
    assert (tmp_path / "b" / "mlb_card.csv").is_file() and (tmp_path / "b" / "mlb_card.md").read_text() == md
    assert N._pair_game_odds.__module__ == N.__name__                       # the frozen module is not patched


def test_nothing_is_written_without_a_folder(sample, tmp_path, monkeypatch):
    """Regression: the native card drops mlb_card.csv in the working folder when none is named."""
    monkeypatch.chdir(tmp_path)
    card(sample)
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("book", ["", None, "FD"])
def test_only_draftkings_offers_reach_the_card(sample, book):
    """Regression: the native card priced a blank book and any other book."""
    rows, md, held = card(sample, lambda x: [r.update(book=book) for r in x["odds"] + x["prop_odds"]])
    assert rows == [] and {h[2] for h in held} == {"BOOK_NOT_ALLOWED" if book else "BLANK_BOOK"}
    assert "held" in md.lower()


def test_run_line_without_a_line_is_held(sample):
    def change(x):
        for r in x["odds"]:
            if r["market"] == "RL" and r["game_id"] == "G1":
                r["line"] = ""
    rows, _, held = card(sample, change)
    assert not [r for r in rows if r["market"] == "RL" and r["game_id"] == "G1"]
    assert ("G1", "RL", "MISSING_OR_INVALID_LINE") in held


def test_both_alternate_run_lines_reach_the_card(sample):
    """Regression: home -1.5 / away +1.5 beside home +1.5 / away -1.5 lost all four offers without a word."""
    def change(x):
        x["odds"] = [r for r in x["odds"] if not (r["market"] == "RL" and r["game_id"] == "G1")]
        x["odds"] += [row("RL", "home", "-1.5", "+140"), row("RL", "away", "1.5", "-165"),
                      row("RL", "home", "1.5", "-180"), row("RL", "away", "-1.5", "+150")]
    rows, _, held = card(sample, change)
    assert len([r for r in rows if r["market"] == "RL" and r["game_id"] == "G1"]) == 4 and held == set()


@pytest.mark.parametrize("change,reason", [
    (dict(over_price="-110.7"), "INVALID_PRICE"),                           # was shown as -110 and priced as -110.7
    (dict(over_price="50"), "INVALID_PRICE"), (dict(over_price="abc"), "INVALID_PRICE"), (dict(under_price=""), "INVALID_PRICE"),
    (dict(line="nan"), "MISSING_OR_INVALID_LINE"), (dict(line=""), "MISSING_OR_INVALID_LINE"),
    (dict(line="-3.5"), "IMPOSSIBLE_LINE"), (dict(line="5.25"), "IMPOSSIBLE_LINE"),
    (dict(line="5"), "WHOLE_NUMBER_PROP_PUSH_NOT_MODELLED"),                # the under was paid for exactly 5
    (dict(market="SB"), "UNSUPPORTED_MARKET"), (dict(player_id="scratched"), "PLAYER_NOT_IN_THIS_GAME"),
    (dict(game_id="G9"), "GAME_NOT_ON_SLATE")])
def test_bad_prop_is_held_and_the_rest_still_priced(sample, change, reason):
    rows, _, held = card(sample, lambda x: x["prop_odds"][0].update(change))
    assert reason in {h[2] for h in held} and len({p[1] for p in props(rows)}) == 1
    assert [r for r in rows if r["type"] == "game"]


def test_equal_prop_copies_collapse_and_different_ones_are_held(sample):
    base = props(card(sample)[0])
    more = lambda **k: lambda x: x["prop_odds"].append(dict(x["prop_odds"][0], **k))
    rows, _, held = card(sample, more(line="5.50", over_price=" -105 ", book="DK"))
    assert props(rows) == base and held == set()
    for k in (dict(over_price="+150"), dict(under_price="-105.5"), dict(under_price="x")):
        rows, _, held = card(sample, more(**k))
        assert not [p for p in props(rows) if p[1] == "K"], k
        assert ("G1", "K", "CONFLICTING_COPIES") in held


def test_doubleheader_games_that_share_an_id_are_both_held(sample):
    """Regression: both games were priced with the same offers."""
    rows, md, held = card(sample, lambda x: x["games"].append(dict(x["games"][0], start_time="7:00 PM")))
    assert {r["game_id"] for r in rows} == {"G2"} and ("G1", "TOTAL", "DUPLICATE_GAME_ID") in held
