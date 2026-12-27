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


KICKOFF = "2026-12-20T18:00:00+00:00"   # after PLACED


def res(home, away, h1h, h1a, source, sha, fetched="2026-12-21T23:00:00+00:00", game=G, status="FINAL",
        kickoff=KICKOFF):
    d = dict(home_pts=home, away_pts=away, h1_home=h1h, h1_away=h1a, source=source,
             fetched_utc=fetched, sha256=sha, status=status)
    if kickoff is not None:
        d["kickoff_utc"] = kickoff
    return {game: d}


def both(home, away, h1h, h1a, **k):
    return res(home, away, h1h, h1a, "srcA", SHA_A, **k), res(home, away, h1h, h1a, "srcB", SHA_B, **k)


def one(line, close, score):
    rows, pending = gc.grade_card(card(line), close, *score)
    assert not pending
    assert len(rows) == 1
    return rows[0]


# NYJ 24 MIA 20 full game; 1H NYJ 10 MIA 10
# 1H ML ties were expected to be P here; they are now pending (test_gc10, Item D review 2026-12-27).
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
    # GC-4 (2026-12-26): a close observed before the card was placed is pending, not graded
    rows, pending = gc.grade_card(card(bet_line("Total", "Over 41.5")),
                                  [crow("Total", 41.5, -110, -110, obs="2026-12-20T14:00:00+00:00")], *both(*SCORE))
    assert rows == [] and pending[0]["status"] == "CLOSE_BEFORE_PLACED"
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
    assert t[("CBB", "Spread")]["n_with_close"] == 1
    # moved Total (41.5 -> 42.5) now keeps a Normal-SD close EV: in the denominator, not in the same-line subset
    assert t[("CBB", "Total")]["no_close"] == 0 and t[("CBB", "Total")]["n_with_close"] == 1
    assert t[("CBB", "Total")]["n_unmoved"] == 0
    s = gc.summary(rows, pending)
    assert "1-1-0" in s and f"{0.25 * (100 / 105 - 1):+.2f}u" in s
    assert "-105" not in s and "+103" not in s and "103" not in s and "-125" not in s
    assert "Mean line CLV: -0.50 pts over 2" in s


# --- 2026-12-26 repair: no-vig close EV, moved-line probability CLV, prop VOID guard ---
from statistics import NormalDist


def test_close_ev_uses_both_close_prices():
    r = one(bet_line("Spread", "MIA +4.5", odds=105), [crow("Spread", -4.5, -120, 100)], both(*SCORE))
    q_away, q_home = 1 / tr._dec(100), 1 / tr._dec(-120)
    assert r["p_novig_close"] == pytest.approx(q_away / (q_away + q_home)) == pytest.approx(r["p_close"])
    assert r["close_ev_method"] == "SAME_LINE" and r["close_ev_reason"] is None
    assert tr.close_ev(r["odds_placed"], r["p_close"]) == pytest.approx(r["p_close"] * tr._dec(105) - 1)
    assert tr.close_ev(r["odds_placed"], r["p_close"]) < 0 < tr.clv(r["odds_placed"], r["odds_close"])  # vig
    r = one(bet_line("Total", "Over 41.5"), [crow("Total", 41.5, -110, "")], both(*SCORE))   # one side only
    assert r["odds_close"] == -110 and r["p_close"] is None and r["close_ev_reason"] == "NO_OTHER_SIDE_PRICE"


