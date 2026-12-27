"""CFB intake cases that deliberate breaks passed unseen (synthetic prices)."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_dk_csv_intake as C
import cfb_run_it as R
from test_cfb_intake_boundary_review import GAMES, convert, row

HALF = lambda **kw: row(**{**dict(market="1H Total", line="24.5"), **kw})  # noqa: E731


class IntakeMutation(unittest.TestCase):
    def test_one_changed_price_is_a_conflict(self):
        for other in (dict(over_price="-115"), dict(under_price="-115"), dict(under_price="")):
            with self.subTest(other=other), self.assertRaisesRegex(C.IntakeError, "CONFLICTING_DUPLICATE"):
                convert([row(), row(**other)])

    def test_either_side_missing_leaves_the_market_out(self):
        for market, team, line, keys in (
                ("Spread", "", "-3.5", ("spread",)), ("Moneyline", "", "", ("homeMoneyline", "awayMoneyline")),
                ("Total", "", "51.5", ("overUnder",)), ("Team Total", "Beta", "27.5", ("homeTT",)), ("Team Total", "Alpha", "20.5", ("awayTT",))):
            for side in ("over_price", "under_price"):
                with self.subTest(market=market, team=team, side=side):
                    lines, report = convert([HALF(), row(market=market, team=team, line=line, **{side: ""})])
                    assert lines[0]["h1Total"] == 24.5 and not set(keys) & set(lines[0])
                    assert [s for _, s in report if s.startswith("ONE_SIDED " + market)]

    def test_team_total_without_a_line_is_held(self):
        lines, report = convert([HALF(), row(market="Team Total", team="Beta", line="")])
        assert "homeTT" not in lines[0] and ("Alpha @ Beta", "NO_LINE Team Total Beta") in report

    def test_even_money_written_two_ways_is_one_price_and_no_favourite(self):
        lines, _ = convert([row(over_price="+100", under_price="-120"), row(over_price="-100", under_price="-120"),
                            row(market="Moneyline", line="", over_price="+100", under_price="-100")])
        assert (lines[0]["spread"], lines[0]["homeMoneyline"]) == (-3.5, 100)

    def test_moneyline_blowout_is_not_mistaken_for_an_alternate(self):
        lines, report = convert([row(market="Moneyline", line="", over_price="-900", under_price="+600")])
        assert lines[0]["homeMoneyline"] == -900 and report == [("Alpha @ Beta", "OK")]

    def test_alternate_only_board_and_schedule_clock(self):
        lines, _ = convert([row(market="Alt Spread", line="-6.5", over_price="+130", under_price="-155")])
        assert lines[0]["altSpreads"] == [[-6.5, 130, -155]]
        with self.assertRaisesRegex(C.IntakeError, "KICKOFF_TIMEZONE_REQUIRED"):
            convert([row()], [dict(GAMES[0], startDate="2026-12-19T20:00:00")])

    def test_schedule_is_read_for_the_season_parts_asked(self):
        asked = []
        fake = lambda url, key: asked.append((url.split("seasonType=")[1].split("&")[0], key)) or [url]  # noqa: E731
        with mock.patch.object(R, "http_json", fake), mock.patch.dict(os.environ, {"CFBD_API_KEY": "synthetic"}):
            assert len(C.fetch_games(2026, "both")) == 2 and len(C.fetch_games(2026, "postseason")) == 1
            assert asked == [("regular", "synthetic"), ("postseason", "synthetic"), ("postseason", "synthetic")]
            del os.environ["CFBD_API_KEY"]
            with self.assertRaisesRegex(C.IntakeError, "CFBD_API_KEY_ABSENT"):
                C.fetch_games(2026, "both")
        assert len(asked) == 3


if __name__ == "__main__":
    unittest.main()
