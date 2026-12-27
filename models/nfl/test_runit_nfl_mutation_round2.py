"""NFL runner: prices, holds and input filling that could be broken unnoticed (mutation check, Dec 26 2026).
Made-up teams, scores and prices."""
import csv
import sys
from pathlib import Path
from statistics import NormalDist

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runit_nfl as R  # noqa: E402

PHI = NormalDist().cdf
imp = lambda o: 100 / (o + 100) if o > 0 else -o / (100 - o)
nv = lambda a, b: imp(a) / (imp(a) + imp(b))
pay = lambda o: o / 100 if o > 0 else 100 / -o


def game(**kw):
    return dict(dict(book="DK", away="NYJ", home="BUF", spread=-3.0, sp_a=-105, sp_h=-115, total=44.0, o=-112, u=-108, ml_a=150, ml_h=-170,
                     h1_spread=-1.5, h1_a=-120, h1_h=100, h1_total=21.5, h1_o=-105, h1_u=-115, h1_ml_a=120, h1_ml_h=-140), **kw)


def run(g=None, pts=(20.0, 24.0), base=None, **kw):
    g = g or game()
    b = {"NYJ@BUF": dict(dict(away_pts=pts[0], home_pts=pts[1], source="t", ratings_half_present=True), **(base or {}))}
    return R.run({"games": [g], **kw}, b)


def by(res, market, start):
    return next(r for r in res["rows"] if r["market"] == market and r["selection"].startswith(start))


# -- prices ---------------------------------------------------------------------------------------
def pmf(mu):
    sd, w = R.R2_DIST["sd_margin_fit_2016_2020"], R.R2_DIST["key_weights"]
    v = {k: (PHI((k + .5 - mu) / sd) - PHI((k - .5 - mu) / sd)) * w.get(str(abs(k)), 1) for k in range(-70, 71)}
    return {k: x / sum(v.values()) for k, x in v.items()}


def check(r, win, push, market):
    assert (r["model_p"], r["p_push"], r["market_p"]) == pytest.approx((win, push, market), abs=1e-12)
    assert r["p_push"] == pytest.approx(push, abs=1e-15)
    assert r["raw_ev"] == pytest.approx(win * pay(r["odds"]) - (1 - win - push))
    for w, field in ((.3, "blended_ev"), (0.0, "card_ev")):
        b = w * win + (1 - w) * market * (1 - push)
        assert r[field] == pytest.approx(b * pay(r["odds"]) - (1 - b - push)), field


@pytest.mark.parametrize("spread", [-3.0, -3.5, 3.0])
def test_spread_rows_against_the_key_number_table(spread):
    g = game(spread=spread, ml_a=-170, ml_h=150) if spread > 0 else game(spread=spread)
    res, p = run(g), pmf(4.0)
    need = -spread
    push = p[int(need)] if need == int(need) else 0.0
    check(by(res, "Spread", "BUF"), sum(v for k, v in p.items() if k > need), push, nv(-115, -105))
    check(by(res, "Spread", "NYJ"), sum(v for k, v in p.items() if k < need), push, nv(-105, -115))


@pytest.mark.parametrize("line", [44.0, 44.5, 41.0])
def test_total_rows_against_the_fitted_spread(line):
    res, sd = run(game(total=line), (22.0, 25.0)), R.R2_DIST["sd_total_fit_2016_2020"]
    half = .5 if line == int(line) else 0.0
    under, over = PHI((line - half - 47) / sd), 1 - PHI((line + half - 47) / sd)
    push = 1 - over - under if half else 0.0
    check(by(res, "Total", "Over"), over, push, nv(-112, -108))
    check(by(res, "Total", "Under"), under, push, nv(-108, -112))


