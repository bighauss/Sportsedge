import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d2_board as B  # noqa: E402
import drive_sim as D  # noqa: E402


def sim(h, a):  # per-quarter points + OT slot
    return {"pts": [h + [0], a + [0]], "path": [], "first": None, "ot": False}


SIMS = [sim([7, 7, 3, 7], [3, 3, 7, 0])] * 3 + [sim([0, 3, 0, 7], [7, 7, 7, 7])]  # home +11 x3, home -18 x1


def row(**k):
    base = {"home": "KC", "away": "LV", "period": "FG", "side": "home", "line": "", "price_a": "-110", "price_b": "-110"}
    base.update(k)
    return base


def run(rows, f=lambda h, a: SIMS):
    return B.price_board(rows, f)


def test_spread_and_ev():
    (p,), s = run([row(market="spread", line="-10.5")])
    assert s == [] and p["p_a"] == 0.75 and p["p_b"] == 0.25 and p["market_a"] == 0.5
    assert abs(p["ev_a"] - (0.75 * (100 / 110) - 0.25)) < 1e-3


def test_moneyline_away_side():
    (p,), _ = run([row(market="moneyline", side="away")])
    assert p["p_a"] == 0.25 and p["p_push"] == 0


def test_total_whole_line_push():
    (p,), _ = run([row(market="total", line="37")])  # home win sims total 37
    assert p["p_push"] == 0.75 and p["p_a"] == 0.25


def test_period_team_total():
    (p,), _ = run([row(market="team_total", period="1H", line="13.5")])
    assert p["p_a"] == 0.75


def test_unsupported_and_bad_price_and_nodata():
    def nod(h, a):
        raise D.NoData("NO_DATA: x")
    _, s = run([row(market="player_period_props"), row(market="spread", line="-3", price_a="50")])
    assert [x["reason"][:8] for x in s] == ["NO_MODEL", "PRICE_IN"]
    p, s = run([row(market="spread", line="-3")], nod)
    assert p == [] and s[0]["reason"] == "NO_DATA: x"


def test_sims_cached_per_game():
    calls = []
    run([row(market="spread", line="-3"), row(market="total", line="40")], lambda h, a: calls.append(1) or SIMS)
    assert len(calls) == 1


def test_q4_includes_ot_per_dk_rule():
    o = {"pts": [[0, 0, 0, 7, 3], [0, 0, 0, 7, 0]]}
    assert D.period_points(o, 0, "Q4") == 10
    assert D.period_points(o, 0, "Q4", ot_in_2h=False) == 7


def test_bad_board_rows_skip_without_contaminating_valid_rows():
    cases = [
        (row(market="spread", line="-3", price_a="nan"), "PRICE_INVALID"),
        (row(market="spread", line="-3", price_b="inf"), "PRICE_INVALID"),
        (row(market="spread", line="-3", price_a="+110.5"), "PRICE_INVALID"),
        (row(market="spread", line="nan"), "LINE_INVALID"),
        (row(market="total", line="inf"), "LINE_INVALID"),
        (row(market="spread", line=""), "LINE_INVALID"),
        (row(market="moneyline", side=""), "SIDE_INVALID"),
        (row(market="team_total", line="20.5", side="game"), "SIDE_INVALID"),
    ]
    for bad, reason in cases:
        priced, skipped = run([bad, row(market="moneyline")])
        assert len(priced) == 1 and len(skipped) == 1, bad
        assert skipped[0]["reason"] == reason, bad


def test_selection_markets_two_and_one_sided():
    sims = [sim([7, 7, 3, 7], [3, 3, 7, 0])] * 3 + [sim([0, 3, 0, 7], [7, 7, 7, 7])]
    rows = [row(market="winning_margin", side="home", selection="yes", params="lo=7;hi=13", price_a="300", price_b=""),
            row(market="odd_even", side="", selection="odd", price_a="-110", price_b="-110"),
            row(market="race_to", side="", selection="home", params="points=10", price_a="-150", price_b=""),
            row(market="halftime_fulltime", side="", selection="home/home", price_a="150", price_b="")]
    p, s = B.price_board(rows, lambda h, a: sims)
    assert s == [] and len(p) == 4
    wm = p[0]
    assert wm["p_a"] == 0.75 and wm["price_b"] == "" and wm["ev_b"] is None
    assert abs(wm["ev_a"] - (0.75 * 4.0 - 1)) < 1e-4 and abs(wm["market_a"] - 0.25 / 1.045) < 1e-4
    assert p[1]["p_a"] == 0.75 and p[1]["market_a"] == 0.5


