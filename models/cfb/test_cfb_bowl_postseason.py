"""Bowl season: opt-in CFBD postseason games, passed to the frozen model with the prior faded."""
import json, unittest, urllib.parse

import cfb_run_it as R
import sportsedge_cfb_model as M


def fake_fetch(urls):
    def f(url, key):
        urls.append(url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        path = urllib.parse.urlparse(url).path
        if path == "/games":
            if q["seasonType"] == ["postseason"]:
                return json.dumps([{"id": 900, "week": 1, "homeTeam": "A", "awayTeam": "B", "neutralSite": True}]).encode()
            return json.dumps([{"id": 1, "week": 14}, {"id": 2, "week": 15}]).encode()
        if path == "/stats/season/advanced":
            return json.dumps([{"team": "A"}, {"team": "B"}]).encode()
        if path == "/teams/fbs":
            return json.dumps([{"school": "A"}, {"school": "B"}]).encode()
        return b"[]"
    return f


class BowlPostseason(unittest.TestCase):
    def test_default_requests_regular_season_only(self):
        urls = []
        cap, raw, _ = R.capture_cfbd(2026, "k", fetch=fake_fetch(urls))
        self.assertFalse(any("postseason" in u for u in urls))
        self.assertEqual([g["id"] for g in cap["games"]], [1, 2])

    def test_opt_in_merges_postseason_with_late_week(self):
        urls = []
        cap, raw, receipts = R.capture_cfbd(2026, "k", fetch=fake_fetch(urls), include_postseason=True)
        self.assertTrue(any("seasonType=postseason" in u for u in urls))
        bowl = [g for g in cap["games"] if g["id"] == 900][0]
        self.assertEqual((bowl["week"], bowl["cfbd_week"]), (16, 1))
        self.assertIn("games_postseason", raw)                       # original bytes kept for the archive
        self.assertIn("games_postseason", {r["source"] for r in receipts})
        self.assertNotIn("games_postseason", cap)
        self.assertGreaterEqual(bowl["week"], M.PRIOR_FADE_WEEK)     # preseason prior fully faded

    def test_postseason_id_collision_fails_closed(self):
        with self.assertRaises(R.Fail):
            R.merge_postseason([{"id": 5, "week": 14}], [{"id": 5, "week": 1}])

    def test_malformed_postseason_fails_closed(self):
        with self.assertRaises(R.Fail):
            R.merge_postseason([{"id": 5, "week": 14}], {"not": "a list"})


if __name__ == "__main__":
    unittest.main()


class BowlOptOutGate(unittest.TestCase):
    def test_postseason_without_injury_file_exits_2(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "intake.json"); open(p, "w").write(json.dumps({"lines": []}))
            self.assertEqual(R.main([p, "--season", "2026", "--include-postseason", "--out", d]), 2)
