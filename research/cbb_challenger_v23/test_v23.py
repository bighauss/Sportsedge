import sys, os, unittest
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prospective_v23 as p, market_residual as mr


def ev(i, utc, done=True, hs=70, as_=60):
    return dict(id=str(i), date=utc, competitions=[dict(neutralSite=False, status=dict(type=dict(completed=done)),
                competitors=[dict(homeAway="home", id="h", score=str(hs), linescores=[{}, {}]), dict(homeAway="away", id="a", score=str(as_), linescores=[{}, {}])])])


class D15(unittest.TestCase):
    def test_refresh_fills_gap_and_respects_boundary(self):
        rows = [dict(id="old", day="2026-12-01", utc="2026-12-01T20:00Z")]
        sb = {"2026-12-02": {"events": [ev(1, "2026-12-03T03:30Z"), ev(2, "2026-12-02T23:00Z", done=False)]},
              "2026-12-03": {"events": [ev(3, "2026-12-03T23:00Z")]}}
        new, add = p.refresh(rows, "2026-12-03", fetch=lambda d: sb.get(d, {"events": []}))
        ids = {r["id"] for r in add}
        self.assertEqual(ids, {"1"})                 # 9:30 PM CT Dec 2 game counts as Dec 2; unfinished game skipped
        self.assertNotIn("3", ids)                   # capture-day games never used
        tr = p.training_rows(new, "2026-12-03")
        self.assertTrue(all(r["day"] < "2026-12-03" for r in tr))
        self.assertEqual(max(r["day"] for r in tr), "2026-12-02")

    def test_late_night_utc_maps_to_previous_local_day(self):
        r = p.completed_from_scoreboard({"events": [ev(9, "2026-12-03T05:30Z")]}, lambda d: 2027)[0]
        self.assertEqual(r["day"], "2026-12-02")


class Residual(unittest.TestCase):
    def test_fit_float_penalty_regression(self):
        """v2.3 bug: integer lam_team made the penalty vector integer, zeroing small penalties -> singular matrix."""
        g = dict(home="a", away="b", neutral=False)
        tr = [dict(g=g, model=1.0, market=0.5, actual=3.0) for _ in range(10)]
        m = mr.fit(tr, "margin", 200, False, False)
        self.assertAlmostEqual(mr.predict(m, tr[0], "margin"), 2.5, places=2)


if __name__ == "__main__":
    unittest.main()


def test_d17_grade_dates_include_us_evening_board():
    import prospective_v23 as p
    rows = [{"tip_utc": "2026-12-03T03:30Z"}, {"tip_utc": "2026-12-03T17:00Z"}]
    d = p.grade_dates(rows)
    assert "2026-12-02" in d and "2026-12-03" in d
