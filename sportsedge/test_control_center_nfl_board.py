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
