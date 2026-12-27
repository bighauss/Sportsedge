"""Tests for qb_check (synthetic depth charts and schedule; not real data)."""
import csv
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qb_check as Q  # noqa: E402


def chart(*qbs):
    """qbs: (name, status or '')."""
    return {"depthchart": [{"name": "Base D", "positions": {"lde": {"athletes": [{"displayName": "X"}]}}},
                           {"name": "3WR", "positions": {"qb": {"athletes": [
                               {"displayName": n, "injuries": ([{"status": s}] if s else [])} for n, s in qbs]}}}]}


FIELDS = ["gameday", "gametime", "away_team", "home_team", "away_score", "home_score", "away_qb_name", "home_qb_name"]


def history(path, upcoming_away_qb="Al Starter"):
    rows = []
    for i in range(1, 9):
        rows.append(dict(gameday=f"2026-11-{i:02d}", gametime="13:00", away_team="AAA", home_team="ZZZ",
                         away_score=20, home_score=17, away_qb_name="Al Starter", home_qb_name="Zed Starter Jr."))
    rows.append(dict(gameday="2026-12-20", gametime="13:00", away_team="AAA", home_team="OAK", away_score="",
                     home_score="", away_qb_name=upcoming_away_qb, home_qb_name="Lou Raider"))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


class ExpectedStarter(unittest.TestCase):
    def test_skips_out_and_doubtful_flags_questionable(self):
        self.assertEqual(Q.expected_starter(chart(("A", "Out"), ("B", "Doubtful"), ("C", ""))), ("C", ""))
        self.assertEqual(Q.expected_starter(chart(("A", "Questionable"), ("B", ""))), ("A", "QUESTIONABLE"))
        self.assertEqual(Q.expected_starter(chart(("A", "Injured Reserve"))), (None, "NO_QB"))
        self.assertEqual(Q.expected_starter({"depthchart": []}), (None, "NO_QB"))

    def test_name_normalization(self):
        self.assertEqual(Q.norm("Anthony Richardson Sr."), Q.norm("Anthony Richardson"))
        self.assertEqual(Q.norm("Gardner Minshew II"), Q.norm("Gardner Minshew"))
        self.assertNotEqual(Q.norm("Drew Lock"), Q.norm("Sam Darnold"))


class Check(unittest.TestCase):
    def run_check(self, charts, upcoming_away_qb="Al Starter", board=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "games.csv")
            history(p, upcoming_away_qb)
            slate = [dict(away="AAA", home="LV", **(board or {}))]
            return {r["team"]: r for r in Q.check(slate, p, "2026-12-20T15:00:00Z", charts)}

    def test_stale_listed_starter_is_warned(self):
        r = self.run_check({"AAA": chart(("Al Starter", "Out"), ("Bo Backup", "")), "LV": chart(("Lou Raider", ""))})
        self.assertEqual(r["AAA"]["espn_expected"], "Bo Backup")
        self.assertEqual((r["AAA"]["qb_new_nflverse"], r["AAA"]["qb_new_espn"]), (0, 1))
        self.assertEqual(r["AAA"]["warning"], "LISTED_QB_DISAGREES,QB_NEW_DISAGREES")
        self.assertEqual(r["LV"]["warning"], "")              # OAK alias -> LV; < 3 games -> no modal
        self.assertIsNone(r["LV"]["modal_last_n"])

    def test_agreement_and_missing_chart(self):
        r = self.run_check({"AAA": chart(("Al Starter", ""))}, board={"away_qb_new": 0})
        self.assertEqual(r["AAA"]["warning"], "")
        self.assertEqual(r["AAA"]["board_value"], 0)
        self.assertEqual(r["LV"]["warning"], "NO_CHART")

    def test_only_games_before_asof_day_count(self):
        # the upcoming row's listed QB must not enter the modal history
        r = self.run_check({"AAA": chart(("Bo Backup", ""))}, upcoming_away_qb="Bo Backup")
        self.assertEqual(r["AAA"]["modal_last_n"], "Al Starter")
        self.assertEqual((r["AAA"]["qb_new_nflverse"], r["AAA"]["qb_new_espn"]), (1, 1))

    def test_evening_run_after_utc_midnight_still_finds_tonights_game(self):
        """nflverse gameday is the US Eastern date: at 00:30Z (7:30 PM ET the day before) tonight's game is upcoming."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "games.csv")
            history(p)
            up = [r for r in csv.DictReader(open(p)) if not r["away_score"]][0]
            day = datetime.date.fromisoformat(up["gameday"])
            asof = f"{day + datetime.timedelta(days=1)}T00:30:00Z"
            slate = [dict(away=up["away_team"], home=up["home_team"])]
            for r in Q.check(slate, p, asof, {}):
                self.assertNotIn("NO_NFLVERSE_ROW", r["warning"])
        with self.assertRaises(ValueError):
            Q.eastern_day("2026-12-20T15:00:00")          # no timezone

    def test_no_nflverse_row(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "games.csv")
            history(p)
            rows = Q.check([dict(away="QQQ", home="RRR")], p, "2026-12-20T15:00:00Z", {})
        self.assertTrue(all(r["warning"].startswith("NO_NFLVERSE_ROW") for r in rows))


if __name__ == "__main__":
    unittest.main()
