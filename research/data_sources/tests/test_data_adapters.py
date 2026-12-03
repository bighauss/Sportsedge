"""data_sources adapter tests.  Synthetic tests use tiny hand-made frames (clearly
synthetic, no provider data).  Real-excerpt tests read $DATA_SOURCES_ROOT/fixtures
(outside the repo; build with `python -m research.data_sources.make_fixtures`) and
skip when absent."""
from __future__ import annotations
import json
import pandas as pd
import pytest
from research.data_sources.adapters._base import DATA_ROOT, pregame_only, utc
from research.data_sources.adapters import hoopr_mbb, nflverse, sdv, web_json, golfastr

FX = DATA_ROOT / "fixtures"
needs_fx = pytest.mark.skipif(not (FX / "nfl_games.parquet").exists(), reason="fixtures not built (outside repo)")


# ---------- synthetic ----------
def test_prior_rolling_never_sees_own_game():
    df = pd.DataFrame({"team": ["A"] * 4, "t": pd.date_range("2025-01-01", periods=4, tz="UTC"), "pts": [10.0, 20.0, 30.0, 40.0]})
    r = hoopr_mbb.prior_rolling(df, "team", "t", ["pts"], n=2)
    assert pd.isna(r.pts_prior2.iloc[0])
    assert list(r.pts_prior2.iloc[1:]) == [10.0, 15.0, 25.0]


def test_pregame_only_drops_late_and_missing():
    df = pd.DataFrame({"available_at_utc": pd.to_datetime(["2025-01-01T10:00Z", "2025-01-01T20:00Z", None], utc=True),
                       "start": pd.to_datetime(["2025-01-01T19:00Z"] * 3, utc=True)})
    kept, dropped = pregame_only(df, "start")
    assert len(kept) == 1 and dropped == 2


def test_utc_refuses_naive_without_tz():
    with pytest.raises(ValueError):
        utc(pd.Series(pd.to_datetime(["2025-01-01 10:00"])))


def test_mlb_schedule_historical_flags_post_hoc_and_drops_records():
    body = {"dates": [{"games": [{"gamePk": 1, "season": "2025", "gameDate": "2025-06-01T17:05:00Z", "officialDate": "2025-06-01",
                                  "status": {"abstractGameState": "Final"}, "venue": {"id": 9},
                                  "weather": {"condition": "Clear", "temp": "70", "wind": "5 mph, Out"},
                                  "teams": {"home": {"team": {"id": 1}, "leagueRecord": {"wins": 9}, "probablePitcher": {"id": 11}},
                                            "away": {"team": {"id": 2}, "leagueRecord": {"wins": 3}}}}]}]}
    late = web_json.mlb_schedule(body, pd.Timestamp("2026-01-01", tz="UTC"))
    assert bool(late.post_hoc_risk.iloc[0]) and pd.isna(late.available_at_utc.iloc[0])
    assert not any("record" in c.lower() for c in late.columns)
    early = web_json.mlb_schedule(body, pd.Timestamp("2025-06-01T12:00Z"))
    assert not bool(early.post_hoc_risk.iloc[0]) and early.home_probable_pitcher_id.iloc[0] == 11


def test_golfastr_drops_shotlink_columns(tmp_path):
    h = pd.DataFrame({"player_id": [1] * 18, "player_name": ["x"] * 18, "tournament_id": ["9"] * 18, "tournament_name": ["T"] * 18,
                      "year": [2025] * 18, "round": [1] * 18, "hole": range(1, 19), "par": [4] * 18, "score": [4] * 17 + [3],
                      "win_prob": [0.1] * 18, "wpa": [0.0] * 18, "hole_order_source": ["shotlink"] * 18, "win_prob_before": [0.1] * 18})
    p = tmp_path / "h.parquet"
    h.to_parquet(p)
    out = golfastr.load_holes(p)
    assert not set(golfastr.EXCLUDED) & set(out.columns)
    rs = golfastr.round_scores(out)
    assert rs.to_par.tolist() == [-1]


