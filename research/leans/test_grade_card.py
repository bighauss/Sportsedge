"""grade_card tests. Synthetic cards, closes and scores only: made-up prices, not real DraftKings data."""
import json
import pytest
import grade_card as gc
import track_record as tr
from every_market import build

PLACED = "2026-12-20T15:00:00+00:00"
G = "MIA @ NYJ"   # away MIA, home NYJ
SHA_A, SHA_B = "a" * 64, "b" * 64


def bet_line(market, pick, odds=-110, label=None, call="BET (paper 0.25u)"):
    from every_market import label as em_label
    return dict(market=market, pick=pick, label=label or em_label(market, pick), odds=odds, call=call,
                ev=.05, ev_blend=.01, flag="")


def card(*lines, game=G, sport="NFL"):
    return {"placed_utc": PLACED, "games": {sport: {game: list(lines)}}}


def crow(market, line, over, under, team="", obs="2026-12-21T17:55:00+00:00", game=G):
    return dict(player="", team=team, game=game, market=market, line=str(line), over_price=str(over),
                under_price=str(under), capture_time_ct="11:55 AM", observed_utc=obs)


def res(home, away, h1h, h1a, source, sha, fetched="2026-12-21T23:00:00+00:00", game=G):
    return {game: dict(home_pts=home, away_pts=away, h1_home=h1h, h1_away=h1a, source=source,
                       fetched_utc=fetched, sha256=sha)}


def both(home, away, h1h, h1a, **k):
    return res(home, away, h1h, h1a, "srcA", SHA_A, **k), res(home, away, h1h, h1a, "srcB", SHA_B, **k)


def one(line, close, score):
    rows, pending = gc.grade_card(card(line), close, *score)
    assert not pending
    assert len(rows) == 1
    return rows[0]


# NYJ 24 MIA 20 full game; 1H NYJ 10 MIA 10
SCORE = (24, 20, 10, 10)


@pytest.mark.parametrize("market,pick,close,result", [
    ("Spread", "MIA +4.5", crow("Spread", -4.5, -110, -110), "W"),     # MIA lost by 4
    ("Spread", "MIA +3.5", crow("Spread", -3.5, -110, -110), "L"),
    ("Spread", "MIA +4", crow("Spread", -4, -110, -110), "P"),
    ("Spread", "NYJ -3.5", crow("Spread", -3.5, -110, -110), "W"),
    ("Total", "Over 41.5", crow("Total", 41.5, -110, -110), "W"),      # 44
    ("Total", "Under 41.5", crow("Total", 41.5, -110, -110), "L"),
    ("Total", "Over 44", crow("Total", 44, -110, -110), "P"),
    ("Moneyline", "NYJ", crow("Moneyline", "", -150, 130), "W"),
    ("Moneyline", "MIA ML", crow("Moneyline", "", -150, 130), "L"),
    ("ML", "MIA", crow("Moneyline", "", -150, 130), "L"),              # CFB inventory name
    ("NYJ TT", "Over 23.5", crow("Team Total", 23.5, -110, -110, team="NYJ"), "W"),
    ("NYJ TT", "Under 23.5", crow("Team Total", 23.5, -110, -110, team="NYJ"), "L"),
    ("MIA TT", "Over 20", crow("Team Total", 20, -110, -110, team="MIA"), "P"),
    ("1H Spread", "MIA +0.5", crow("1H Spread", -0.5, -110, -110), "W"),
    ("1H Spread", "NYJ -0.5", crow("1H Spread", -0.5, -110, -110), "L"),
    ("1H Spread", "NYJ 0", crow("1H Spread", 0, -110, -110), "P"),
    ("1H Total", "Over 19.5", crow("1H Total", 19.5, -110, -110), "W"),
    ("1H Total", "Under 19.5", crow("1H Total", 19.5, -110, -110), "L"),
    ("1H Total", "Over 20", crow("1H Total", 20, -110, -110), "P"),
    ("1H ML", "MIA", crow("1H Moneyline", "", 120, -140), "P"),          # 1H tie = push
    ("1H ML", "MIA 1H ML", crow("1H Moneyline", "", 120, -140), "P"),
])
def test_each_market_wlp(market, pick, close, result):
    r = one(bet_line(market, pick), [close], both(*SCORE))
    assert r["result"] == result
    assert r["close_reason"] is None and r["odds_close"] is not None


def test_1h_ml_win_and_loss_and_side_prices():
    r = one(bet_line("1H ML", "NYJ"), [crow("1H Moneyline", "", -140, 120)], both(24, 20, 14, 10))
    assert (r["result"], r["odds_close"]) == ("W", -140)
    r = one(bet_line("1H ML", "MIA"), [crow("1H Moneyline", "", -140, 120)], both(24, 20, 14, 10))
    assert (r["result"], r["odds_close"]) == ("L", 120)


