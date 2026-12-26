"""Synthetic-fixture tests for CP1 (no real data, no prices)."""
import copy
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cbb_props as C  # noqa: E402
import cp1_cli as CLI  # noqa: E402
import cp1_fit_eval as F  # noqa: E402

P = copy.deepcopy(C.DEFAULT)
P["sims"] = 2000


def row(pid, day, season=2025, team_id=1, opp_id=2, mins=30.0, team="Alpha", **st):
    d = {"game_id": day * 10 + team_id, "team_id": team_id, "team": team, "opp_id": opp_id, "opp": "Beta",
         "start": f"2025-01-{day:02d}T23:00:00Z", "season": season, "gm": 40.0, "pace": 68.0,
         "pid": pid, "name": pid if isinstance(pid, str) else f"P{pid}", "min": mins}
    for k in C.BASE:
        d[k] = st.get(k, 0)
    return d


def test_projection_uses_only_prior_updates():
    e = C.Engine(P)
    for d in range(1, 5):
        e.update([row(7, d, pts=20)])
    before = e.project(7, 2)["mu"]["pts"]
    e2 = C.Engine(P)
    for d in range(1, 5):
        e2.update([row(7, d, pts=20)])
    assert e2.project(7, 2)["mu"]["pts"] == before
    e2.update([row(7, 5, pts=60)])  # a later game moves the projection only after update
    assert e2.project(7, 2)["mu"]["pts"] > before


def test_walk_never_sees_same_day():
    rows = [row(7, d, pts=10) for d in range(1, 5)] + [row(7, 5, pts=100)]
    recs = F.walk(rows, P, (2025,))
    last = recs[-1]
    assert last["act"]["pts"] == 100 and last["pr"]["mu"]["pts"] < 15


def test_needs_three_games_this_season():
    e = C.Engine(P)
    for d in range(1, 3):
        e.update([row(7, d)])
    try:
        e.project(7, 2)
        assert False
    except C.NoData:
        pass


def test_season_carry_resets_count():
    e = C.Engine(P)
    for d in range(1, 6):
        e.update([row(7, d)])
    e.update([row(7, 6, season=2026)])
    assert e.pl[7]["n_season"] == 1


def test_overtime_minutes_normalised():
    e = C.Engine(P)
    r = row(7, 1, mins=45.0)
    r["gm"] = 45.0
    e.update([r])
    assert abs(e.pl[7]["sm"] - 40.0) < 1e-9


def test_nb_and_lines():
    assert abs(sum(C.nb_pmf_list(5, 4.0, 200)) - 1) < 1e-9
    po, pu, pp = C.p_over(10, 9.0, 1e6)
    assert abs(po + pu + pp - 1) < 1e-12 and pp > 0
    po, pu, pp = C.p_over(9.5, 9.0, 8.0)
    assert pp == 0 and abs(po + pu - 1) < 1e-12
    assert C.p_over(12.5, 9.0, 8)[0] < C.p_over(9.5, 9.0, 8)[0]  # alt rungs monotone


def test_joint_binary_monotone():
    lo = C.joint_binary({"pts": 8, "reb": 4, "ast": 2, "stl": 1, "blk": 0.5}, P)
    hi = C.joint_binary({"pts": 18, "reb": 10, "ast": 3, "stl": 1, "blk": 1}, P)
    assert hi[0] > lo[0] and hi[0] >= hi[1]


def test_markets_and_no_model():
    assert C.market_of("Points") == "pts" and C.market_of("Pts+Reb+Ast") == "pra"
    assert C.market_of("1H Points") == "first_half"
    assert C.market_of("Double-Double") == "double_double"


def test_owner_exclusion():
    assert C.excluded("Illinois State") and C.excluded("Tennessee") and C.excluded(None, "Northwestern")
    assert not C.excluded("Tennessee State", "Indiana")


def _capture(tmp_path, boxes, observed):
    raw = json.dumps(boxes).encode()
    (tmp_path / "2025").mkdir()
    (tmp_path / "2025" / "a.json").write_bytes(raw)
    rec = {"file": "2025/a.json", "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
           "observed_utc": observed}
    (tmp_path / "receipts.jsonl").write_text(json.dumps(rec) + "\n")


