import importlib.util, json, math, os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("cfb_b1", os.path.join(HERE, "b1.py"))
B = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(B)


def game(i, day, hp=24, ap=20, season=2026, week=None, cls=("fbs", "fbs"), completed=True, st="regular"):
    return {"id": i, "season": season, "week": week or 1 + (int(day[5:7]) * 31 + int(day[8:10])) // 7, "seasonType": st,
            "startDate": f"{day}T19:00:00.000Z", "completed": completed, "homeClassification": cls[0],
            "awayClassification": cls[1], "homePoints": hp, "awayPoints": ap}


def slate(n, day, **kw):
    return [game(f"{day}-{k}", day, **kw) for k in range(n)]


def test_uses_only_games_before_prediction_and_fbs_only():
    gs = slate(120, "2026-09-05", hp=30, ap=20) + slate(50, "2026-09-12", hp=60, ap=60) \
        + slate(50, "2026-09-05", hp=70, ap=0, cls=("fbs", "fcs"))
    lg, prov = B.league_ppg(gs, "2026-09-12T00:00:00Z", 2026, None)
    assert lg == 25.0 and prov == {"source": "season_to_date", "n": 120}


def test_rolling_window_and_fallback_to_season_when_thin():
    gs = slate(120, "2026-09-05", hp=40, ap=40) + slate(120, "2026-10-03", hp=20, ap=20)
    assert B.league_ppg(gs, "2026-10-10T00:00:00Z", 2026, 14)[0] == 20.0
    thin = slate(120, "2026-09-05", hp=40, ap=40) + slate(10, "2026-10-03", hp=20, ap=20)
    lg, prov = B.league_ppg(thin, "2026-10-10T00:00:00Z", 2026, 14)
    assert prov["source"] == "season_to_date" and 38 < lg < 40


def test_previous_season_fallback_and_refusals():
    prev = slate(150, "2025-10-04", season=2025, hp=27, ap=25)
    lg, prov = B.league_ppg([], "2026-08-29T00:00:00Z", 2026, None, prev)
    assert lg == 26.0 and prov["source"] == "previous_season"
    with pytest.raises(B.B1Refused, match="HISTORY_SHORT"):
        B.league_ppg([], "2026-08-29T00:00:00Z", 2026, None, None)
    leak = prev + [game("late", "2026-09-30", season=2025)]
    with pytest.raises(B.B1Refused, match="PREVIOUS_SEASON_ROW_AFTER_PREDICTION"):
        B.league_ppg([], "2026-08-29T00:00:00Z", 2026, None, leak)


def test_never_falls_back_to_fixed_28():
    with pytest.raises(B.B1Refused):
        B.league_ppg(slate(5, "2026-09-05"), "2026-09-12T00:00:00Z", 2026, None)


# ------------------------------------------------ hostile inputs fail closed
def test_duplicate_game_ids_refuse():
    gs = slate(120, "2026-09-05")
    with pytest.raises(B.B1Refused, match="DUPLICATE"):
        B.league_ppg(gs + [dict(gs[0])], "2026-09-12T00:00:00Z", 2026, None)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), None, "24", True])
def test_nan_or_missing_score_on_completed_game_refuses(bad):
    gs = slate(120, "2026-09-05"); gs[3]["homePoints"] = bad
    with pytest.raises(B.B1Refused, match="WITHOUT_SCORE"):
        B.league_ppg(gs, "2026-09-12T00:00:00Z", 2026, None)


def test_negative_score_refuses():
    gs = slate(120, "2026-09-05"); gs[3]["awayPoints"] = -3
    with pytest.raises(B.B1Refused, match="NEGATIVE"):
        B.league_ppg(gs, "2026-09-12T00:00:00Z", 2026, None)


def test_future_and_uncompleted_games_are_excluded_and_naive_time_refuses():
    gs = slate(120, "2026-09-05", hp=30, ap=20) + slate(120, "2026-09-19", hp=99, ap=99) \
        + slate(20, "2026-09-06", completed=False, hp=None, ap=None)
    assert B.league_ppg(gs, "2026-09-12T00:00:00Z", 2026, None)[0] == 25.0
    with pytest.raises(B.B1Refused, match="OFFSET"):
        B.league_ppg(gs, "2026-09-12T00:00:00", 2026, None)


def test_apply_shifts_total_not_margin_and_rejects_bad_league_value():
    proj = {"pts_home": 31.0, "pts_away": 24.0, "total": 55.0, "margin": 7.0}
    out = B.apply_to_projection(proj, 26.0)
    assert out["total"] == 51.0 and out["margin"] == 7.0 and out["b1_shift_per_team"] == -2.0
    for bad in (float("nan"), 0.0, 200.0):
        with pytest.raises(B.B1Refused, match="OUT_OF_RANGE"):
            B.apply_to_projection(proj, bad)


def test_component_rows_predict_each_week_from_prior_weeks_only():
    gs = []
    for w, d in enumerate(["2026-08-29", "2026-09-05", "2026-09-12", "2026-09-19", "2026-09-26"]):
        gs += [game(f"{d}-{k}", d, week=w + 1, hp=20 + w, ap=20 + w) for k in range(60)]
    rows = B.component_rows(2026, gs, None, None, weeks=(4, 5))
    wk4 = {r["b1"] for r in rows if r["week"] == 4}; wk5 = {r["b1"] for r in rows if r["week"] == 5}
    assert wk4 == {2 * 21.0} and wk5 == {2 * 21.5}            # weeks 1-3 / 1-4 only, never the week itself
    assert all(r["fixed"] == 56.0 for r in rows)


def test_choose_days_prefers_lower_weekly_error():
    rows = lambda b: [{"season": 1, "week": 1, "actual": 50, "b1": b}]
    assert B.choose_days({14: rows(60), None: rows(51)}) is None
    assert B.choose_days({14: rows(50), None: rows(51)}) == 14


def test_score_refuses_unregistered_params(tmp_path):
    pr = tmp_path / "P.md"; pr.write_text("params sha256: `" + "1" * 64 + "`")
    pa = tmp_path / "p.json"; pa.write_text(json.dumps({"days": None}))
    with pytest.raises(SystemExit, match="PARAMS_NOT_PREREGISTERED"):
        B.main(["score", "--games-dir", str(tmp_path), "--prereg", str(pr), "--params", str(pa), "--out", str(tmp_path / "o")])


def test_fit_refuses_holdout_season_in_fit(tmp_path):
    with pytest.raises(SystemExit, match="LEAKAGE"):
        B.main(["fit", "--games-dir", str(tmp_path), "--fit-seasons", "2025", "2026", "--holdout-season", "2026",
                "--out", str(tmp_path / "o")])
