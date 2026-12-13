import csv
import io

import pytest

from research.nfl_drive_sim import opportunity_trace as T


def test_trace_is_same_seed_same_game_distribution():
    from research.nfl_drive_sim.test_drive_sim import _ctx
    ctx = _ctx()
    # The production trace must fail closed on historical drives without counts.
    with pytest.raises(T.D.NoData, match="SAMPLED_DRIVE_UNBOUND"):
        T.simulate(ctx, 3, 13, "both_possess")
    for a, b, _ in ctx["pools"].values():
        for r in a + b:
            r["opportunity_counts"] = (2, 1, 3)
    rule = "both_possess"
    original = T.D.simulate(ctx, 50, 13, rule)
    traced = T.simulate(ctx, 50, 13, rule)
    assert [{k: v for k, v in g.items() if k != "opportunities"} for g in traced] == original
    for g in traced:
        counts = g["opportunities"]
        assert all(t > 0 for t in counts["tgt"])
        assert counts["att"] == tuple(t * 2 for t in counts["tgt"])
        assert counts["car"] == tuple(t * 3 for t in counts["tgt"])


def test_attempts_exclude_sacks_car_includes_kneel_and_no_play_ignored():
    from research.nfl_drive_sim.test_drive_sim import COLS, _pbp, _toy_game
    gid = "2019_01_BBB_AAA"
    body = list(csv.DictReader(io.StringIO(_pbp([_toy_game(gid, "2019-09-08")]).decode())))
    fields = COLS + ["play_id", "pass_attempt", "rush_attempt", "sack", "receiver_player_id"]
    for i, row in enumerate(body):
        play = row["play_type"]
        row.update(play_id=str(i + 1), pass_attempt=str(int(play == "pass")),
                   rush_attempt=str(int(play == "run")), sack="0",
                   receiver_player_id="p1" if play == "pass" else "")
    body[2]["sack"] = "1"
    body[0]["play_type"] = "qb_kneel"
    body[6]["play_type"] = "no_play"
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(body)
    raw = buf.getvalue().encode()
    game, = T.load_prior_drives(raw, target_date="2019-09-09", eligible_game_ids={gid})
    assert game["drives"][0]["opportunity_counts"] == (1, 1, 1)
    assert game["drives"][1]["opportunity_counts"] == (0, 0, 0)
    assert game["drives"][3]["opportunity_counts"] == (0, 0, 0)
    assert T.load_prior_drives(raw, target_date="2019-09-08", eligible_game_ids={gid}) == []


def test_rehearsal_rejects_freeze_at_kickoff_before_loading_player_stats(tmp_path):
    raw = (b"game_id,season,game_type,gameday,gametime,home_team,away_team,home_score,away_score,location\n"
           b"2026_14_BUF_GB,2026,REG,2026-12-13,20:20,GB,BUF,,,Home\n")
    T.D.WH.capture("schedules", raw, "2026-12-13T17:00:00Z", "fixture.csv", tmp_path)
    with pytest.raises(T.D.NoData, match="FREEZE_NOT_PREGAME"):
        T.rehearse(tmp_path, freeze_utc="2026-12-14T01:20:00Z", game_id="2026_14_BUF_GB", draws=2, seed=11)
