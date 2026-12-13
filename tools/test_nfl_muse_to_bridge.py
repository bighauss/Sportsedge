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
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "-2.5", "-108", "-111"], [r[:8] for r in g])
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "3.5", "+180", "-230"], [r[:8] for r in g])
        self.assertIn(["BAL", "TB", "team_total", "FG", "away", "17.5", "+200", "-260"], [r[:8] for r in g])
        self.assertEqual(ina, ["Chris Godwin Jr.|TB"])

    def test_dk_source_family_and_fixture_survive_bridge_normalization(self):
        import csv, io, json
        g, p, ina, _ = C.convert(ROWS, INACT)
        reqs = C.requests(g, p, ina, request_id="nfl-lineage-1", captured_utc="2026-12-13T16:24:00Z",
                         week=14, hold_teams="")
        st, acc = M.prepare([(None, r) for r in reqs], datetime(2026,12,13,16,30,tzinfo=timezone.utc))
        self.assertEqual(st, "ok")
        inp = json.loads(acc["input"])
        games = list(csv.DictReader(io.StringIO(inp["games_csv"])))
        alt = next(r for r in games if r["market"] == "team_total" and r["side"] == "away")
        self.assertEqual((alt["source_family"], alt["game"], alt["capture_row"]),
                         ("Alt Team Total", "TB @ BAL", "7"))
        proj = next(csv.DictReader(io.StringIO(inp["props_csv"])))
        self.assertEqual((proj["game"], proj["source_family"], proj["capture_row"]),
                         ("TB @ BAL", "Receiving Yards", "9"))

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
        self.assertEqual(acc["counts"]["props_kept"], 200)  # 200 Evans rows kept, 200 Godwin rows excluded
        self.assertEqual(sum(e["reason"] == "PROP_PLAYER_INACTIVE" for e in acc["exclusions"]), 200)
        self.assertEqual(full["props_csv"].count("player,team"), 1)


if __name__ == "__main__":
    unittest.main()