def test_selection_unknown_is_no_model():
    sims = [sim([7, 0, 0, 0], [0, 0, 0, 0])]
    p, s = B.price_board([row(market="odd_even", side="", selection="purple", price_a="100", price_b="")], lambda h, a: sims)
    assert p == [] and s[0]["reason"].startswith("SELECTION_INVALID")


def _engine_f(monkeypatch, codes=("LA", "BBB")):
    import test_drive_sim as T
    raw = T._pbp([T._toy_game(f"2026_{i:02d}_{codes[1]}_{codes[0]}", f"2026-09-{i + 1:02d}", *codes) for i in range(1, 6)])
    games = sorted(D.parse_pbp(raw).values(), key=lambda g: g["date"])
    for g in games:
        g["neutral"], g["final"], g["season"] = False, True, 2026
    monkeypatch.setattr(D, "load_games", lambda wh, freeze, seasons: games)
    return B.engine_sims(None, "2026-12-13T17:00:00Z", 2026, 50, 1, json.loads((Path(B.HERE) / "params.json").read_text())["params"])


def test_board_team_without_history_is_no_data_not_league_average(monkeypatch):
    f = _engine_f(monkeypatch)
    p, s = run([row(home="LA", away="ZZZ", market="spread", line="-3")], f)
    assert p == [] and s[0]["reason"].startswith("NO_DATA") and "ZZZ" in s[0]["reason"]


def test_board_dk_alias_maps_to_warehouse_code(monkeypatch):
    f = _engine_f(monkeypatch)
    assert f("LAR", "BBB") == f("LA", "BBB")

# Separate special-market rows must not be silently coerced into another offer.
def _special_sims():
    s = sim([7, 7, 3, 7], [3, 3, 7, 0])
    s.update(pass_yds=[180, 160], rush_yds=[100, 80])
    return [s]


def test_special_market_rejects_malformed_or_ambiguous_identity():
    cases = [
        (row(market="team_yards", period="Q1", line="280", selection="over"), "NO_MODEL"),
        (row(market="team_yards", line="280", selection="push"), "SELECTION_INVALID"),
        (row(market="team_yards", line="280", selection="", side="home"), "SELECTION_INVALID"),
        (row(market="team_yards", line="280", selection="over", side=""), "SIDE_INVALID"),
        (row(market="odd_even", period="1H", selection="odd"), "NO_MODEL"),
        (row(market="winning_margin", selection="yes", params="lo=7"), "PARAMS_INVALID"),
        (row(market="winning_margin", selection="yes", params="lo=7;hi=13;period=1H"), "PARAMS_INVALID"),
        (row(market="winning_margin", selection="yes", params="lo=7;lo=8;hi=13"), "PARAMS_INVALID"),
        (row(market="winning_margin", selection="yes", params="lo=nan;hi=13"), "PARAMS_INVALID"),
        (row(market="winning_margin", selection="yes", params="lo=13;hi=7"), "PARAMS_INVALID"),
        (row(market="winning_margin", selection="yes", params="lo=7;hi=13", side=""), "SIDE_INVALID"),
        (row(market="reach_x", selection="yes", params="points=10;mode=typo"), "PARAMS_INVALID"),
        (row(market="race_to", selection="home", params="points=-1", price_b=""), "PARAMS_INVALID"),
        (row(market="exact_score", selection="yes", params="home=24;away=13.5"), "PARAMS_INVALID"),
        (row(market="three_way", selection="win", price_b="-110"), "MULTIWAY_COMPLEMENT_UNVERIFIED"),
        (row(market="both_halves", selection="yes", side="", params="mode=win"), "SIDE_INVALID"),
        (row(market="highest_scoring_half", selection="1H"), "MULTIWAY_COMPLEMENT_UNVERIFIED"),
    ]
    for bad, reason in cases:
        p, s = run([bad, row(market="moneyline")], lambda h, a: _special_sims())
        assert len(p) == len(s) == 1, (bad, p, s)
        assert s[0]["reason"].startswith(reason), (bad, s)
        assert s[0]["selection"] == bad.get("selection")
        assert s[0]["params"] == bad.get("params")