def test_the_experimental_price_uses_its_own_weight_and_the_push():
    g = game(sp_h=110, sp_a=-130)
    res = run(g, (18.0, 23.0))
    r = by(res, "Spread", "BUF")
    b = .25 * r["model_p"] + .75 * r["market_p"] * (1 - r["p_push"])
    play = next(p for p in res["experimental_card"] if p["market"] == "Spread")
    assert play["experimental_ev"] == pytest.approx(b * 1.1 - (1 - b - r["p_push"])) and play["experimental_rank"] == r["experimental_rank"] == 1
    assert play["approved_stake_u"] == 0 and "card_ev" not in play


def test_pinned_run_settings():
    assert R.R2_CFG == {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
    c = R.DEFAULT_CONFIG
    assert (c["legacy_note_rounding"], c["approved_stake_u"], c["card_model_weight"], c["experimental_card_weight"], c["game_cap_u"]) == (False, 0, 0, .25, None)


# -- experimental card ----------------------------------------------------------------------------
def erow(sel, market, p=.6, mk=.5, odds=-110, **kw):
    return dict(dict(game="A@B", kind="game", market=market, selection=sel, odds=odds, model_p=p, market_p=mk, p_push=0.0, status=None,
                     policy_holds=[]), **kw)


@pytest.mark.parametrize("sel,kind,want", [
    ("Over 44", "game", "PTS|UP"), ("1H Over 21.5", "game", "PTS|UP"), ("Under 44", "game", "PTS|DOWN"), ("1H Under 21.5", "game", "PTS|DOWN"),
    ("BUF -3", "game", "SIDE|BUF"), ("BUF 1H ML", "game", "SIDE|BUF"), ("BUF TT Over 23.5", "game", "SIDE|BUF"),
    ("Joe Doe 50+ Rec Yds", "prop", "PROP|Joe Doe"), ("Joe Doe", "prop", "PROP|Joe Doe")])
def test_card_clusters(sel, kind, want):
    assert R._cluster({"game": "A@B", "selection": sel, "kind": kind}) == ("A@B", want)


def test_every_off_card_row_says_why_and_zero_ev_is_not_a_play():
    rows = [erow("A +3", "Spread", policy_holds=["X", "Y"]), erow("Over 44", "Total", status="filtered_contradicts_projection"),
            erow("Under 44", "Total", p=.5, odds=-110), erow("B ML", "Moneyline", p=.5, mk=.5, odds=100), erow("B -3", "Spread")]
    plays, held = R.experimental_card(rows, {}, .25)
    assert [r["experimental_withheld_reason"] for r in rows] == ["POLICY_HOLD: X;Y", "CONTRADICTS_PROJECTION", "NO_POSITIVE_BLENDED_EV",
                                                                 "NO_POSITIVE_BLENDED_EV", None]
    assert [p["selection"] for p in plays] == ["B -3"] and held == []


def test_ranks_run_from_one_and_the_cap_is_three_per_game():
    rows = [erow(s, m, p=p) for s, m, p in (("B -3", "Spread", .7), ("Over 44", "Total", .69), ("A +9", "Alt Spread", .68), ("Under 50", "Alt Total", .67))]
    plays, held = R.experimental_card(rows + [erow("C -1", "Spread", p=.66, game="C@D")], {}, .25)
    assert [(p["selection"], p["experimental_rank"]) for p in plays] == [("B -3", 1), ("Over 44", 2), ("A +9", 3), ("C -1", 4)]
    assert [w.split(":")[0] for _, w in held] == ["STACK_CAP_GAME"] and rows[1]["experimental_rank"] == 2


def test_the_other_side_of_the_quote_counts_for_the_price_scope():
    g = {"A@B": {"away": "A", "home": "B", "ml_a": 260, "ml_h": -150, "sp_a": 251, "sp_h": -150}}
    for row in (erow("B ML", "Moneyline", p=.8, mk=.6, odds=-150), erow("B -3", "Spread", p=.8, mk=.6, odds=-150)):
        assert R.experimental_card([row], g, .25)[0] == [] and len(R.experimental_card([row], {}, .25)[0]) == 1
    # an extra line has no main quote: its own two prices are the quote
    assert R.experimental_card([erow("B -7", "Alt Spread", p=.8, mk=.6, odds=-150, other_side_odds=260)], g, .25)[0] == []
    assert R.experimental_card([erow("B -7", "Alt Spread", p=.8, mk=.6, odds=255)], g, .25)[0] == []


# -- policy ---------------------------------------------------------------------------------------
def test_policy_gap_is_measured_given_no_push_and_signed_from_the_picked_side():
    g, r = game(), dict(kind="game", market="Spread", selection="BUF -3", model_p=.45, p_push=.1, market_p=.52, odds=-115, game="NYJ@BUF", pricing="R2_KEYWEIGHTED")
    c = R.policy_candidate(r, g, (20, 24), {"ratings_half_present": False})
    assert (c["p_model"], c["market_line"], c["model_line"], c["points_gap"]) == pytest.approx((.5, -3, -4, -1))
    assert c["ratings_half_present"] is False
    c = R.policy_candidate(dict(r, selection="NYJ +3"), g, (20, 24), None)
    assert (c["market_line"], c["model_line"], c["points_gap"], c["ratings_half_present"]) == (3, 4, 1, None)
    c = R.policy_candidate(dict(r, market="Total", selection="Over 44", p_push=None), g, (20, 27), None)
    assert (c["p_model"], c["points_gap"]) == (None, 3)              # no push chance on an R2 row is not a usable pair
    assert R.policy_candidate(dict(r, pricing=None), g, (20, 24), None)["p_model"] == .45       # not R2 priced: unchanged
    assert R.policy_candidate(r, g, (20, 24), None, r2=False)["p_model"] == .45                 # V3 run: unchanged
    assert "points_gap" not in R.policy_candidate(dict(r, market="Moneyline", selection="BUF ML"), g, (20, 27), None)
    assert "points_gap" not in R.policy_candidate(r, None, (20, 27), None)
    assert R.policy_candidate(dict(r, model_p=None), g, (20, 24), None)["p_model"] is None
    assert R.policy_candidate(dict(r, kind="prop", market="Rec Yds"), g, (20, 24), None)["market_family"] == "PROP"
    assert R.policy_candidate(dict(r, market="ALL"), g, (20, 24), None)["market_family"] == "ALL"


def test_a_six_point_gap_is_allowed_and_more_is_held_even_when_the_price_was_refused():
    at, over = run(pts=(20, 29.0)), run(pts=(20, 29.5))
    assert not [h for h in by(at, "Spread", "BUF")["policy_holds"] if "6PTS" in h]
    assert "NFL_GAP_HOLD_GT_6PTS" in by(over, "Spread", "BUF")["policy_holds"]
    bad = game(sp_a=-170, sp_h=-170)                               # not one real pair: refused, but its line still counts
    held = run(bad, (20, 29.5))
    assert by(held, "Spread", "BUF")["model_p"] is None and by(held, "Spread", "BUF")["policy_holds"] == ["NFL_GAP_HOLD_GT_6PTS"]
    assert by(held, "Spread", "BUF")["card_eligible"] is False and by(held, "Spread", "BUF")["policy"] is None
    assert "XMARKET_DEP_HOLD:SPREAD" in by(held, "Moneyline", "BUF")["policy_holds"]
    ok = run(bad, (20, 29.0))
    assert "policy_holds" not in by(ok, "Spread", "BUF") and "XMARKET_DEP_HOLD:SPREAD" not in by(ok, "Moneyline", "BUF")["policy_holds"]


def test_a_missing_ratings_half_is_flagged():
    flags = lambda res: by(res, "Spread", "BUF")["policy"]["general"]["flags"]
    assert "RATINGS_HALF_MISSING_LOW_CONFIDENCE" in flags(run(base={"ratings_half_present": False}))
    assert "RATINGS_HALF_MISSING_LOW_CONFIDENCE" not in flags(run())


def test_status_after_policy_is_card_or_hold_never_both():
    prow = lambda **kw: dict(dict(game="NYJ@BUF", kind="game", market="Spread", selection="BUF -3", odds=-115, model_p=.55, p_push=0.0, market_p=.52,
                                  blended_ev=.03, raw_ev=.05, status="on_card", qualifies=True, reject_reason=""), **kw)
    rows = [prow(), prow(market="Total", selection="Over 44", qualifies=False, status="below_2pct"),
            prow(market="Moneyline", selection="NYJ ML", model_p=.8, mk=.6, odds=150, market_p=.4)]
    assert R.apply_policy(rows, {"NYJ@BUF": game()}, {"NYJ@BUF": (20, 24)}, {}) is rows
    assert [(r["status"], r["card_eligible"], bool(r["policy_holds"])) for r in rows] == [
        ("on_card", True, False), ("below_2pct", False, False), ("policy_hold", False, True)]
    assert rows[2]["reject_reason"] == "GAP_HOLD_GT_12PP" and rows[1]["reject_reason"] == ""


def test_a_held_winner_frees_its_sibling_and_a_beaten_sibling_is_off():
    r = lambda sel, bev, holds=(), st="deduped_same_signal", q=False: dict(game="G", market="Spread", selection=sel, blended_ev=bev,
                                                                           policy_holds=list(holds), status=st, qualifies=q, reject_reason="", card_eligible=q)
    rows = [r("B -3", .05, ["H"], "policy_hold", True), r("B -4", .04), r("B -5", .03, (), "on_card", True), r("A +1", .02, ["H1", "H2"])]
    assert R.rededupe_after_holds(rows) is rows
    assert [(x["status"], x["qualifies"], x["card_eligible"]) for x in rows] == [
        ("policy_hold", True, False), ("on_card", True, True), ("deduped_same_signal", False, False), ("policy_hold", False, False)]
    assert rows[3]["reject_reason"] == "H1;H2"


def test_a_hold_reaches_dependent_markets_and_keeps_earlier_holds():
    r = lambda m, **kw: dict(dict(game="G", market=m, kind="game", model_p=.5, status="on_card", qualifies=True, card_eligible=True), **kw)
    rows = [r("Spread", policy_holds=["S"], status="policy_hold"), r("Moneyline", policy_holds=["M"]), r("Moneyline", policy_holds=None),
            r("Total", policy_holds=[]), r("Moneyline", game="H", policy_holds=[]), r("Moneyline", model_p=None), r("Rec Yds", kind="prop", qualifies=False, status="x")]
    assert R.apply_dependency_holds(rows) is rows
    assert [x.get("policy_holds") for x in rows] == [["S"], ["M", "XMARKET_DEP_HOLD:SPREAD"], ["XMARKET_DEP_HOLD:SPREAD"], [], [], None, ["XMARKET_DEP_HOLD:SPREAD"]]
    assert [x["card_eligible"] for x in rows] == [True, False, False, True, True, True, False]
    assert (rows[1]["reject_reason"], rows[6]["status"]) == ("M;XMARKET_DEP_HOLD:SPREAD", "x")


# -- forecasts ------------------------------------------------------------------------------------
ADJ = dict(game="NYJ@BUF", side="home", points=-3, source="s", reason="r")


@pytest.mark.parametrize("change,why", [
    ("x", "not_a_mapping"), ({"side": "HOME"}, "side"), ({"points": True}, "points"), ({"points": "3"}, "points"), ({"points": float("nan")}, "points"),
    ({"points": 21.5}, "points_out_of_range"), ({"points": -21.5}, "points_out_of_range"), ({"game": None}, "game"), ({"source": " "}, "source"), ({"reason": 7}, "reason")])
def test_adjustments_are_refused_by_name(change, why):
    a = change if isinstance(change, str) else dict(ADJ, **change)
    assert R.validate_adjustment(a) == "invalid_adjustment:" + why
    fc, audit = R.build_forecasts({"NYJ@BUF": {"away_pts": 20, "home_pts": 24}}, [a])
    assert fc == {"NYJ@BUF": (20, 24)} and audit["rejected"] == [{"adjustment": a, "reason": "invalid_adjustment:" + why}] and audit["applied"] == []


def test_good_adjustments_and_bad_base_rows():
    assert R.validate_adjustment(ADJ) == R.validate_adjustment(dict(ADJ, points=21)) == ""
    base = {"NYJ@BUF": {"away_pts": 20, "home_pts": 2}, "A@B": {"away_pts": None, "home_pts": 24}, "C@D": {"away_pts": 20, "home_pts": -1}}
    fc, audit = R.build_forecasts(base, [ADJ, dict(ADJ, game="A@B")])
    assert fc == {"NYJ@BUF": (20, 0)} and audit["final"]["NYJ@BUF"] == {"away_pts": 20, "home_pts": 0, "margin_home": -20, "total": 20}
    assert sorted(x["reason"] for x in audit["rejected"]) == ["adjustment_game_not_projected", "invalid_base_projection", "invalid_base_projection"]


COLS = ["game_id", "season", "week", "gameday", "gametime", "away_team", "home_team", "away_score", "home_score", "away_rest", "home_rest", "roof",
        "away_qb_id", "home_qb_id", "location"]


def history(tmp_path, rows):
    p = tmp_path / "games.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, COLS, restval="")
        w.writeheader()
        w.writerows(rows)
    return str(p)


def done(day, away="PIT", home="X", qb="q1", month=11, **kw):
    return dict(dict(gameday=f"2026-{month:02d}-{day:02d}", gametime="13:00", away_team=away, home_team=home, away_score=20, home_score=17, away_qb_id=qb, home_qb_id="h"), **kw)


NEXT = dict(gameday="2026-12-14", away_team="PIT", home_team="JAX", away_qb_id="q2", home_qb_id="j1", away_rest=8, home_rest=9)


def qb_new(tmp_path, rows, asof="2026-12-13T15:00:00Z"):
    return R.slate_inputs_from_history(history(tmp_path, rows + [NEXT]), [{"away": "PIT", "home": "JAX"}], asof)[0][0]["away_qb_new"]


def test_the_quarterback_flag_needs_three_games_a_new_name_and_a_listed_starter(tmp_path):
    assert qb_new(tmp_path, [done(d) for d in (1, 8)]) == 0 and qb_new(tmp_path, [done(d) for d in (1, 8, 15)]) == 1
    assert qb_new(tmp_path, [done(d, qb="q2") for d in (1, 8, 15)]) == 0
    old = NEXT["away_qb_id"]
    try:
        NEXT["away_qb_id"] = ""
        assert qb_new(tmp_path, [done(d) for d in (1, 8, 15)]) == 0
    finally:
        NEXT["away_qb_id"] = old


def test_the_quarterback_flag_reads_only_finished_earlier_games_in_the_last_eight(tmp_path):
    two = [done(d) for d in (1, 8)]
    assert qb_new(tmp_path, two + [done(15, home_score="")]) == 0 and qb_new(tmp_path, two + [done(15, away_score="")]) == 0
    assert qb_new(tmp_path, two + [done(13, month=12)]) == 0                                 # same day as the run
    assert qb_new(tmp_path, two + [done(20, month=12)]) == 0                                 # later than the run
    # nine old starts by q1, then five by q2: the last eight are q2's, the last nine are a tie or more for q1
    old, new = [done(d, month=9) for d in range(1, 6)], [done(d, qb="q2", month=10) for d in range(1, 6)]
    assert qb_new(tmp_path, old + new) == 0
    # the usual starter is the most frequent one, not the latest
    assert qb_new(tmp_path, [done(d) for d in (1, 8, 15)] + [done(22, qb="q2")]) == 1
    # eight games, exactly: q2 started the ninth back
    nine = [done(1, qb="q2", month=9)] + [done(d, qb="q2", month=10) for d in range(1, 5)] + [done(d) for d in range(1, 5)]
    assert qb_new(tmp_path, nine) == 0


def test_inputs_come_from_the_same_matchup_and_the_nearest_date(tmp_path):
    rows = [dict(NEXT, gameday="2026-12-28", away_rest=5), NEXT, dict(NEXT, away_team="CLE", gameday="2026-12-13", away_rest=1),
            dict(NEXT, home_team="TEN", gameday="2026-12-13", away_rest=2), dict(NEXT, gameday="2026-12-01", away_rest=3),
            dict(NEXT, gameday="2026-12-13", away_score=20, home_score=3, away_rest=4)]
    g = R.slate_inputs_from_history(history(tmp_path, rows), [{"away": "PIT", "home": "JAX"}], "2026-12-13T15:00:00Z")[0][0]
    assert (g["away_rest"], g["home_rest"]) == (8, 9)


def test_clocks_without_a_zone_are_refused(tmp_path):
    p = history(tmp_path, [NEXT])
    with pytest.raises(ValueError, match="timezone"):
        R.slate_inputs_from_history(p, [], "2026-12-13T15:00:00")
    with pytest.raises(ValueError, match="timezone"):
        R.validate_board_clocks({"asof_utc": "2026-12-13T15:00:00"}, "2026-12-13T15:00:00Z")


def test_what_the_rating_model_is_given(monkeypatch, tmp_path):
    import nfl_game_model as G
    seen = {}

    class Fake:
        def __init__(self, cfg):
            seen["cfg"] = cfg

        def fit(self, games, cut):
            seen["seasons"] = sorted({g["season"] for g in games})
            return self

        def project(self, g):
            seen[g["home_team"]] = g
            return None if g["home_team"] == "ZZZ" else {"away": -1.0, "home": 24.0}
    monkeypatch.setattr(G, "Model", Fake)
    monkeypatch.setattr(G, "load", lambda p: [dict(season=s, gameday=f"{s}-10-01") for s in range(2020, 2027)])
    monkeypatch.setattr(G, "qb_change_flags", lambda h: h)
    monkeypatch.setattr(R, "slate_inputs_from_history", lambda p, slate, asof: (slate, []))
    monkeypatch.setattr(R, "history_warnings", lambda *a: [])
    slate = [{"away": "A", "home": "B", "roof": "dome", "neutral": False}, {"away": "A", "home": "C", "roof": "outdoors", "neutral": True, "home_rest": 10, "away_rest": 4,
             "wind": 5, "temp": 40, "home_qb_new": 1}, {"away": "A", "home": "ZZZ", "neutral": False}]
    base, notes = R.r2_base_projections("x", slate, "2026-12-13T15:00:00Z")
    assert seen["cfg"] is R.R2_CFG and seen["seasons"] == [2023, 2024, 2025, 2026]
    b, c = seen["B"], seen["C"]
    assert (b["neutral"], b["indoor"], b["home_rest"], b["away_rest"], b["home_qb_new"], b["away_qb_new"]) == (False, True, 7, 7, 0, 0)
    assert (c["neutral"], c["indoor"], c["home_rest"], c["away_rest"], c["home_qb_new"], c["away_qb_new"]) == (True, False, 10, 4, 1, 0)
    assert base["A@B"] == {"away_pts": 0.0, "home_pts": 24.0, "source": "R2_2026-12-13T15:00:00Z", "ratings_half_present": True}
    assert set(base) == {"A@B", "A@C"} and "A@ZZZ: team not in history" in notes
    assert "A@B: defaulted home_rest,away_rest,wind,temp" in notes and not [n for n in notes if n.startswith("A@C")]
    monkeypatch.setattr(G, "load", lambda p: [])
    with pytest.raises(ValueError, match="no history"):
        R.r2_base_projections("x", slate, "2026-12-13T15:00:00Z")


# -- board clocks ---------------------------------------------------------------------------------
NOW, KO = "2026-11-29T17:00:00Z", "2026-11-29T18:00:00Z"
DG = dict(book="DK", away="NYJ", home="BUF", game_id="one", kickoff=KO, captured_at=NOW)
DP = dict(book="DK", game=["Jets", "Bills"], game_id="one", scheduled_start=KO, captured_at=NOW)
AB = {"Jets": "NYJ", "Bills": "BUF"}


def clocks(games=(DG,), props=(), extra=(), abbr=AB, **kw):
    R.validate_board_clocks(dict(dict(games=list(games), props=list(props), extra=list(extra), asof_utc=NOW), **kw), NOW, abbr)


def drop(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def test_good_dated_boards_pass():
    clocks(props=[DP, dict(DP, under=-110), drop(DP, "game_id")], extra=[dict(DP, game="NYJ@BUF")])
    R.validate_board_clocks(dict(games=[DG], props=[DP], asof_utc=NOW, abbr=AB), NOW)
    clocks(games=[drop(DG, "game_id"), drop(dict(DG, away="A", home="B"), "game_id")], props=[drop(DP, "game_id")])
    clocks(games=[dict(DG, scheduled_start=KO, market_sources={"spread": ["owner", NOW]})])
    clocks(games=[DG, "junk", dict(DG, book="FD", kickoff=NOW)])
    R.validate_board_clocks({"games": [{"book": "DK"}, dict(DG)]}, NOW, allow_undated=True)   # undated rows only when the caller says so


@pytest.mark.parametrize("kw,why", [
    (dict(asof_utc=KO), "cutoffs differ"), (dict(games=[{"book": "DK"}]), "lacks row timestamps"),
    (dict(games=[drop(DG, "captured_at")]), "incomplete"), (dict(games=[drop(DG, "kickoff")]), "incomplete"),
    (dict(games=[dict(DG, scheduled_start="2026-11-29T19:00:00Z")]), "conflicting"),
    (dict(games=[DG, dict(DG, game_id="two")]), "duplicate"), (dict(games=[DG, dict(DG, home="MIA")]), "duplicate"),
    (dict(props=[dict(DP, game="Jets@Bills")]), "invalid NFL prop matchup"), (dict(props=[dict(DP, game=["Jets", "Bills", "x"])]), "invalid NFL prop matchup"),
    (dict(props=[dict(DP, game_id="two")]), "mismatch"), (dict(extra=[dict(DP, game=["NYJ", "BUF"])]), "no matching"), (dict(extra=[dict(DP, game="A@B")]), "no matching"),
    (dict(games=[dict(DG, market_sources={"spread": ["owner"]})]), "market source"), (dict(games=[dict(DG, market_sources={"spread": ["owner", NOW, 1]})]), "market source"),
    (dict(games=[dict(DG, market_sources={"spread": "xy"})]), "market source"), (dict(games=[dict(DG, market_sources={"spread": ["owner", KO]})]), "market source")])
def test_bad_dated_boards_are_refused_by_name(kw, why):
    with pytest.raises(ValueError, match=why):
        clocks(**kw)


@pytest.mark.parametrize("weight", [0.0, 0.3, 1.0])
def test_card_ev_blends_model_and_market_and_refunds_the_push(weight):
    r = dict(odds=-110, model_p=.55, market_p=.5, p_push=.04)
    win = weight * .55 + (1 - weight) * .5 * .96
    assert R.rank([r], weight)[0]["card_ev"] == pytest.approx(win * (100 / 110) - (1 - win - .04))