def _box(gid, day, team="Alpha", tid=1, opp="Beta", oid=2, pts=12):
    return {"gameId": gid, "teamId": tid, "team": team, "opponentId": oid, "opponent": opp,
            "startDate": f"2025-01-{day:02d}T23:00:00.000Z", "season": 2025, "gameMinutes": 40, "gamePace": 70,
            "players": [{"athleteId": 9, "name": "Joe Smith Jr.", "minutes": 30, "points": pts, "assists": 2,
                         "steals": 1, "blocks": 0, "turnovers": 1, "rebounds": {"total": 5},
                         "threePointFieldGoals": {"made": 1}},
                        {"athleteId": 10, "name": "Bench", "minutes": 0, "points": 0, "assists": 0,
                         "steals": 0, "blocks": 0, "turnovers": 0, "rebounds": {"total": 0},
                         "threePointFieldGoals": {"made": 0}}]}


def test_load_freeze_hash_and_cli(tmp_path):
    _capture(tmp_path, [_box(d, d) for d in range(1, 6)], "2025-01-10T00:00:00Z")
    rows, cen = C.load(tmp_path, "2025-01-09T00:00:00Z")
    assert rows == [] and cen["FILE_OBSERVED_AFTER_FREEZE"] == 1
    rows, cen = C.load(tmp_path, "2025-02-01T00:00:00Z")
    assert len(rows) == 5 and cen["PLAYER_NO_MINUTES"] == 5
    e = CLI.engine_before(rows, "2025-01-05T12:00:00Z", P)  # day-5 game excluded
    assert e.pl[9]["n_season"] == 4
    lines = [{"player": "Joe Smith", "team": "Alpha", "market": "Points", "line": "11.5", "over_price": "-110"},
             {"player": "Joe Smith", "team": "Alpha", "market": "1H Points", "line": "5.5"},
             {"player": "Joe Smith", "team": "Alpha", "opponent": "Illinois", "market": "Points", "line": "11.5"},
             {"player": "Nobody", "team": "Alpha", "market": "Points", "line": "3.5"},
             {"player": "Joe Smith", "team": "Alpha", "market": "Double-Double", "line": ""}]
    out = CLI.price_rows(e, lines, P)
    assert out[0]["status"] == "PROJECTED" and 0 < out[0]["p_over"] < 1 and out[0]["over_price"] == "-110"
    assert out[1]["status"].startswith("NO_MODEL")
    assert out[2]["status"] == "OWNER_EXCLUDED" and out[2]["p_over"] == ""
    assert out[3]["status"] == "NO_PLAYER"
    assert out[4]["status"] == "PROJECTED"
    # tampered bytes are rejected
    (tmp_path / "2025" / "a.json").write_bytes(b"[]")
    rows, cen = C.load(tmp_path, "2025-02-01T00:00:00Z")
    assert rows == [] and cen["FILE_HASH_MISMATCH"] == 1


def test_conflicting_duplicate_box_dropped(tmp_path):
    _capture(tmp_path, [_box(1, 1), _box(1, 1, pts=30), _box(2, 2), _box(2, 2)], "2025-01-10T00:00:00Z")
    rows, cen = C.load(tmp_path, "2025-02-01T00:00:00Z")
    assert cen["CONFLICTING_DUPLICATE_BOX"] == 1 and [r["game_id"] for r in rows] == [2]


def test_pit_uniform_bounds():
    u = F.pit(3, 3.0, 1e6, 0.5)
    assert 0 < u < 1 and math.isfinite(u)


def test_game_bootstrap_keeps_teammates_together():
    rows = [(1, 3), (1, -3), (2, 0)]
    result = F.game_bias(rows)
    assert result["games"] == 2 and result["rows"] == 3
    assert result["ci95"] == [0, 0]
    assert F.game_bias([(1, 2), (1, 2), (2, -1)])["bias"] == 1
    assert F.game_bias([(1, 2)])["ci95"] is None


def test_bootstrap_report_uses_only_labelled_games():
    recs = F.walk([row(7, d, pts=10) for d in range(1, 6)], P, (2025,))
    report = F.evaluate(recs + [dict(recs[0], season=2024)], P, (2025,))
    for market in ("pts", "double_double", "triple_double"):
        assert report[market]["game_bootstrap"]["games"] == 2
    assert report["pts"]["coverage80_game_bootstrap"]["rows"] == 2


