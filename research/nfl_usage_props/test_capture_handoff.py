"""Synthetic U1 capture -> CSV -> experimental renderer contract; no genuine DK quotes."""
import csv
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from io import StringIO

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cli as C  # noqa: E402

sys.path.insert(0, str(HERE.parent / "nfl_experimental_card"))
import render as R  # noqa: E402


class SyntheticProjection:
    meta = {"p": {"name": "Example Player", "team": "KC"}}

    def project(self, pid, team):
        return {"rec": 5.0}, {}


def row(**kw):
    return {"player": "Example Player", "team": "KC", "market": "Receptions",
            "line": "4.5", "book": "DK", **kw}


def test_documented_capture_columns_reach_renderer():
    source = [
        row(over_price="-110", under_price="+105"),
        row(price_over="+105", price_under="-115"),
        row(line="5", over_price="+120", under_price=""),
    ]
    projected = C.price_rows(SyntheticProjection(), source, C.U.DEFAULT)
    assert all(p["status"] == "PROJECTED" for p in projected)
    assert projected[0]["over_price"] == "-110" and projected[0]["under_price"] == "+105"
    assert projected[0]["price_over"] == "-110" and projected[0]["price_under"] == "+105"
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "u1.csv"
        C.write_csv(output, projected)
        with output.open() as handle:
            rendered, skipped = R.prop_rows(list(csv.DictReader(handle)))
    assert not skipped and len(rendered) == 5
    assert [r["price"] for r in rendered] == ["-110", "+105", "+105", "-115", "+120"]
    assert rendered[-1]["p"] == projected[-1]["p_over"] + projected[-1]["p_push"]


def test_conflicting_alias_and_other_book_are_held_without_losing_rows():
    source = [
        row(over_price="-110", under_price="-110", price_over="+200", price_under="-110"),
        row(over_price="-110", under_price="-110", book="OTHER"),
        row(over_price="-110", under_price="-110", price_over="", price_under=""),
    ]
    projected = C.price_rows(SyntheticProjection(), source, C.U.DEFAULT)
    assert len(projected) == len(source)
    assert [p["status"] for p in projected] == ["PRICE_ALIAS_CONFLICT", "BOOK_NOT_DK", "PROJECTED"]
    assert projected[0]["over_price"] == "-110" and projected[0]["price_over"] == "+200"
    rendered, skipped = R.prop_rows(projected)
    assert len(rendered) == 2
    assert skipped == {"PRICE_ALIAS_CONFLICT": 1, "BOOK_NOT_DK": 1}


def test_prices_do_not_change_projection():
    source = [row(over_price="-110", under_price="-110"),
              row(over_price="+450", under_price="-700"), row()]
    projected = C.price_rows(SyntheticProjection(), source, C.U.DEFAULT)
    keys = ("u1_mean", "p_over", "p_under", "p_push")
    assert all(p["status"] == "PROJECTED" for p in projected)
    assert len({tuple(p[k] for k in keys) for p in projected}) == 1


def test_private_warehouse_refresh_cli_end_to_end():
    # One synthetic historical season with a prior week and target-week leakage probe.
    U = C.U
    fields = ["player_id", "player_display_name", "position", "team", "season",
              "week", "season_type", "game_id", *U.SRC.values()]
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for week in (1, 2):
        shared = {"team": "KC", "season": 2019, "week": week, "season_type": "REG",
                  "game_id": f"2019_{week}_EXAMPLE"}
        writer.writerow(dict(shared, player_id="q", player_display_name="Example QB",
                             position="QB", attempts=30))
        writer.writerow(dict(shared, player_id="p", player_display_name="Example Player",
                             position="WR", targets=8 if week == 1 else 99, receptions=5))
    pbp = ("game_id,posteam,yardline_100,rush_attempt,pass_attempt,"
           "rusher_player_id,receiver_player_id\n")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        wh = root / "wh"
        observed = "2019-09-01T00:00:00Z"
        freeze = "2019-09-02T00:00:00Z"
        U.WH.capture("stats_player_week_2019", buf.getvalue().encode(), observed,
                     "https://example.invalid/stats.csv", wh)
        U.WH.capture("pbp_2019", pbp.encode(), observed, "https://example.invalid/pbp.csv", wh)
        board = root / "board.csv"
        board.write_text("player,team,market,line,book,over_price,under_price\n"
                         "Example Player,KC,Receptions,4.5,DK,-110,+105\n")
        params = root / "params.json"
        params.write_text(json.dumps(U.DEFAULT))
        output = root / "u1.csv"
        assert C.main(["--wh", str(wh), "--season", "2019", "--week", "2",
                       "--freeze-utc", freeze, "--lines", str(board),
                       "--params", str(params), "--out", str(output)]) == 0
        with output.open() as handle:
            projected = list(csv.DictReader(handle))
        assert len(projected) == 1 and projected[0]["status"] == "PROJECTED"
        assert abs(float(projected[0]["tgt_share"]) - 8 / 30) < 0.0001
        assert output.stat().st_mode & 0o077 == 0
        rendered, skipped = R.prop_rows(projected)
        assert not skipped and [r["price"] for r in rendered] == ["-110", "+105"]
