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


def test_p1r_b_pairs_by_identity_not_position():
    import p1r_b as B2, pytest
    a = [dict(game="A @ B", player="X Y", market="Receptions", line=2.5, p_p1r=.4),
         dict(game="A @ B", player="Z W", market="Receptions", line=3.5, p_p1r=.6)]
    b = [dict(a[1], p_p1r=.61), dict(a[0], p_p1r=.41)]            # same rows, reversed order
    out = B2.join_by_key(a, b)
    assert [x["p_b"] for x in out] == [.41, .61]
    c = [dict(a[0], p_p1r=.41), dict(a[0], player="Q R", p_p1r=.1)]  # equal count, different rows
    with pytest.raises(SystemExit, match="ROW_SET_DIFFERS"):
        B2.join_by_key(a, c)
    with pytest.raises(SystemExit, match="DUPLICATE_ROW_KEY"):
        B2.join_by_key(a + [a[0]], b + [b[0]])


def test_holdout_boot_block_rules():
    import propline_holdout as H
    rows = [dict(event_id=str(i % 4), y=1.0, a=.6, b=.5) for i in range(8)]
    assert H.boot(rows, "a", "b")["status"] == "WITHHELD_FEWER_THAN_5_BLOCKS"
    rows = [dict(event_id=str(i % 12), y=float(i % 2), a=.5, b=.5) for i in range(48)]
    assert H.boot(rows, "a", "b")["status"] == "EXPLORATORY_UNDER_30_BLOCKS"
    assert H.ALPHA == 0.05 / 4


def test_holdout_reads_no_outcome_columns(tmp_path):
    import gzip, propline_holdout as H
    p = tmp_path / "x.csv.gz"
    hdr = "event_id,bookmaker,market,outcome_name,actual_value,resolution,home_score,away_score,resolved_at"
    with gzip.open(p, "wt") as f:
        f.write(hdr + "\n1,draftkings,player_receptions,Over,7,won,20,10,t\n")
    (q,) = H.read_quotes(p)
    assert not set(H.OUTCOME_COLS) & set(q)


def test_p1r_c_role_rule_uses_prior_games_only():
    import p1r_c as Cc

    class H:
        by = {"p": [dict(season=2026, week=w, pct=v) for w, v in ((1, .9), (2, .9), (3, .1), (4, .9))]}
    assert Cc.role_eligible(H, "p", 202604) is True       # weeks 1-3: mean .63
    assert Cc.role_eligible(H, "p", 202603) is False      # only 2 prior games
    H.by["p"][2]["pct"] = 0.0
    assert Cc.role_eligible(H, "p", 202604) is True       # (.9 + .9 + 0) / 3 = .6
    H.by["p"][1]["pct"] = 0.2
    assert Cc.role_eligible(H, "p", 202605) is False      # weeks 2-4: (.2 + 0 + .9) / 3; week 5 not seen
