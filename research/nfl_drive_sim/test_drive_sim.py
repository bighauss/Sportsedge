"""Synthetic-fixture tests for D2 (no real data, no prices)."""
import csv
import io
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive_sim as D  # noqa: E402
import d2_fit_eval as F  # noqa: E402

REPO = HERE.parents[1]
COLS = ["game_id", "home_team", "away_team", "season_type", "game_date", "qtr", "posteam", "fixed_drive",
        "fixed_drive_result", "game_seconds_remaining", "total_home_score", "total_away_score", "play_type",
        "yards_gained", "first_down", "kick_distance", "field_goal_result"]


def _pbp(games):
    """games: list of (gid, home, away, date, drives); drive = (posteam, result, qtr, gsr, home, away, plays)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLS)
    for gid, h, a, date, drives in games:
        for i, (pos, res, q, gsr, hs, as_, plays) in enumerate(drives, 1):
            for j, (pt, yds, fd, kd, fgr) in enumerate(plays):
                last = j == len(plays) - 1
                w.writerow([gid, h, a, "REG", date, q, pos, i, res, gsr - 30 * j,
                            hs if last else "", as_ if last else "", pt, yds, fd, kd, fgr])
    return buf.getvalue().encode()


def _toy_game(gid, date, h="AAA", a="BBB"):
    drives = [
        (h, "Touchdown", 1, 3600, 7, 0, [("run", 10, 1, "", ""), ("pass", 20, 1, "", "")]),
        (a, "Field goal", 1, 3300, 7, 3, [("pass", 30, 1, "", ""), ("field_goal", 0, 0, 45, "made")]),
        (h, "Punt", 2, 2400, 7, 3, [("run", 2, 0, "", ""), ("punt", 0, 0, 50, "")]),
        (a, "End of half", 2, 1850, 7, 3, [("pass", 5, 0, "", "")]),
        (h, "Turnover", 3, 1800, 7, 3, [("pass", 0, 0, "", "")]),
        (a, "Touchdown", 4, 600, 7, 10, [("run", 40, 1, "", "")]),
    ]
    return (gid, h, a, date, drives)


def test_parse_points_quarters_and_stats():
    g = D.parse_pbp(_pbp([_toy_game("2019_01_BBB_AAA", "2019-09-08")]))["2019_01_BBB_AAA"]
    assert [d["cat"] for d in g["drives"]] == ["TD", "FG", "PUNT", "EOH", "TO", "TD"]
    o = D.actual_outcome(g)
    assert o["pts"] == [[7, 0, 0, 0, 0], [3, 0, 0, 7, 0]]
    assert o["fgm"] == [0, 1] and o["fg_long"] == [0, 45]
    assert o["turnovers"] == [1, 0] and o["punts"] == [1, 0]
    assert o["pass_yds"] == [20, 35] and o["rush_yds"] == [12, 40]
    assert o["first"] == (0, "TD")
    assert g["drives"][3]["state"] == "eoh"
    assert g["drives"][0]["elapsed"] == 300


def test_missing_column_is_no_data():
    raw = b"game_id,qtr\nx,1\n"
    with pytest.raises(D.NoData):
        D.parse_pbp(raw)


def _games(n_dates=12):
    raw = _pbp([_toy_game(f"2019_{i:02d}_BBB_AAA", f"2019-09-{i + 1:02d}") for i in range(1, n_dates)] +
               [_toy_game(f"2019_{i:02d}_DDD_CCC", f"2019-09-{i + 1:02d}", "CCC", "DDD") for i in range(1, n_dates)])
    gs = D.parse_pbp(raw)
    for g in gs.values():
        g["neutral"] = False
    return sorted(gs.values(), key=lambda x: (x["date"], x["game_id"]))


def test_walk_forward_sees_only_strictly_earlier_dates():
    games = _games()
    seen = []

    def f(eng, g):
        seen.append((g["date"], eng.n_games, eng.last_date))
    F.walk(games, {}, f)
    for date, n, last in seen:
        assert last < date or n == 0
        assert n == 2 * sum(1 for d, _, _ in seen if d < date) // 2  # two games per earlier date
    eng = D.Engine()
    eng.add_game(games[5])
    with pytest.raises(ValueError):
        eng.add_game(games[0])


def test_empty_engine_fails_closed():
    with pytest.raises(D.NoData):
        D.Engine().context("AAA", "BBB", False, 2019)


def _ctx():
    eng = D.Engine()
    for g in _games():
        eng.add_game(g)
    return eng.context("AAA", "BBB", False, 2019)


def test_rates_normalized_and_sim_seeded_deterministic():
    ctx = _ctx()
    for team in ("AAA", "BBB"):
        assert abs(sum(ctx["rates"][team].values()) - 1) < 1e-9
    a = D.simulate(ctx, 200, 7, "both_possess")
    b = D.simulate(ctx, 200, 7, "both_possess")
    assert a == b
    assert D.game_seed("g", 1) == D.game_seed("g", 1) != D.game_seed("g", 2)
    for o in a:
        assert sum(o["pts"][0]) == D.period_points(o, 0, "FG")
        assert o["pts"][0][4] + o["pts"][1][4] == 0 or o["ot"]
        if not o["ot"]:
            assert sum(o["pts"][0]) != sum(o["pts"][1])


def _ot_ctx(cat_home, cat_away, pts=7):
    """Deterministic context: each team's every drive has the given outcome; elapsed 100s."""
    rec = {"off_pts": pts, "def_pts": 0, "pass_yds": 0, "rush_yds": 0, "first_downs": 0, "fg_dist": 30, "fg_made": 1}
    tab = {}
    for t, c in (("H", cat_home), ("A", cat_away)):
        for st in D.STATES:
            tab[(t, st)] = [(1.0, c)]
    pools = {(t, c): ([], [rec], 0.0) for t in ("H", "A") for c in D.CATS}
    return {"home": "H", "away": "A", "table": tab, "pools": pools,
            "elapsed": {(c, s): [100.0] for c in D.CATS for s in D.STATES},
            "fg_make": {b: 1.0 for b in range(15)}, "rates": {}}


