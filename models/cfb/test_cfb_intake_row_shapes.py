"""One odd line record costs that game or market, by name, never the whole run. PAPER / 0u. Made-up prices."""
import copy, datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402
import test_cfb_run_it as F  # noqa: E402

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")      # the fixture game is at 2:30 PM CT


def go(cap=None, now=NOW, **k):
    i = copy.deepcopy(F.INTAKE)
    i["lines"] = [dict(i["lines"][0], **k), i["lines"][1]]
    i["props"] = []
    cap = cap or F.fixture()
    card, projs, wh, _ = R.run(i, cap, now, lambda *_: cap["_weather"])
    return len(projs), " | ".join(f"{a}: {b}" for a, b in wh)


class Shapes(unittest.TestCase):
    def test_kickoff_text(self):
        for good in ("2:30 PM", "2:30 PM CT", "02:30 pm", "14:30", "14:30 CT"):
            self.assertEqual(go(kickoff_ct=good)[0], 1, good)
        for bad in ("8:30 PM", "20:30"):
            n, wh = go(kickoff_ct=bad)
            self.assertEqual(n, 0)
            self.assertIn("kickoff mismatch", wh)
        for unread in ("soon", "2:30", 1430):
            n, wh = go(kickoff_ct=unread)
            self.assertEqual(n, 0)
            self.assertIn("UCLA @ Michigan: KICKOFF_CT_UNREADABLE", wh)

    def test_kickoff_text_either_side_of_midnight(self):
        cap = F.fixture()
        cap["games"][0]["startDate"] = "2026-11-22T05:55:00Z"        # 11:55 PM CT; DK says 12:05 AM
        self.assertEqual(go(cap, kickoff_ct="12:05 AM")[0], 1)

    def test_a_line_without_both_team_names(self):
        for k in ({"awayTeam": None}, {"homeTeam": 7}, {"awayTeam": " "}):
            n, wh = go(**k)
            self.assertEqual(n, 0)
            self.assertIn("LINE_NEEDS_TWO_TEAM_NAMES", wh)
            self.assertIn("LSU @ Tenness", wh)                    # the other record is still read

    def test_half_a_market_is_named(self):
        for k, market in (({"spreadAwayOdds": None}, "Spread"), ({"spread": None}, "Spread"), ({"overUnder": None}, "Total"),
                          ({"homeMoneyline": None}, "ML"), ({"h1Total": 20.5, "h1Over": -110}, "1H Total")):
            n, wh = go(**k)
            self.assertEqual(n, 1)
            self.assertIn(f"UCLA @ Michigan: {market}: INCOMPLETE_QUOTE", wh)


if __name__ == "__main__":
    unittest.main()