def test_away_spread_uses_under_price_and_home_line_sign():
    r = one(bet_line("Spread", "MIA +4.5", odds=-105), [crow("Spread", -4.5, -120, 100)], both(*SCORE))
    assert r["odds_close"] == 100 and r["line_clv_pts"] == 0
    assert tr.clv(r["odds_placed"], r["odds_close"]) == pytest.approx((1 + 100 / 105) / 2 - 1)


def test_line_moved_spread_and_total():
    r = one(bet_line("Spread", "MIA +4.5"), [crow("Spread", -3.5, -110, -110)], both(*SCORE))
    assert r["odds_close"] is None and r["close_reason"] == "LINE_MOVED"
    assert r["close_line"] == 3.5 and r["line_clv_pts"] == 1.0
    r = one(bet_line("Total", "Over 41.5"), [crow("Total", 43.5, -110, -110)], both(*SCORE))
    assert r["close_reason"] == "LINE_MOVED" and r["close_line"] == 43.5 and r["line_clv_pts"] == 2.0
    r = one(bet_line("Total", "Under 41.5"), [crow("Total", 43.5, -110, -110)], both(*SCORE))
    assert r["line_clv_pts"] == -2.0
    r = one(bet_line("NYJ TT", "Over 23.5"), [crow("Team Total", 22.5, -110, -110, team="NYJ")], both(*SCORE))
    assert r["close_reason"] == "LINE_MOVED" and r["line_clv_pts"] == -1.0


def test_latest_close_wins_and_conflict_refused():
    early = crow("Total", 41.5, -110, -110, obs="2026-12-21T12:00:00+00:00")
    late = crow("Total", 42.5, -110, -110, obs="2026-12-21T17:00:00+00:00")
    r = one(bet_line("Total", "Over 41.5"), [late, early], both(*SCORE))
    assert r["close_line"] == 42.5
    with pytest.raises(ValueError, match="CONFLICTING_CLOSE"):
        gc.grade_card(card(bet_line("Total", "Over 41.5")), [late, crow("Total", 43.5, -110, -110,
                      obs="2026-12-21T17:00:00+00:00")], *both(*SCORE))


def test_missing_close_still_graded_without_clv():
    r = one(bet_line("Total", "Over 41.5"), [crow("Spread", -3, -110, -110)], both(*SCORE))
    assert r["odds_close"] is None and r["close_reason"] == "NO_CLOSE" and r["result"] == "W"
    r = one(bet_line("Total", "Over 41.5"), [crow("Total", 41.5, "", -110)], both(*SCORE))
    assert r["close_reason"] == "NO_CLOSE_PRICE"
    r = one(bet_line("Total", "Over 41.5"), [crow("Total", 41.5, -110, -110, obs="2026-12-20T14:00:00+00:00")],
            both(*SCORE))
    assert r["close_reason"] == "CLOSE_BEFORE_PLACED"
    with pytest.raises(ValueError, match="CLOSE_MISSING_OBSERVED_UTC"):
        gc.grade_card(card(bet_line("Total", "Over 41.5")), [crow("Total", 41.5, -110, -110, obs="")], *both(*SCORE))


def test_source_disagreement_and_one_source_are_pending():
    ln, close = bet_line("Total", "Over 41.5"), [crow("Total", 41.5, -110, -110)]
    a, _ = both(*SCORE)
    b = res(24, 21, 10, 10, "srcB", SHA_B)
    rows, pending = gc.grade_card(card(ln), close, a, b)
    assert rows == [] and pending[0]["status"] == "DISAGREE"
    rows, pending = gc.grade_card(card(ln), close, a, {})
    assert rows == [] and pending[0]["status"] == "ONE_SOURCE"
    rows, pending = gc.grade_card(card(ln), close, a, res(*SCORE, "srcA", SHA_B))   # same source twice
    assert rows == [] and pending[0]["status"] == "ONE_SOURCE"
    b1h = res(24, 20, None, None, "srcB", SHA_B)                                     # 1H missing in one
    rows, pending = gc.grade_card(card(bet_line("1H Total", "Over 19.5")), close, a, b1h)
    assert rows == [] and pending[0]["status"] == "ONE_SOURCE"
    rows, _ = gc.grade_card(card(ln), close, a, b1h)                                 # full game still fine
    assert rows[0]["result"] == "W"
    assert "ONE_SOURCE 1" in gc.summary([], [dict(status="ONE_SOURCE")])


def test_unknown_pick_format_and_team_refused():
    close, sc = [crow("Total", 41.5, -110, -110)], both(*SCORE)
    for ln in (bet_line("Total", "O 41.5"), bet_line("Total", "Over"), bet_line("Spread", "MIA +4.5 (-110)"),
               bet_line("Moneyline", "MIA", label="MIA to win"), bet_line("Spread", "MIA +4.3")):
        with pytest.raises(ValueError, match="UNKNOWN_PICK_FORMAT"):
            gc.grade_card(card(ln), close, *sc)
    with pytest.raises(ValueError, match="UNKNOWN_TEAM"):
        gc.grade_card(card(bet_line("Spread", "BUF +4.5")), close, *sc)
    with pytest.raises(ValueError, match="UNSUPPORTED_MARKET"):
        gc.grade_card(card(bet_line("1H NYJ TT", "Over 10.5")), close, *sc)
    with pytest.raises(ValueError, match="UNSUPPORTED_MARKET"):
        gc.grade_card(card(bet_line("Player props", "X Over 50.5")), close, *sc)