def test_special_market_valid_stat_push_and_multiway_single_selection():
    valid = [
        row(market="team_yards", line="280", selection="over"),
        row(market="three_way", selection="draw", price_b=""),
        row(market="exact_score", selection="yes", params="home=24;away=13", price_b=""),
    ]
    p, s = run(valid, lambda h, a: _special_sims())
    assert not s and len(p) == 3
    assert (p[0]["p_a"], p[0]["p_b"], p[0]["p_push"]) == (0.0, 0.0, 1.0)
    assert p[1]["ev_b"] is None and p[1]["p_a"] == 0.0
    assert p[2]["p_a"] == 1.0


# Neutral-site challenger: off by default (production unchanged), schedule-driven when on.
def _engine_f_venues(monkeypatch, venues):
    seen = []
    real = D.Engine.context

    def spy(self, home, away, neutral, season):
        seen.append(neutral)
        return real(self, home, away, neutral, season)
    monkeypatch.setattr(D.Engine, "context", spy)
    _engine_f(monkeypatch)  # installs the toy warehouse games
    f = B.engine_sims(None, "2026-12-13T17:00:00Z", 2026, 50, 1,
                      json.loads((Path(B.HERE) / "params.json").read_text())["params"], venues)
    return f, seen


def test_production_default_keeps_neutral_false(monkeypatch):
    f, seen = _engine_f_venues(monkeypatch, None)
    f("LA", "BBB")
    assert seen[-1] is False


def test_challenger_uses_schedule_neutral_flag_and_changes_sims(monkeypatch):
    f_neutral, seen = _engine_f_venues(monkeypatch, {("LA", "BBB"): True})
    neutral_sims = f_neutral("LA", "BBB")
    assert seen[-1] is True
    f_home, _ = _engine_f_venues(monkeypatch, {("LA", "BBB"): False})
    assert f_home("LA", "BBB") == _engine_f(monkeypatch)("LA", "BBB")  # False == production
    assert neutral_sims != f_home("LA", "BBB")


def test_challenger_fails_closed_when_game_not_on_schedule(monkeypatch):
    f, _ = _engine_f_venues(monkeypatch, {("BBB", "LA"): False})  # reversed orientation only
    p, s = run([row(home="LA", away="BBB", market="spread", line="-3")], f)
    assert p == [] and s[0]["reason"].startswith("NO_DATA") and "not on the 2026 schedule" in s[0]["reason"]


def test_schedule_venues_reads_season_and_location(monkeypatch):
    csv_text = ("game_id,season,gameday,home_team,away_team,location\n"
                "2026_22_SEA_NE,2026,2027-02-14,NE,SEA,Neutral\n2026_16_HOU_PHI,2026,2026-12-20,PHI,HOU,Home\n"
                "2025_22_KC_PHI,2025,2026-02-08,PHI,KC,Neutral\n"
                "2026_05_LA_JAX,2026,2026-10-11,JAX,LA,Neutral\n2026_19_LA_JAX,2026,2027-01-16,JAX,LA,Home\n")
    monkeypatch.setattr(D.WH, "as_of", lambda wh, table, t: (None, csv_text.encode()))
    assert B.schedule_venues(None, "2026-12-13T17:00:00Z", 2026) == {
        ("NE", "SEA"): True, ("PHI", "HOU"): False, ("JAX", "LA"): False}   # October's neutral game is over
    assert B.schedule_venues(None, "2026-10-10T17:00:00Z", 2026)[("JAX", "LA")] is True
    # 00:30Z on Dec 21 is still Dec 20 in the US: that night's game is found
    assert B.schedule_venues(None, "2026-12-21T00:30:00Z", 2026)[("PHI", "HOU")] is False
    monkeypatch.setattr(D.WH, "as_of", lambda wh, table, t: (None, csv_text.replace("PHI,HOU,Home", "PHI,HOU,").encode()))
    assert ("PHI", "HOU") not in B.schedule_venues(None, "2026-12-13T17:00:00Z", 2026)
    no_col = csv_text.replace(",location", ",stadium")
    monkeypatch.setattr(D.WH, "as_of", lambda wh, table, t: (None, no_col.encode()))
    try:
        B.schedule_venues(None, "2026-12-13T17:00:00Z", 2026)
        assert False, "a missing location column must not read as non-neutral"
    except D.NoData as e:
        assert "location" in str(e)
    monkeypatch.setattr(D.WH, "as_of", lambda wh, table, t: None)
    try:
        B.schedule_venues(None, "2026-12-13T17:00:00Z", 2026)
        assert False, "missing schedule must fail closed"
    except D.NoData as e:
        assert "schedules" in str(e)