def test_overtime_rules():
    # both teams always score TDs -> regulation can tie; OT behavior differs by rule
    ctx = _ot_ctx("TD", "TD")
    old = D.simulate(ctx, 50, 3, "modified_sudden_death")
    new = D.simulate(ctx, 50, 3, "both_possess")
    for o in old:
        if o["ot"]:
            assert o["pts"][0][4] + o["pts"][1][4] == 7     # opening TD ends it
    for o in new:
        if o["ot"]:
            assert o["pts"][0][4] + o["pts"][1][4] >= 14    # both possess
    # nobody scores -> OT reached every time, tie when OT clock expires
    z = D.simulate(_ot_ctx("PUNT", "PUNT", 0), 20, 1, "both_possess")
    assert all(o["ot"] and sum(o["pts"][0]) == sum(o["pts"][1]) == 0 for o in z)
    assert D.ot_rule(2024) == "modified_sudden_death" and D.ot_rule(2025) == "both_possess"


def test_pricing_consistency():
    sims = D.simulate(_ctx(), 400, 11, "both_possess")
    for per in ("FG", "1H", "2H", "Q1", "Q4"):
        t = D.price(sims, "total", period=per, line=10.5)
        assert abs(t["over"] + t["under"] - 1) < 1e-9 and t["push"] == 0
        h = D.price(sims, "spread", period=per, side="home", line=-3.5)
        aw = D.price(sims, "spread", period=per, side="away", line=3.5)
        assert abs(h["cover"] - aw["lose"]) < 1e-9
        tw = D.price(sims, "three_way", period=per)
        assert abs(sum(tw.values()) - 1) < 1e-9
    w = D.price(sims, "moneyline")
    assert w["tie"] == sum(1 for o in sims if sum(o["pts"][0]) == sum(o["pts"][1])) / len(sims)
    assert abs(sum(D.price(sims, "highest_scoring_quarter").values()) - 1) < 1e-9
    assert abs(sum(D.price(sims, "race_to", points=10).values()) - 1) < 1e-9
    assert abs(sum(D.price(sims, "first_score_method").values()) - 1) < 1e-9
    wm = D.price(sims, "winning_margin", side="home", lo=1, hi=200)["p"]
    assert abs(wm - w["win"]) < 1e-9
    assert D.price(sims, "team_yards", side="game", line=0.5)["over"] > 0
    assert D.price(sims, "fg_made", period="1H", line=0.5)["status"] == "NO_MODEL"