def test_no_bet_lines_ignored():
    rows, pending = gc.grade_card(card(bet_line("Total", "garbage", call="NO BET: too close to DK")), [], {}, {})
    assert rows == [] and pending == []


def test_settled_utc_ordering():
    close = [crow("Total", 41.5, -110, -110, obs="2026-12-21T17:55:00+00:00")]
    r = one(bet_line("Total", "Over 41.5"), close,
            (res(*SCORE, "srcA", SHA_A, fetched="2026-12-21T23:00:00Z"),
             res(*SCORE, "srcB", SHA_B, fetched="2026-12-22T01:00:00Z")))
    assert r["settled_utc"] == "2026-12-22T01:00:00+00:00"
    assert tr._utc(r["placed_utc"]) < tr._utc(r["settled_utc"])
    assert tr.table_asof([r], "2026-12-22T00:30:00+00:00") == {}       # not known yet
    assert tr.table_asof([r], "2026-12-22T02:00:00+00:00")[("NFL", "Total")]["W"] == 1
    with pytest.raises(ValueError, match="SETTLED_BEFORE_PLACED"):
        gc.grade_card(card(bet_line("Total", "Over 41.5")), close,
                      *both(*SCORE, fetched="2026-12-20T14:00:00+00:00"))
    with pytest.raises(ValueError, match="NAIVE_TIMESTAMP"):
        gc.grade_card(dict(card(bet_line("Total", "Over 41.5")), placed_utc="2026-12-20T15:00:00"), close,
                      *both(*SCORE))


def test_ledger_append_duplicate_and_tamper(tmp_path):
    p = tmp_path / "ledger.jsonl"
    ln, close = bet_line("Total", "Over 41.5"), [crow("Total", 41.5, -110, -110)]
    rows, _ = gc.grade_card(card(ln), close, *both(*SCORE))
    assert gc.append_ledger(p, rows) == 1
    again, _ = gc.grade_card(card(ln), close, *both(*SCORE))
    with pytest.raises(ValueError, match="DUPLICATE_LINE"):
        gc.append_ledger(p, again)
    two, _ = gc.grade_card(card(ln, bet_line("Spread", "MIA +4.5")), close + [crow("Spread", -4.5, -110, -110)],
                           *both(*SCORE))
    with pytest.raises(ValueError, match="DUPLICATE_LINE"):   # all-or-nothing: the new Spread row is not written
        gc.append_ledger(p, two)
    assert len(gc.read_ledger(p)) == 1
    with pytest.raises(ValueError, match="DUPLICATE_LINE"):   # the same line twice in one batch
        gc.append_ledger(tmp_path / "other.jsonl", [two[1], two[1]])
    bad = dict(json.loads(p.read_text()), result="L")
    p.write_text(json.dumps(bad) + "\n")
    with pytest.raises(ValueError, match="LEDGER_HASH_MISMATCH"):
        gc.read_ledger(p)
    edited = dict(two[1], odds_placed=150)
    with pytest.raises(ValueError, match="ROW_HASH_MISMATCH"):
        gc.append_ledger(tmp_path / "x.jsonl", [edited])


def test_rows_feed_track_record_and_summary_has_no_prices():
    rows_by = [dict(sport="CBB", game="MIA@NYJ", market="Spread", pick="MIA +4.5", odds=-105, p_model=.62, p_market=.5,
                    reason="r"),
               dict(sport="CBB", game="MIA@NYJ", market="Total", pick="Under 41.5", odds=-110, p_model=.60,
                    p_market=.5, reason="r")]
    c = dict(build({"CBB": rows_by}), placed_utc=PLACED)   # NFL sides are now NO_INFO-held
    assert all(x["call"].startswith("BET") for x in c["games"]["CBB"]["MIA@NYJ"])
    close = [crow("Spread", -4.5, -125, 103), crow("Total", 42.5, -110, -110)]
    rows, pending = gc.grade_card(c, close, *both(*SCORE))
    assert {r["label"]: r["result"] for r in rows} == {"MIA +4.5": "W", "Under 41.5": "L"}
    assert {"sport", "market_family", "placed_utc", "settled_utc", "odds_placed", "odds_close", "result"} <= set(rows[0])
    t = tr.build_table(rows)
    assert t[("CBB", "Spread")]["n_with_close"] == 1 and t[("CBB", "Total")]["no_close"] == 1
    s = gc.summary(rows, pending)
    assert "1-1-0" in s and f"{0.25 * (100 / 105 - 1):+.2f}u" in s
    assert "-105" not in s and "+103" not in s and "103" not in s and "-125" not in s
    assert "Mean line CLV: -0.50 pts over 2" in s
