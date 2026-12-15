from sportsedge.control_center_nfl_board import build_nfl_replay_board
from sportsedge.test_control_center_capture import START, NOW, csv_bytes, event, rec


def _rows():
    return [["BUF @ GB", label, "", "", line, "-117", "+102", START]
            for label, line in (("Spread","-2.5"),("Total","51.5"),("Moneyline",""),
                                ("1H Spread","-1.5"),("1H Total","25.5"),("1H Moneyline",""),
                                ("Alt Spread","+4.5"))]


def test_maps_exact_main_pairs_and_holds_alternates():
    raw = csv_bytes(_rows())
    board, report = build_nfl_replay_board(raw, rec(raw,7), event(away="BUF",home="GB"), NOW)
    assert report["counts"] == {"MAPPED_TO_R2_REPLAY":6,"NOT_R2_GAME_MARKET":1}
    b, = board["games"]
    assert (b["home"], b["away"], b["spread"], b["sp_h"], b["sp_a"]) == ("GB","BUF",-2.5,-117,102)
    assert (b["h1_spread"], b["h1_h"], b["h1_a"], b["o"], b["u"]) == (-1.5,-117,102,-117,102)
    assert board["props"] == []
    assert "-117" not in str(report)


def test_malformed_or_duplicate_main_pair_blocks_fixture_not_other_rows():
    for choice in ("missing", "duplicate", "invalid", "moneyline_with_line"):
        rows = _rows()
        if choice == "missing":
            rows[0][5] = ""
        elif choice == "duplicate":
            rows.append(rows[0].copy())
        elif choice == "invalid":
            rows[0][4] = "-2.7"
        else:
            rows[2][4] = "3"
        raw = csv_bytes(rows)
        board, report = build_nfl_replay_board(raw,rec(raw,len(rows)),event(away="BUF",home="GB"),NOW)
        assert board["games"] == []
        assert sum(report["counts"].values()) == len(rows)
        assert report["counts"].get("MAPPED_TO_R2_REPLAY",0) == 0


def test_replay_requires_exact_pinned_schedule_and_emits_verified_fixture():
    from hashlib import sha256
    import pytest
    from sportsedge.control_center_capture import CaptureError
    from sportsedge.control_center_nfl_board import NflverseFixtureCrosswalk, build_nfl_bound_replay_board
    from sportsedge.control_center_pipeline import _pack

    raw = csv_bytes(_rows())
    match = event(away="BUF", home="GB")
    pair = NflverseFixtureCrosswalk(match.event_id, "2026_14_BUF_GB")
    header = b"game_id,gameday,gametime,away_team,home_team,away_score,home_score\n"
    exact = b"2026_14_BUF_GB,2026-12-14,19:20,BUF,GB,,\n"
    rematch = b"2026_15_BUF_GB,2026-12-21,19:20,BUF,GB,,\n"

    def build(history, binding=pair, approved_digest=None, clock=NOW):
        return build_nfl_bound_replay_board(
            raw, rec(raw, len(_rows())), match, clock, binding, history,
            approved_digest if approved_digest is not None else sha256(history).hexdigest(),
        )

    history = header + rematch + exact
    board, report = build(history)
    game, = board["games"]
    assert (game["game_id"], game["kickoff_utc"]) == ("2026_14_BUF_GB", match.kickoff_utc)
    assert report["board_sha256"] == sha256(_pack(board)).hexdigest()
    assert report["history_sha256"] == sha256(history).hexdigest()
    assert report["counts"] == {"MAPPED_TO_R2_REPLAY": 6, "NOT_R2_GAME_MARKET": 1}

    for bad in (
        header + rematch, header + exact * 2, header + exact.replace(b"19:20", b"19:21"),
        header + exact.replace(b"BUF,GB", b"GB,BUF"), header + exact[:-1] + b"7\n",
        header + exact[:-1] + b",extra\n", header + exact[:-2] + b"\n",
        header.replace(b"gameday", b"game_id") + exact,
    ):
        with pytest.raises(CaptureError, match="NFL_REPLAY_HISTORY_FIXTURE_UNVERIFIED"):
            build(bad)
    with pytest.raises(CaptureError, match="NFL_REPLAY_HISTORY_FIXTURE_UNVERIFIED"):
        build(history, clock=match.kickoff_utc)
    with pytest.raises(CaptureError, match="NFL_REPLAY_HISTORY_HASH_MISMATCH"):
        build(history, approved_digest="a" * 64)
    for crosswalk in (
        NflverseFixtureCrosswalk("wrong-event", pair.nflverse_game_id),
        NflverseFixtureCrosswalk(match.event_id, "401999999"),
    ):
        with pytest.raises(CaptureError, match="NFL_REPLAY_CROSSWALK_INVALID"):
            build(history, crosswalk)


def test_bound_board_and_r2_resolve_same_fixture_with_bom_or_plain_csv(tmp_path):
    from hashlib import sha256
    from sportsedge.control_center_nfl_board import NflverseFixtureCrosswalk, build_nfl_bound_replay_board
    from models.nfl.runit_nfl import slate_inputs_from_history

    raw = csv_bytes(_rows())
    match = event(away="BUF", home="GB")
    pair = NflverseFixtureCrosswalk(match.event_id, "2026_14_BUF_GB")
    header = "game_id,gameday,gametime,away_team,home_team,away_score,home_score,roof\n"
    exact = "2026_14_BUF_GB,2026-12-14,19:20,BUF,GB,,,outdoors\n"
    other = "2026_15_BUF_GB,2026-12-21,19:20,BUF,GB,,,dome\n"
    path = tmp_path / "schedule.csv"
    resolved = []
    for encoding in ("utf-8", "utf-8-sig"):
        history = (header + other + exact).encode(encoding)
        pin = sha256(history).hexdigest()
        board, receipt = build_nfl_bound_replay_board(
            raw, rec(raw, len(_rows())), match, NOW, pair, history, pin,
        )
        assert receipt["history_sha256"] == pin
        path.write_bytes(history)
        games, _ = slate_inputs_from_history(path, board["games"], NOW)
        game, = games
        assert game["game_id"] == pair.nflverse_game_id
        assert game["kickoff_utc"] == match.kickoff_utc
        assert game["roof"] == "outdoors"
        assert not game.get("_schedule_context_hold")
        resolved.append(game)
    assert resolved[0] == resolved[1]
