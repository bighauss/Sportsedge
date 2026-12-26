import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edge_audit as A  # noqa: E402


def sim(h, a):
    return {"pts": [[h, 0, 0, 0, 0], [a, 0, 0, 0, 0]]}


def test_spread_sides_push_and_novig():
    g = {"final": (24, 21)}
    sims = [sim(24, 20), sim(20, 24), sim(24, 21), sim(30, 10)]
    mk = {"market": "spread", "line": 3.0, "price_home": -110, "price_away": -110}
    home, away = A.side_rows(g, sims, mk)
    assert home[1] == 0.5 and home[5] == 0.25 and away[1] == 0.25  # >3: 2 of 4; ==3: 1 of 4
    assert abs(home[2] - 0.5) < 1e-9
    assert home[4] is None and away[4] is None  # 24-21 pushes at 3


def test_total_result_and_buckets():
    g = {"final": (30, 20)}
    sims = [sim(30, 20)] * 3 + [sim(10, 10)]
    over, under = A.side_rows(g, sims, {"market": "total", "line": 44.5, "price_over": -110, "price_under": -110})
    assert over[4] is True and under[4] is False and over[1] == 0.75
    rows = [{"edge": 0.25, "model_p": 0.75, "market_p": 0.5, "price": -110, "won": True},
            {"edge": 0.25, "model_p": 0.75, "market_p": 0.5, "price": -110, "won": False}]
    top = [b for b in A.summarize(rows) if b["edge_bucket"] == "0.15-1.00"][0]
    assert top["n"] == 2 and top["actual_win_rate"] == 0.5 and abs(top["roi_per_bet"] - (-0.0455)) < 1e-3


def test_consensus_audit_uses_verified_freeze_not_latest(tmp_path):
    url = A.D.WH.catalog([])["schedules"]
    header = b"game_id,spread_line,home_spread_odds,away_spread_odds,total_line,over_odds,under_odds\n"
    old = header + b"g,3,-110,-110,44.5,-110,-110\n"
    later = header + b"g,7,-110,-110,48.5,-110,-110\n"
    r = A.D.WH.capture("schedules", old, "2026-12-13T12:00:00Z", url, tmp_path)
    A.D.WH.capture("schedules", later, "2026-12-13T13:00:00Z", url, tmp_path)
    cut = "2026-12-13T13:00:00Z"
    assert A.load_market(tmp_path, cut)["g"][0]["line"] == 3
    (tmp_path / r["file"]).write_bytes(later)
    try:
        A.load_market(tmp_path, cut)
    except A.D.WH.Reject:
        pass
    else:
        raise AssertionError("tampered selected schedule accepted")


def test_binary_comparison_conditions_on_no_push():
    # 2 wins, 1 loss, 1 push: binary model probability is 2/3, not .5.
    g = {"final": (24, 20)}
    sims = [sim(24, 20), sim(20, 24), sim(24, 21), sim(30, 10)]
    mk = {"market": "spread", "line": 3, "price_home": -110, "price_away": -110}
    rows = A.binary_rows(g, sims, mk)
    assert abs(rows[0][1] - 2/3) < 1e-12
    assert abs(rows[1][1] - 1/3) < 1e-12
    assert rows[0][4] is True
    assert A.binary_rows(g, [sim(24, 21)], mk) == []


def test_paired_bootstrap_uses_games_not_sides():
    rows = []
    for i in range(30):
        for market in ("spread", "total"):
            rows.append({"game_id": str(i), "market": market, "side": "home" if market == "spread" else "over",
                         "model_p": .75, "market_p": .5, "won": True})
    report = A.paired_binary_scores(rows, seed=3, reps=100)
    assert report["games"] == 30 and report["n"] == 60
    assert abs(report["brier_diff"] + .1875) < 1e-10
    assert report["brier_diff_ci95"] == [-.1875, -.1875]
    assert A.paired_binary_scores(rows[:2], seed=3, reps=100)["brier_diff_ci95"] is None


