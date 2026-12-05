"""Contract tests for the reconstructed P1 benchmark. Synthetic; not evidence of skill."""
import csv, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p1_reconstructed as R  # noqa: E402

GAMES_HDR = ["game_id", "season", "week", "gameday", "away_team", "home_team"]


def _games(tmp):
    p = tmp / "games.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f); w.writerow(GAMES_HDR)
        w.writerow(["2026_12_ATL_MIN", "2026", "12", "2026-11-29", "ATL", "MIN"])
        w.writerow(["2026_13_LA_CAR", "2026", "13", "2026-12-03", "LA", "CAR"])
        w.writerow(["2025_12_ATL_MIN", "2025", "12", "2025-11-30", "ATL", "MIN"])
        w.writerow(["2026_13_NYJ_LAC", "2026", "13", "2026-12-03", "NYJ", "LAC"])
    return p


def test_week_from_schedule_and_abbreviation_map(tmp_path):
    g = _games(tmp_path)
    rows = [dict(game="ATL Falcons @ MIN Vikings", capture="nfl_props_20261129_morning.csv"),
            dict(game="LAR Rams @ CAR Panthers", capture="nfl_props_20261203_primetime_close.csv"),
            dict(game="NY Jets @ LA Chargers", capture="nfl_props_20261203_primetime_close.csv"),
            dict(game="ATL Falcons @ MIN Vikings", capture="nfl_props_20261210_morning.csv")]   # no game within 4 days
    w = R.week_of(g, rows[:3])
    assert w == {"ATL Falcons @ MIN Vikings": 12, "LAR Rams @ CAR Panthers": 13, "NY Jets @ LA Chargers": 13}
    assert R.week_of(g, rows[3:]) == {"ATL Falcons @ MIN Vikings": None}


def test_markets_without_a_p1_stat_are_named_not_dropped():
    assert "Anytime TD" not in R.MARKET and "Rush + Rec Yards" not in R.MARKET
    assert set(R.MARKET.values()) <= {"receiving_yards", "receptions", "rushing_yards", "passing_yards",
                                      "passing_tds", "attempts", "completions"}


def test_train_window_excludes_scored_seasons():
    assert max(R.TRAIN) < 2026 and list(R.TRAIN) == [2018, 2019, 2020, 2021, 2022]


def test_p1r_b_changes_only_receptions_low_bins():
    import p1r_b as B2
    assert B2.REC_EDGES_B[5:] == (2.5, 3.5, 4.5, 6, 1e9)          # edges above 2.5 kept from #670
    assert B2.REC_EDGES_B[:6] == (0, 0.5, 1.0, 1.5, 2.0, 2.5)      # the preregistered split
    assert B2.ALPHA == 0.025