def test_moved_line_gets_normal_probability_clv():
    N = NormalDist()
    r = one(bet_line("Spread", "MIA +4.5"), [crow("Spread", -3.5, -110, -110)], both(*SCORE))   # NFL
    assert r["odds_close"] is None and r["close_reason"] == "LINE_MOVED" and r["line_clv_pts"] == 1.0
    assert r["p_novig_close"] == pytest.approx(.5) and r["sd"] == 13.5
    assert r["p_close"] == pytest.approx(N.cdf(1.0 / 13.5)) and r["close_ev_method"] == "NORMAL_SD"
    c = lambda *ls: card(*ls, sport="CBB")
    rows, _ = gc.grade_card(c(bet_line("Total", "Over 41.5")), [crow("Total", 43.5, -120, 100)], *both(*SCORE))
    z = N.inv_cdf((1 / tr._dec(-120)) / (1 / tr._dec(-120) + 1 / tr._dec(100)))
    assert rows[0]["sd"] == 17.0 and rows[0]["p_close"] == pytest.approx(N.cdf(z + 2 / 17.0))
    rows, _ = gc.grade_card(c(bet_line("Total", "Under 41.5")), [crow("Total", 43.5, -110, -110)], *both(*SCORE))
    assert rows[0]["p_close"] == pytest.approx(N.cdf(-2 / 17.0)) and rows[0]["p_close"] < .5
    # a moved family with no documented SD keeps its row but no close EV, with the reason counted
    r = one(bet_line("NYJ TT", "Over 23.5"), [crow("Team Total", 22.5, -110, -110, team="NYJ")], both(*SCORE))
    assert r["p_close"] is None and r["close_ev_reason"] == "LINE_MOVED_NO_SD" and r["p_novig_close"] == .5
    t = tr.build_table([r, one(bet_line("Spread", "MIA +4.5"), [crow("Spread", -3.5, -110, -110)], both(*SCORE))])
    assert t[("NFL", "Spread")]["n_with_close"] == 1 and t[("NFL", "Team Total")]["exclusions"] == {
        "LINE_MOVED_NO_SD": 1}


def test_moved_sd_constants_match_repo_models():
    import importlib.util, pathlib, re as _re, json as _json
    root = pathlib.Path(__file__).resolve().parents[2]
    assert gc.MOVED_SD[("NFL", "Spread")] == float(_re.search(r"SD_MARGIN = ([\d.]+)",
                                                   (root / "models/nfl/key_number_margin.py").read_text()).group(1))
    nfl = _json.loads((root / "models/nfl/game_model_r2/dist.json").read_text())
    assert gc.MOVED_SD[("NFL", "Total")] == round(nfl["sd_total_fit_2016_2020"], 2)
    cfb = (root / "models/cfb/sportsedge_cfb_model.py").read_text()
    assert "SD_MARGIN, SD_TOTAL, SD_TT, SD_1H = 15.5, 15.0" in cfb
    assert (gc.MOVED_SD[("CFB", "Spread")], gc.MOVED_SD[("CFB", "Total")]) == (15.5, 15.0)
    cbb = (root / "models/cbb/cbb_pricing.py").read_text()
    assert '"sd_margin": 12.5' in cbb and '"sd_total": 17.0' in cbb
    assert (gc.MOVED_SD[("CBB", "Spread")], gc.MOVED_SD[("CBB", "Total")]) == (12.5, 17.0)


def test_summary_reports_close_ev_unmoved_subset_and_exclusions_without_prices():
    close = [crow("Spread", -3.5, -125, 103), crow("Total", 41.5, -110, -110)]
    rows, _ = gc.grade_card(card(bet_line("Spread", "MIA +4.5", odds=-105), bet_line("Total", "Over 41.5"),
                                 bet_line("NYJ TT", "Over 23.5")), close, *both(*SCORE))
    s = gc.summary(rows)
    assert "Mean close EV (no-vig): " in s and "over 2 (1 moved line, Normal SD)" in s
    assert "Same-line subset: " in s and "over 1" in s
    assert "Excluded from close EV: NO_CLOSE 1" in s
    assert "-105" not in s and "103" not in s and "-125" not in s and "-110" not in s


PROP_MARKETS = ("Player props", "Anytime TD", "Player Rush Yds", "Player Points", "Passing Yards")


@pytest.mark.parametrize("market", PROP_MARKETS)
def test_props_refused_until_no_play_maps_to_void(market):
    """Guard: props are refused today. Whoever enables prop grading must settle a DK no-play (player
    inactive / did not record a play) as PROP_NO_PLAY_RESULT = "VOID" -- never "L" -- and add that test."""
    assert gc.PROP_NO_PLAY_RESULT == "VOID"
    try:
        gc.family(market)
    except ValueError as e:
        assert "UNSUPPORTED_MARKET" in str(e)
    else:
        pytest.fail(f"{market!r} became gradeable: map DK no-play to VOID (never a loss) and test it first")
    with pytest.raises(ValueError, match="UNSUPPORTED_MARKET"):
        gc.grade_card(card(bet_line(market, "X Over 50.5")), [], *both(*SCORE))
    r = tr.build_table([dict(sport="NFL", market_family=market, placed_utc=PLACED, odds_placed=-110,
                             odds_close=None, result=gc.PROP_NO_PLAY_RESULT)])[("NFL", market)]
    assert r["L"] == 0 and r["V"] == 1 and r["units"] == 0