def test_cutoff_is_strict_for_provider_millisecond_tips(tmp_path):
    # CBBD startDate carries ".000Z"; a game tipping exactly at the cutoff must not enter.
    _capture(tmp_path, [_box(d, d) for d in range(1, 6)], "2025-01-10T00:00:00Z")
    rows, _ = C.load(tmp_path, "2025-02-01T00:00:00Z")
    e = CLI.engine_before(rows, "2025-01-05T23:00:00Z", P)  # day-5 tip == cutoff
    assert e.pl[9]["n_season"] == 4
    e = CLI.engine_before(rows, "2025-01-05T18:00:00-05:00", P)  # same instant, offset form
    assert e.pl[9]["n_season"] == 4


def test_freeze_rejects_file_observed_after_freeze_by_subsecond(tmp_path):
    # capture.py writes microsecond observed_utc; 0.5 s after the freeze is after the freeze.
    _capture(tmp_path, [_box(d, d) for d in range(1, 6)], "2025-01-10T00:00:00.500000Z")
    rows, cen = C.load(tmp_path, "2025-01-10T00:00:00Z")
    assert rows == [] and cen["FILE_OBSERVED_AFTER_FREEZE"] == 1


def test_unmatched_explicit_opponent_fails_closed_p2(tmp_path):
    """Audit AUDIT_2H_PROPS_SGP.md P2: explicit unmatched opponent must not silently use league pace."""
    alpha_boxes = [_box(d, d, team="Alpha", tid=1, opp="Beta", oid=2) for d in range(1, 6)]
    beta_boxes = []
    for d in range(1, 6):
        b = _box(100 + d, d, team="Beta", tid=2, opp="Alpha", oid=1)
        b["players"][0]["athleteId"] = 99
        b["players"][0]["name"] = "Beta Player"
        beta_boxes.append(b)
    _capture(tmp_path, alpha_boxes + beta_boxes, "2025-01-10T00:00:00Z")
    rows, _ = C.load(tmp_path, "2025-02-01T00:00:00Z")
    e = CLI.engine_before(rows, "2025-01-05T12:00:00Z", P)
    lines = [
        {"player": "Joe Smith", "team": "Alpha", "opponent": "Nonexistent U", "market": "Points", "line": "11.5"},
        {"player": "Joe Smith", "team": "Alpha", "opponent": "Beta", "market": "Points", "line": "11.5"},
        {"player": "Joe Smith", "team": "Alpha", "market": "Points", "line": "11.5"},
    ]
    out = CLI.price_rows(e, lines, P)
    assert out[0]["status"] == "NO_DATA: UNMATCHED_OPPONENT" and out[0]["p_over"] == ""
    assert out[1]["status"] == "PROJECTED" and out[1]["opponent_pace_source"] == "TEAM_MATCHED"
    assert out[2]["status"] == "PROJECTED" and out[2]["opponent_pace_source"] == "LEAGUE_FALLBACK_NO_OPPONENT"


def test_stale_player_recency_gate_fails_closed_p3(tmp_path):
    """Audit AUDIT_2H_PROPS_SGP.md P3: player last played >14d before cutoff fails closed."""
    _capture(tmp_path, [_box(d, d) for d in range(1, 6)], "2025-01-10T00:00:00Z")
    rows, _ = C.load(tmp_path, "2025-02-01T00:00:00Z")
    e_stale = CLI.engine_before(rows, "2025-01-25T00:00:00Z", P)
    lines = [{"player": "Joe Smith", "team": "Alpha", "market": "Points", "line": "11.5"}]
    out_stale = CLI.price_rows(e_stale, lines, P, cutoff_utc="2025-01-25T00:00:00Z")
    assert out_stale[0]["status"] == "NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_14D"
    assert out_stale[0]["p_over"] == ""
    out_fresh = CLI.price_rows(e_stale, lines, P, cutoff_utc="2025-01-15T00:00:00Z")
    assert out_fresh[0]["status"] == "PROJECTED" and 0 < out_fresh[0]["p_over"] < 1