def test_invalid_quote_is_not_truncated_or_scored(tmp_path):
    url = A.D.WH.catalog([])["schedules"]
    header = b"game_id,spread_line,home_spread_odds,away_spread_odds,total_line,over_odds,under_odds\n"
    raw = header + b"fractional,3,-110.5,-110,44.5,-110,-110\nzero,3,0,-110,44.5,-110,-110\nnan,nan,-110,-110,44.5,-110,-110\nvalid,3,-110,-110,44.5,-110,-110\n"
    A.D.WH.capture("schedules", raw, "2026-12-13T12:00:00Z", url, tmp_path)
    assert list(A.load_market(tmp_path, "2026-12-13T13:00:00Z")) == ["valid"]


def test_audit_matches_board_pricer_including_ot():
    import d2_board
    sims = [sim(20, 20), sim(24, 21), sim(20, 24)]
    sims[0]["pts"][0][4] = 6
    mk = {"market": "spread", "line": 3, "price_home": -110, "price_away": -110}
    a, b = A.side_rows({"final": (26, 20)}, sims, mk)
    priced, skipped = d2_board.price_board(
        [{"home": "GB", "away": "BUF", "market": "spread", "period": "FG",
          "side": "home", "line": -3, "price_a": -110, "price_b": -110}],
        lambda *_: sims)
    assert not skipped
    assert abs(a[1] - priced[0]["p_a"]) < .0001
    assert abs(b[1] - priced[0]["p_b"]) < .0001
    assert abs(a[5] - priced[0]["p_push"]) < .0001


def test_run_archived_fixture_through_actual_walk_and_pricing(tmp_path):
    # Deliberately synthetic archive, not historical provider evidence.
    from csv import writer
    from io import StringIO
    wh = A.D.WH
    cat = wh.catalog(range(2019, 2027))
    obs, cut = "2026-12-13T12:00:00Z", "2026-12-13T13:00:00Z"
    games = [("2019_01_BBB_AAA", "2019-09-08"), ("2025_01_BBB_AAA", "2025-09-07")]
    schedule = b"game_id,home_score,away_score,location,spread_line,home_spread_odds,away_spread_odds,total_line,over_odds,under_odds\n"
    for gid, _ in games:
        schedule += f"{gid},7,3,Home,3,-110,-110,9.5,-110,-110\n".encode()
    wh.capture("schedules", schedule, obs, cat["schedules"], tmp_path)
    for year in range(2019, 2027):
        buf = StringIO()
        w = writer(buf)
        w.writerow(["game_id","home_team","away_team","season_type","game_date","qtr","posteam","fixed_drive",
                    "fixed_drive_result","game_seconds_remaining","total_home_score","total_away_score",
                    "play_type","yards_gained","first_down","kick_distance","field_goal_result"])
        for gid, dt in games:
            if gid.startswith(str(year)):
                w.writerow([gid,"AAA","BBB","REG",dt,1,"AAA",1,"Touchdown",3600,7,0,"run",20,1,"",""])
                w.writerow([gid,"AAA","BBB","REG",dt,1,"BBB",2,"Field goal",3300,7,3,"field_goal",0,0,35,"made"])
                w.writerow([gid,"AAA","BBB","REG",dt,2,"AAA",3,"Punt",2100,7,3,"punt",0,0,45,""])
                w.writerow([gid,"AAA","BBB","REG",dt,4,"BBB",4,"End of half",60,7,3,"pass",1,0,"",""])
        key = f"pbp_{year}"
        wh.capture(key, buf.getvalue().encode(), obs, cat[key], tmp_path)
    rep = A.run(tmp_path, cut, 100, 7)
    assert rep["attempted"]["games"] == 1
    assert rep["attempted"]["missing_consensus_games"] == 0
    assert rep["paired_binary_pooled"]["games"] == 1
    assert rep["paired_binary_pooled"]["n"] == 2
    assert rep["paired_binary_pooled"]["brier_diff_ci95"] is None
    assert rep["approved_stake_u"] == 0 and rep["source_authenticated"] is False
    assert rep == A.run(tmp_path, cut, 100, 7)
