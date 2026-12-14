from datetime import datetime, timezone
import hashlib

import pytest

from tools import nfl_private_run as N


def test_hash_bound_relative_input_and_duplicate_json(tmp_path):
    b = b'{"games":[]}'
    (tmp_path / "board.json").write_bytes(b)
    receipt = {"file": "board.json", "sha256": hashlib.sha256(b).hexdigest()}
    assert N.artifact(tmp_path, receipt) == b
    (tmp_path / "board.json").write_bytes(b+b" ")
    with pytest.raises(ValueError, match="MANIFEST_FILE_HASH"):
        N.artifact(tmp_path, receipt)
    with pytest.raises(ValueError, match="MANIFEST_FILE_NAME"):
        N.artifact(tmp_path, receipt | {"file": "../board.json"})
    with pytest.raises(ValueError, match="DUPLICATE_JSON_KEY"):
        N.strict_json(b'{"game":1,"game":2}')


def test_boundary_kickoff_refused_before_computation(tmp_path):
    raw = (b"game_id,game_type,gameday,gametime\n"
           b"2026_14_BUF_GB,REG,2026-12-13,20:20\n")
    N.W.capture("schedules", raw, "2026-12-13T17:00:00Z", N.W.catalog([])["schedules"], tmp_path)
    req = {"schema":"nfl-private-research-run-v1","game_id":"2026_14_BUF_GB",
           "model_freeze_utc":"2026-12-13T17:15:45Z",
           "quote":{"observed_utc":"2026-12-14T00:30:00Z"},
           "inactives":{"observed_utc":"2026-12-14T00:20:00Z"}}
    with pytest.raises(ValueError, match="FIXTURE_ALREADY_STARTED"):
        N.preflight(tmp_path, req, datetime(2026,12,14,1,20,tzinfo=timezone.utc))
    g, _, _, _ = N.preflight(tmp_path, req, datetime(2026,12,14,1,19,tzinfo=timezone.utc))
    assert g["game_id"] == req["game_id"]


def test_snapshots_seen_after_decision_and_old_board_refuse(tmp_path):
    now = datetime(2026,12,14,1,10,tzinfo=timezone.utc)
    req = {"schema":"nfl-private-research-run-v1","model_freeze_utc":"2026-12-13T17:15:45Z",
           "quote":{"observed_utc":"2026-12-14T00:30:00Z"},
           "inactives":{"observed_utc":"2026-12-14T01:20:00Z"}}
    with pytest.raises(ValueError, match="MANIFEST_OBSERVATION_CLOCK"):
        N.preflight(tmp_path, req, now)
    req["quote"]["observed_utc"] = "2026-12-13T21:00:00Z"
    req["inactives"]["observed_utc"] = "2026-12-14T01:00:00Z"
    with pytest.raises(ValueError, match="PUBLIC_QUOTE_STALE"):
        N.preflight(tmp_path, req, now)


def _coverage():
    return [
        dict(source="DK_PUBLIC_BOARD", market=market, selection=f"{market}-{i}",
             status="HELD" if market.startswith("1H") else "PAPER_PRICED",
             reason="FIRST_HALF_QUOTE_NOT_CAPTURED" if market.startswith("1H") else None,
             approved_stake_u=0)
        for market in ("Spread", "Total", "Moneyline", "1H Spread", "1H Total", "1H ML")
        for i in range(2)
    ] + [
        dict(source="DK_PUBLIC_TRACKER", observed_index=1, status="HELD",
             reason="NO_VERIFIED_TWO_SIDED_PLAYER_QUOTE", approved_stake_u=0),
        *[dict(source="DK_BOUND_PAIR", observed_index=1, side=side,
               status="HELD", reason="PAIR_ROSTER_ID", approved_stake_u=0)
          for side in ("OVER", "UNDER")]
    ]