# --- break-test round 3 (2026-12-26): GC-1 .. GC-6 ---

@pytest.mark.parametrize("market", ["Team Total 1H", "First Half TT", "TT 1st Half", "NYJ 1H TT", "NYJ TT 2H",
                                    "NYJ TT Q1", "NYJ Team Total 2nd Half", "1H NYJ TT"])
def test_gc1_period_team_totals_refused(market):
    with pytest.raises(ValueError, match="UNSUPPORTED_MARKET"):
        gc.family(market)
    assert gc.family("NYJ TT") == gc.family("NYJ Team Total") == gc.family("Team Total") == "Team Total"


def test_gc2_line_id_is_utc_normalised():
    x = bet_line("Total", "Over 41.5")
    assert gc.line_id("NFL", G, x, "2026-12-20T15:00:00+00:00") == gc.line_id("NFL", G, x, "2026-12-20T09:00:00-06:00")
    assert gc.line_id("NFL", G, x, "2026-12-20T15:00:00+00:00") != gc.line_id("NFL", G, x, "2026-12-20T15:00:01Z")


def test_gc3_same_bytes_under_two_labels_is_one_source():
    a = res(*SCORE, "srcA", "c" * 64)
    b = res(*SCORE, "srcB", "C" * 64)          # same digest, different case
    rows, pending = gc.grade_card(card(bet_line("Total", "Over 41.5")), [crow("Total", 41.5, -110, -110)], a, b)
    assert rows == [] and pending[0]["status"] == "ONE_SOURCE"


def test_gc4_close_before_placed_is_pending_not_graded():
    early = [crow("Total", 41.5, -110, -110, obs="2026-12-20T14:00:00+00:00")]
    rows, pending = gc.grade_card(card(bet_line("Total", "Over 41.5")), early, *both(*SCORE))
    assert rows == [] and pending[0]["status"] == "CLOSE_BEFORE_PLACED"
    ra, rb = both(*SCORE)
    for r in (ra, rb):
        r[G]["kickoff_utc"] = "2026-12-20T14:30:00+00:00"   # game started before the card was placed
    with pytest.raises(ValueError, match="PLACED_AFTER_KICKOFF"):
        gc.grade_card(card(bet_line("Total", "Over 41.5")), [crow("Total", 41.5, -110, -110)], ra, rb)
    rb[G]["kickoff_utc"] = "2026-12-20T18:00:00+00:00"
    with pytest.raises(ValueError, match="KICKOFF_DISAGREE"):
        gc.grade_card(card(bet_line("Total", "Over 41.5")), [crow("Total", 41.5, -110, -110)], ra, rb)
    for r in (ra, rb):
        r[G]["kickoff_utc"] = "2026-12-20T18:00:00+00:00"
    rows, _ = gc.grade_card(card(bet_line("Total", "Over 41.5")), [crow("Total", 41.5, -110, -110)], ra, rb)
    assert rows[0]["result"] == "W"


@pytest.mark.parametrize("market", ["Spread", "Total", "Moneyline", "1H Spread", "1H Total", "1H Moneyline"])
def test_gc5_team_named_close_row_outside_team_total_refused(market):
    with pytest.raises(ValueError, match="CLOSE_TEAM_ROW"):
        gc.close_index([crow(market, "+3", -110, -110, team="MIA")])
    gc.close_index([crow("Alt Spread", "+10.5", 250, -330, team="MIA")])   # markets grade_card never reads: ignored


@pytest.mark.parametrize("game", ["X @ X", "NYJ @ nyj", " NYJ  @ NYJ "])
def test_gc6_self_matched_game_refused(game):
    with pytest.raises(ValueError, match="BAD_GAME_LABEL"):
        gc.parse_pick(game, dict(market="Spread", pick="NYJ -3"))


# GC7-GC10: Item D review (data worker, 2026-12-27) of main 4eed965. A postponed, cancelled or in-progress game
# must never settle; bad score types are refused by name; VOID rows stay out of price CLV.
@pytest.mark.parametrize("status", ["POSTPONED", "CANCELLED", "IN_PROGRESS", "SCHEDULED", "", None])
def test_gc7_non_final_game_never_settles(status):
    for line, close in [(bet_line("Spread", "MIA +4"), crow("Spread", -4, -110, -110)),   # would be a P
                        (bet_line("Spread", "MIA +4.5"), crow("Spread", -4.5, -110, -110))]:   # would be a W
        rows, pending = gc.grade_card(card(line), [close], *both(*SCORE, status=status))
        assert rows == [] and pending[0]["status"] == "NOT_FINAL"