def test_unsupported_is_no_model():
    sims = D.simulate(_ctx(), 10, 1, "both_possess")
    for m in ("player", "anytime_td", "period_scoring_specials"):  # exact_score/odd_even modelled since Dec 13
        r = D.price(sims, m)
        assert r["status"] == "NO_MODEL" and r["reason"].startswith("NO_MODEL")
    assert D.price([], "total", line=40.5)["status"] == "NO_DATA"
    assert D.price(sims, "total", period="Q7", line=1)["status"] == "NO_MODEL"


def test_registry_game_and_period_rows_inventoried():
    rows = list(csv.DictReader(open(REPO / "sportsedge/registry/market_registry.csv")))
    nfl = [r for r in rows if r["sport"] == "NFL" and r["section"] in ("game", "period (halves, quarters)")]
    assert nfl
    for r in nfl:
        key = D.REGISTRY_MAP[(r["section"], r["family"])]
        assert key in D.NO_MODEL or key in {"moneyline", "spread", "total", "team_total", "winning_margin",
                                            "three_way", "highest_scoring_half", "highest_scoring_quarter",
                                            "overtime", "race_to", "odd_even", "reach_x", "halftime_fulltime",
                                            "both_halves", "exact_score"}


def test_load_games_reads_only_through_as_of(tmp_path):
    raw = _pbp([_toy_game("2019_01_BBB_AAA", "2019-09-08")])
    sch = b"game_id,location,home_score,away_score\n2019_01_BBB_AAA,Neutral,7,10\n"
    D.WH.capture("pbp_2019", raw, "2026-12-13T01:00:00Z", "u", tmp_path)
    D.WH.capture("schedules", sch, "2026-12-13T01:00:00Z", "u", tmp_path)
    gs = D.load_games(tmp_path, "2026-12-13T02:00:00Z", [2019])
    assert gs[0]["neutral"] and gs[0]["final"] == (7, 10)
    with pytest.raises(D.NoData):
        D.load_games(tmp_path, "2026-12-13T00:30:00Z", [2019])   # capture not yet observed
    rec = json.loads((tmp_path / "receipts.jsonl").read_text().splitlines()[0])
    (tmp_path / rec["file"]).write_bytes(raw + b"x")
    with pytest.raises(D.WH.Reject):
        D.load_games(tmp_path, "2026-12-13T02:00:00Z", [2019])


def test_eval_helpers():
    assert F.mid_pit([1, 2, 3, 4], 2) == 0.375
    assert F.coverage([0.5, 0.01])["0.5"] == 0.5
    pm = F.empirical_pmf([0, 0, 1], range(0, 3))
    assert abs(sum(pm.values()) - 1) < 1e-9
    lo, hi = F.boot_ci([1.0, -1.0, 0.5, 0.0], 1, b=200)
    assert lo <= hi


def test_shadow_drive_identity_does_not_change_draws():
    ctx = _ctx()
    normal = D.simulate(ctx, 40, 12014, "both_possess")
    shadow = D.simulate(ctx, 40, 12014, "both_possess", trace_sources=True)
    assert len(shadow) == len(normal)
    assert [{k: v for k, v in o.items() if k != "drive_source_trace"} for o in shadow] == normal
    assert any(x["source"] for o in shadow for x in o["drive_source_trace"])
    assert all(x["team_index"] in (0, 1) and type(x["clock_clipped"]) is bool
               for o in shadow for x in o["drive_source_trace"])
    # Only explicitly observed source rows have a historical drive key.
    assert all(x["source"][0].startswith("2019_") and x["source"][1] in {"AAA", "BBB", "CCC", "DDD"}
               for o in shadow for x in o["drive_source_trace"] if x["source"] is not None)


def test_shadow_trace_carries_effective_clock_and_exact_scoring_delta():
    for outcome in D.simulate(_ctx(), 40, 12014, "both_possess", trace_sources=True):
        total = [0, 0]
        for item in outcome["drive_source_trace"]:
            assert 0 < item["effective_elapsed"] <= item["clock_available"]
            assert item["category"] in D.CATS
            team = item["team_index"]
            total[team] += item["offense_points"]
            total[1-team] += item["opponent_points"]
        assert total == list(map(sum, outcome["pts"]))