# ---------- real excerpts (outside repo) ----------
@needs_fx
def test_nfl_pregame_frame_has_no_results_or_odds():
    g = nflverse.load_games(FX / "nfl_games.parquet", part="pregame")
    banned = set(nflverse.BETTING + nflverse.RESULT + nflverse.LEAKY_PREGAME)
    assert not banned & set(g.columns)
    assert g.kickoff_utc.dt.tz is not None and g.available_at_utc.notna().all()


@needs_fx
def test_nfl_injuries_join_to_games():
    g = nflverse.load_games(FX / "nfl_games.parquet", part="pregame")
    i = nflverse.load_injuries(FX / "nfl_injuries.parquet", g)
    raw = pd.read_parquet(FX / "nfl_injuries.parquet")
    assert len(i) == len(raw)
    wk1 = i[(i.week == 1) & (i.game_type == "REG")]
    assert wk1.game_id.notna().mean() > 0.9


@needs_fx
def test_depth_latest_before_kickoff_is_strict():
    d = nflverse.load_depth_charts(FX / "nfl_depth.parquet")
    ko = pd.DataFrame({"team": ["KC"], "kickoff_utc": [d.pulled_utc.sort_values().iloc[len(d) // 2]]})
    p = nflverse.latest_depth_before(d, ko)
    assert len(p) and (p.pulled_utc < ko.kickoff_utc.iloc[0]).all()


@needs_fx
def test_nba_injury_report_is_pregame_and_timestamped():
    n = sdv.load_nba_injury_report(FX / "nba_injury.parquet")
    assert len(n) and (n.available_at_utc < n.tip_utc).all()
    raw = pd.read_parquet(FX / "nba_injury.parquet")
    assert n.attrs["post_tip_rows_dropped"] + len(n) == len(raw)


@needs_fx
def test_nhl_snapshots_filter_post_start():
    h = sdv.load_nhl_pregame_snapshots(FX / "nhl_snap.parquet")
    raw = pd.read_parquet(FX / "nhl_snap.parquet")
    late = (raw.valid_from >= raw.start_time_utc) | raw.valid_from.isna()
    assert h.attrs["post_start_rows_dropped"] == int(late.sum())
    assert (h.available_at_utc < h.start_time_utc).all()


@needs_fx
def test_mbb_team_box_rolling_matches_manual():
    t = hoopr_mbb.load_team_box(FX / "mbb_team_box.parquet")
    r = hoopr_mbb.prior_rolling(t, "team_id", "tip_utc", ["team_score"], n=3)
    tid = r.team_id.iloc[0]
    one = r[r.team_id == tid].sort_values("tip_utc")
    manual = one.team_score.shift(1).rolling(3, min_periods=1).mean()
    assert (one.team_score_prior3.fillna(-1) == manual.fillna(-1)).all()


@needs_fx
def test_golf_r1_table_from_espn_scores():
    h = golfastr.load_holes(FX / "golf_holes.parquet")
    rs = golfastr.round_scores(h, pd.read_parquet(FX / "golf_schedule.parquet"))
    r1 = golfastr.first_round_table(rs)
    raw = pd.read_parquet(FX / "golf_holes.parquet")
    one = raw[(raw["round"] == 1)].groupby(["tournament_id", "player_id"]).filter(lambda g: g.hole.nunique() == 18)
    exp = one.groupby(["tournament_id", "player_id"]).apply(lambda g: g.score.sum() - g.par.sum(), include_groups=False)
    got = r1.set_index(["tournament_id", "player_id"]).to_par
    assert (got.sort_index() == exp.sort_index()).all()
    pr = golfastr.prior_rounds(rs)
    first = pr.sort_values("start_date").groupby("player_id").head(1)
    assert (first.prior_rounds == 0).all()


@needs_fx
def test_web_json_parsers_on_real_bodies():
    m = web_json.mlb_schedule(open(FX / "mlb_schedule.json").read(),
                              pd.to_datetime(json.load(open(FX / "mlb_schedule.meta.json"))["fetched_utc"], utc=True))
    raw = json.load(open(FX / "mlb_schedule.json"))
    assert len(m) == sum(len(d["games"]) for d in raw["dates"])
    nh = web_json.nhl_schedule(open(FX / "nhl_schedule.json").read())
    rawn = json.load(open(FX / "nhl_schedule.json"))
    assert len(nh) == sum(len(d["games"]) for d in rawn["gameWeek"])
