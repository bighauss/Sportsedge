import csv
import io
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nfl_muse_to_bridge as C  # noqa: E402
import run_it_bridge as B  # noqa: E402
import run_it_bridge_main as M  # noqa: E402


def cap(market, line="", o="-110", u="-110", team="", player="", game="TB @ BAL"):
    return {"player": player, "team": team, "game": game, "market": market, "line": line,
            "over_price": o, "under_price": u}


ROWS = [cap("Spread", "-2.5", "-108", "-111"), cap("Alt Spread", "+3.5", "+180", "-230"),
        cap("Total", "43.5"), cap("Moneyline", "", "-135", "+115"),
        cap("Team Total", "22.5", team="BAL"), cap("Alt Team Total", "17.5", "+200", "-260", team="TB"),
        cap("Anytime TD", "0.5", "+500", "-900", team="TB", player="Chris Godwin"),
        cap("Receiving Yards", "60.5", team="TB", player="Mike Evans"),
        cap("Longest Reception", "20.5", team="TB", player="Mike Evans"),
        cap("Receptions", "3.5", team="", player="Nobody")]
INACT = [{"game": "TB @ BAL", "team": "Tampa Bay Buccaneers", "player": "Chris Godwin Jr."}]


class Convert(unittest.TestCase):
    def test_every_row_mapped_or_skipped_with_reason(self):
        g, p, ina, skipped = C.convert(ROWS, INACT)
        self.assertEqual(len(g) + len(p) + sum(skipped.values()), len(ROWS))
        self.assertEqual(skipped, {"UNSUPPORTED_MARKET:Longest Reception": 1, "PROP_IDENTITY": 1})
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "-2.5", "-108", "-111", ""], g)
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "3.5", "+180", "-230", ""], g)
        self.assertIn(["BAL", "TB", "team_total", "FG", "away", "17.5", "+200", "-260", ""], g)
        self.assertEqual(ina, ["Chris Godwin Jr.|TB"])

    def test_dst_anytime_routes_to_d2_and_retains_quote_through_bridge(self):
        rows = [cap("Anytime TD", "0.5", "+550", "", team="BAL", player="BAL D/ST"),
                cap("Anytime TD", "1", "+700", "", team="TB", player="Tampa Bay Buccaneers D/ST"),
                cap("Anytime TD", "0.5", "+250", "", team="TB", player="Mike Evans")]
        games, props, inactive, skipped = C.convert(rows, [])
        self.assertEqual((len(games), len(props), skipped), (2, 1, {}))
        reqs = C.requests(games, props, inactive, request_id="nfl-dst-test",
                          captured_utc="2026-12-13T16:24:00Z", week=14, hold_teams="")
        now = datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc)
        text, excluded, counts = B.normalize_nfl(reqs[0]["games_csv"], reqs[0]["props_csv"],
                                                reqs[0]["captured_utc"], now)
        self.assertEqual((excluded, counts["games_kept"], counts["props_kept"]), ([], 2, 1))
        board = list(csv.DictReader(io.StringIO(json.loads(text)["games_csv"])))
        self.assertEqual([(r["market"], r["side"], r["selection"], r["line"],
                           r["price_a"], r["price_b"]) for r in board],
                         [("defensive_touchdowns", "home", "over", "0.5", "+550", ""),
                          ("defensive_touchdowns", "away", "over", "0.5", "+700", "")])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_drive_sim"))
        import d2_board as D2
        outcomes = [D2.D.blank_outcome() for _ in range(4)]
        outcomes[0]["opp_tds"] = [1, 0]
        outcomes[1]["opp_tds"] = [0, 1]
        outcomes[2]["opp_tds"] = [0, 1]
        priced, rejected = D2.price_board(board, lambda *_: outcomes)
        self.assertEqual(rejected, [])
        self.assertEqual([r["p_a"] for r in priced], [.25, .50])
        self.assertTrue(all(r["ev_b"] is None for r in priced))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        rendered, rejected = R.game_rows({"rows": priced})
        self.assertEqual(rejected, {})
        self.assertEqual([r["price"] for r in rendered], ["+550", "+700"])
        self.assertIn("defensive_touchdowns home over 0.5", rendered[0]["what"])
        self.assertIn("defensive_touchdowns away over 0.5", rendered[1]["what"])

    def test_dst_mismatched_identity_or_non_anytime_quote_fails_closed(self):
        rows = [cap("Anytime TD", "0.5", "+550", "", team="TB", player="BAL D/ST"),
                cap("Anytime TD", "0.5", "+550", "", team="KC", player="KC D/ST"),
                cap("Anytime TD", "2", "+550", "", team="BAL", player="BAL D/ST"),
                cap("Anytime TD", "0.5", "+550", "-700", team="BAL", player="BAL D/ST")]
        g, p, _, skipped = C.convert(rows, [])
        self.assertEqual((g, p), ([], []))
        self.assertEqual(skipped, {"DST_IDENTITY": 2, "DST_QUOTE": 2})

    def test_alt_spread_without_main_line_is_skipped(self):
        g, _, _, skipped = C.convert([cap("Alt Spread", "+3.5")], [])
        self.assertEqual((g, skipped), ([], {"SPREAD_NO_MAIN_LINE": 1}))

    def test_requests_split_and_bridge_accepts_and_excludes_inactive(self):
        g, p, ina, _ = C.convert(ROWS, INACT)
        reqs = C.requests(g, p * 200, ina, request_id="nfl-conv-1", captured_utc="2026-12-13T16:24:00Z",
                          week=14, hold_teams="NO,MIA", limit=4000)
        self.assertGreater(len(reqs), 1)
        parsed = [B.parse_comment(C.comment(r)) for r in reqs]
        full = B.assemble(parsed)
        now = datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc)
        st, acc = M.prepare([(None, r) for r in parsed], now)
        self.assertEqual(st, "ok")
        self.assertEqual(acc["counts"]["games_kept"], 6)
        self.assertEqual(acc["counts"]["props_kept"], 0)  # 200 Evans rows held as Godwin teammates
        self.assertEqual(sum(e["reason"] == "PROP_PLAYER_INACTIVE" for e in acc["exclusions"]), 200)
        self.assertEqual(sum(e["reason"] == "PROP_TEAMMATE_OF_INACTIVE_HELD" for e in acc["exclusions"]), 200)
        self.assertEqual(full["props_csv"].count("player,team"), 1)


if __name__ == "__main__":
    unittest.main()