def test_coverage_counts_exclude_uncaptured_halves_from_observed_sides():
    census = N.coverage_census(_coverage(), tracker_count=1, pair_count=1, full_game_only=True)
    assert census["DK_PUBLIC_BOARD"] == {
        "observed_sides": 6, "not_captured": 6, "priced": 6, "held_observed": 0}
    assert census["DK_PUBLIC_TRACKER"]["held_observed"] == 1
    assert census["DK_BOUND_PAIR"]["held_observed"] == 2


@pytest.mark.parametrize("case", ("drop", "repeat_side", "repeat_selection", "phantom_quote",
                                  "missing_reason", "positive_stake", "unknown_source"))
def test_coverage_refuses_inconsistent_dispositions(case):
    rows = _coverage()
    if case == "drop":
        rows.pop(12)
    if case == "repeat_side":
        rows[-1]["side"] = "OVER"
    if case == "repeat_selection":
        rows[1]["selection"] = rows[0]["selection"]
    if case == "phantom_quote":
        rows[6]["reason"] = None
        rows[6]["status"] = "PAPER_PRICED"
    if case == "missing_reason":
        rows[-1]["reason"] = ""
    if case == "positive_stake":
        rows[0]["approved_stake_u"] = 1
    if case == "unknown_source":
        rows[-1]["source"] = "UNKNOWN"
    with pytest.raises(ValueError, match="COVERAGE_"):
        N.coverage_census(rows, tracker_count=1, pair_count=1, full_game_only=True)


@pytest.mark.parametrize("kind", ("GAME_PAIR_RECEIPT_CLOCK", "PAIRED_PROP_RECEIPT_CLOCK"))
@pytest.mark.parametrize("stamp", ("2026-12-12T22:31:00Z", "2026-12-13T22:00:00Z",
                                   "2026-12-14T00:31:00Z"))
def test_optional_pair_receipts_refused_before_model_load(stamp, kind):
    start = datetime(2026, 12, 14, 0, 30, tzinfo=timezone.utc)
    freeze = "2026-12-13T17:15:45Z"
    with pytest.raises(ValueError, match=kind):
        N.paired_receipt_clock({"observed_utc": stamp}, freeze, start, kind)


def test_fresh_optional_pair_receipt_passes_preflight():
    start = datetime(2026, 12, 14, 0, 30, tzinfo=timezone.utc)
    N.paired_receipt_clock({"observed_utc": "2026-12-14T00:00:00Z"},
                           "2026-12-13T17:15:45Z", start, "GAME_PAIR_RECEIPT_CLOCK")


@pytest.mark.parametrize("market,selection,p_win,p_push", [
    ("1H Spread", "GB 1H -3", 0.5, 0.5),
    ("1H Spread", "BUF 1H +3", 0, 0.5),
    ("1H ML", "GB 1H ML", 1, 0),
    ("1H ML", "BUF 1H ML", 0, 0),
    ("1H Total", "1H Under 17", 0.5, 0.5),
    ("1H Total", "1H Over 17", 0, 0.5),
    ("Total", "Over 17", 1, 0),
])
def test_d2_board_emits_exact_period_and_side(market, selection, p_win, p_push):
    # GB leads at halftime in both draws but loses both games.
    # Halftime score pairs are 10–7 and 10–0, versus high-scoring regulation.
    draws = [{"pts": [[3, 7, 0, 0, 0], [0, 7, 21, 0, 0]]},
             {"pts": [[3, 7, 0, 0, 0], [0, 0, 21, 0, 0]]}]
    row = {"market": market, "selection": selection, "game": "BUF@GB", "model_p": .5}
    assert N.d2_game_prob(draws, row) == {"p_win": p_win, "p_push": p_push}
    assert N.d2_game_prob(draws, row | {"model_p": None}) is None


def test_unknown_team_selection_is_not_guessed_home():
    row = {"market": "Spread", "selection": "NYJ +3.5", "game": "BUF@GB", "model_p": .5}
    assert N.d2_game_prob([{"pts": [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0]]}], row) is None
