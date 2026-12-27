"""Second-source final confirmation for CBB grading: CBBD final must match an ESPN completed game. PAPER/0u."""
import json, os, sys, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(__file__))
import cbb_second_source as SS  # noqa: E402

TIP = datetime(2026, 12, 12, 21, 30, tzinfo=timezone.utc)


def sb(*games):
    ev = []
    for i, (start, hs, as_, done) in enumerate(games):
        ev.append({"id": str(900 + i), "date": start, "competitions": [{"status": {"type": {"completed": done}},
                   "competitors": [{"homeAway": "home", "score": str(hs), "team": {"id": "1"}},
                                   {"homeAway": "away", "score": str(as_), "team": {"id": "2"}}]}]})
    return json.dumps({"events": ev}).encode()


class SecondSource(unittest.TestCase):
    def test_agree(self):
        ev = SS.espn_events([sb(("2026-12-12T21:30Z", 75, 70, True))])
        self.assertEqual(SS.confirm(75, 70, TIP, ev), ("SECOND_SOURCE_AGREES", "900"))

    def test_score_mismatch_holds(self):
        ev = SS.espn_events([sb(("2026-12-12T21:30Z", 75, 72, True))])
        self.assertEqual(SS.confirm(75, 70, TIP, ev)[0], "SECOND_SOURCE_UNCONFIRMED")

    def test_reversed_orientation_holds(self):
        ev = SS.espn_events([sb(("2026-12-12T21:30Z", 70, 75, True))])
        self.assertEqual(SS.confirm(75, 70, TIP, ev)[0], "SECOND_SOURCE_HOME_AWAY_REVERSED")

    def test_outside_window_or_not_completed_ignored(self):
        ev = SS.espn_events([sb(("2026-12-13T02:00Z", 75, 70, True), ("2026-12-12T21:30Z", 75, 70, False))])
        self.assertEqual(SS.confirm(75, 70, TIP, ev)[0], "SECOND_SOURCE_UNCONFIRMED")

    def named(self, home, away, hs=75, as_=70):
        t = lambda side, n, s: {"homeAway": side, "score": str(s), "team": {"location": n, "displayName": n + " Bears"}}
        return SS.espn_events([json.dumps({"events": [{"id": "901", "date": "2026-12-12T21:30Z", "competitions": [
            {"status": {"type": {"completed": True}}, "competitors": [t("home", home, hs), t("away", away, as_)]}]}]}).encode()])

    def test_same_score_in_another_game_cannot_confirm(self):
        # Season 2026-27 schedule: 1.7% of slightly wrong finals matched some other game's score in the window.
        self.assertEqual(SS.confirm(75, 70, TIP, self.named("Duke", "Kansas"), teams=("Drake", "Belmont"))[0],
                         "SECOND_SOURCE_DIFFERENT_GAME")

    def test_team_names_match_loosely_but_generic_words_do_not_count(self):
        ev = self.named("NC State", "Hawai'i")
        self.assertEqual(SS.confirm(75, 70, TIP, ev, teams=("North Carolina State", "Hawaii"))[0], "SECOND_SOURCE_AGREES")
        self.assertEqual(SS.confirm(75, 70, TIP, self.named("Ohio State", "Texas Tech"),
                                    teams=("Boise State", "Virginia Tech"))[0], "SECOND_SOURCE_DIFFERENT_GAME")

    def test_unnamed_event_cannot_confirm_a_named_game(self):
        ev = SS.espn_events([sb(("2026-12-12T21:30Z", 75, 70, True))])
        self.assertEqual(SS.confirm(75, 70, TIP, ev, teams=("Duke", "Kansas"))[0], "SECOND_SOURCE_DIFFERENT_GAME")

    def test_malformed_payload_refused(self):
        with self.assertRaisesRegex(ValueError, "ESPN_SCOREBOARD_INVALID"):
            SS.espn_events([b"not json"])


if __name__ == "__main__":
    unittest.main()