def test_gc7_status_missing_in_one_source_or_disagreeing_is_pending():
    a, b = both(*SCORE)
    del b[G]["status"]
    rows, pending = gc.grade_card(card(bet_line("Spread", "MIA +4.5")), [crow("Spread", -4.5, -110, -110)], a, b)
    assert rows == [] and pending[0]["status"] == "NOT_FINAL"
    a, b = both(*SCORE)
    b[G]["status"] = "POSTPONED"
    rows, pending = gc.grade_card(card(bet_line("Spread", "MIA +4.5")), [crow("Spread", -4.5, -110, -110)], a, b)
    assert rows == [] and pending[0]["status"] == "NOT_FINAL"


def test_gc7_final_status_any_case_settles():
    r = one(bet_line("Spread", "MIA +4.5"), [crow("Spread", -4.5, -110, -110)], both(*SCORE, status=" final "))
    assert r["result"] == "W"


@pytest.mark.parametrize("bad", [True, False, -1, 20.5, "20", float("nan")])
def test_gc8_bad_score_type_refused_by_name(bad):
    with pytest.raises(ValueError, match="RESULT_BAD_SCORE"):
        gc.grade_card(card(bet_line("Spread", "MIA +4.5")), [crow("Spread", -4.5, -110, -110)],
                      *both(24, bad, 10, 10))


def test_gc9_void_rows_counted_and_kept_out_of_price_clv():
    v = dict(result="VOID", odds_placed=-110, odds_close=-120, p_close=None, line_clv_pts=None)
    w = dict(result="W", odds_placed=-110, odds_close=-120, p_close=None, line_clv_pts=None)
    s = gc.summary([v, w])
    assert "1-0-0-1V" in s or "1-0-0, 1 void" in s
    assert "over 1 with a DK close" in s
    lv = dict(v, line_clv_pts=1.5)
    assert "Mean line CLV: n/a" in gc.summary([lv])   # independent re-check of #870: line CLV skipped VOID too


def test_gc10_half_ml_tie_is_pending_not_push():
    # DK 1H moneyline tie rule not verified (some period MLs are 3-way): never guess a push.
    rows, pending = gc.grade_card(card(bet_line("1H ML", "NYJ")), [crow("1H Moneyline", "", -120, 100)],
                                  *both(*SCORE))   # 1H 10-10
    assert rows == [] and pending[0]["status"] == "HALF_ML_TIE_RULE_UNVERIFIED"


def test_gc8_kickoff_needed_from_both_sources():
    # without a kickoff nothing proves the card preceded the game: a NO_CLOSE line placed in-game would grade
    ln = bet_line("Total", "Over 41.5")
    for close in ([crow("Total", 41.5, -110, -110)], []):
        a, b = res(*SCORE, "srcA", SHA_A, kickoff=None), res(*SCORE, "srcB", SHA_B, kickoff=None)
        rows, pending = gc.grade_card(card(ln), close, a, b)
        assert rows == [] and pending[0]["status"] == "NO_KICKOFF"
        for x, y in ((res(*SCORE, "srcA", SHA_A), b), (a, res(*SCORE, "srcB", SHA_B))):
            rows, pending = gc.grade_card(card(ln), close, x, y)
            assert rows == [] and pending[0]["status"] == "KICKOFF_ONE_SOURCE"
    late = res(*SCORE, "srcA", SHA_A, kickoff="2026-12-20T14:30:00+00:00")    # one source, before placement
    with pytest.raises(ValueError, match="PLACED_AFTER_KICKOFF"):
        gc.grade_card(card(ln), [], late, res(*SCORE, "srcB", SHA_B, kickoff=None))
    for blank in ("", "  "):
        rows, pending = gc.grade_card(card(ln), [], res(*SCORE, "srcA", SHA_A, kickoff=blank),
                                      res(*SCORE, "srcB", SHA_B))
        assert rows == [] and pending[0]["status"] == "KICKOFF_ONE_SOURCE"
    rows, pending = gc.grade_card(card(ln), [], *both(*SCORE))
    assert not pending and rows[0]["result"] == "W"
