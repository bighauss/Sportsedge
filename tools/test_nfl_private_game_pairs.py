"""Synthetic quotes exercise exact paired score settlement; no live markets."""
from datetime import datetime, timezone

import pytest

from tools.nfl_private_run import D2, coverage_census
from tools.test_nfl_private_run import _coverage
from tools.nfl_private_game_pairs import price

BASE = {"game_id": "fixture", "dk_event_id": "event", "offer_id": "offer",
        "home": "GB", "away": "BUF", "book": "DK", "captured_utc": "2026-12-14T00:10:00Z",
        "settlement": "DK_NFL_SCORE_PAIR", "capture_kind": "MAIN",
        "market": "spread", "period": "Q4", "side": "home",
        "line": -3, "opposite_line": 3, "price_a": -110, "price_b": -110}
DRAWS = [{"pts": [[0, 0, 0, 0, 3], [0, 0, 0, 0, 0]]},
         {"pts": [[0, 0, 0, 7, 0], [0, 0, 0, 0, 0]]},
         {"pts": [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0]]}]


def run(rows, **kw):
    return price(rows, **({"game_id": "fixture", "dk_event_id": "event",
                           "home": "GB", "away": "BUF",
                           "model_freeze_utc": "2026-12-13T17:15:45Z",
                           "observed_utc": "2026-12-14T00:11:00Z",
                           "decision_utc": "2026-12-14T00:12:00Z",
                           "kickoff": datetime(2026, 12, 14, 1, 20, tzinfo=timezone.utc),
                           "draws": DRAWS, "d2": D2.D} | kw))


def test_same_draws_spread_keeps_paired_orientation_and_ot_push():
    a, b = run([BASE])
    assert (a["selection"], b["selection"], a["line"], b["line"]) == ("HOME", "AWAY", -3, 3)
    assert a["p_win"] == a["p_push"] == b["p_push"] == pytest.approx(1/3)
    assert a["p_win"] + b["p_win"] + a["p_push"] == pytest.approx(1)
    assert a["paper_ev"] == pytest.approx((100 / 110 - 1) / 3)
    assert a["approved_stake_u"] == b["approved_stake_u"] == 0


def test_team_total_uses_correct_side_and_full_game_draw():
    a, b = run([BASE | {"market": "team_total", "side": "away", "period": "FG", "line": 0}])
    assert (a["p_win"], b["p_win"], a["p_push"]) == (0, 0, 1)


@pytest.mark.parametrize("change,why", [
    ({"price_b": None}, "GAME_PAIR_NEEDS_BOTH_PRICES"),
    ({"home": "BUF"}, "GAME_PAIR_EVENT_OR_ORIENTATION_MISMATCH"),
    ({"settlement": None}, "GAME_PAIR_SETTLEMENT_UNVERIFIED"),
    ({"capture_kind": "SGP_ONLY"}, "GAME_PAIR_SETTLEMENT_UNVERIFIED"),
    ({"opposite_line": 3.5}, "GAME_PAIR_MARKET_PERIOD_OR_LINE_UNSUPPORTED"),
    ({"captured_utc": "2026-12-14T00:11:01Z"}, "GAME_PAIR_CAPTURE_CLOCK"),
    ({"captured_utc": "2026-12-13T23:59:00-01:00"}, "GAME_PAIR_CAPTURE_CLOCK"),
    ({"market": "sgp"}, "GAME_PAIR_MARKET_PERIOD_OR_LINE_UNSUPPORTED"),
])
def test_rejects_noncomparable_or_incomplete_pairs(change, why):
    rows = run([BASE | change])
    assert len(rows) == 2 and all(r["status"] == "HELD" and r["reason"] == why for r in rows)
    assert not any("odds" in r for r in rows)


def test_normalized_duplicates_fail_closed():
    rows = run([BASE, BASE | {"offer_id": "renamed", "line": -3.0}])
    assert len(rows) == 4 and all(r["reason"] == "DUPLICATE_GAME_PAIR_ALL_COPIES_HELD" for r in rows)


def test_receipt_cannot_be_stale():
    with pytest.raises(ValueError, match="GAME_PAIR_RECEIPT_CLOCK"):
        run([BASE], observed_utc="2026-12-13T22:00:00Z")


def test_supplemental_rows_are_conserved_by_the_run_ledger():
    rows = _coverage() + run([BASE])
    summary = coverage_census(rows, tracker_count=1, pair_count=1, full_game_only=True, game_pair_count=1)
    assert summary["DK_D2_GAME_PAIR"] == {
        "observed_sides": 2, "not_captured": 0, "priced": 2, "held_observed": 0}
    rows.pop()
    with pytest.raises(ValueError, match="COVERAGE_GAME_PAIRED_SIDES"):
        coverage_census(rows, tracker_count=1, pair_count=1, full_game_only=True, game_pair_count=1)
