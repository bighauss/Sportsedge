import unittest

from research.pga.pga_id_map import (
    UNKNOWN_COURSE,
    UNKNOWN_PAR,
    UNKNOWN_YARDAGE,
    IdMap,
    build,
    event_id_for_label,
    lookup_event,
    lookup_player,
)

ROWS = [
    {"season": 2024, "event_id": "4011", "event_name": "The Masters",
     "player_id": "p1", "player_name": "Scottie S.", "round": 1},
    {"season": 2024, "event_id": "4011", "event_name": "The Masters",
     "player_id": "p2", "player_name": "Rory M.", "round": 1},
    {"season": 2025, "event_id": "4011", "event_name": "Masters Tournament",
     "player_id": "p1", "player_name": "Scottie S.", "round": 1},
    {"season": 2025, "event_id": "4099", "event_name": "The Open Championship",
     "player_id": "p1", "player_name": "Scottie Scheffler", "round": 2},
]


class IdMapTests(unittest.TestCase):
    def setUp(self):
        self.m = build(ROWS)

    def test_golfer_folds_names_and_events(self):
        g = lookup_player(self.m, "p1")
        self.assertEqual(g.player_id, "p1")
        self.assertIn("Scottie S.", g.names)
        self.assertIn("Scottie Scheffler", g.names)
        self.assertEqual(set(g.events), {"4011", "4099"})

    def test_event_keeps_labels_and_seasons(self):
        e = lookup_event(self.m, "4011")
        self.assertEqual(set(e.labels), {"The Masters", "Masters Tournament"})
        self.assertEqual(set(e.seasons), {2024, 2025})

    def test_course_never_inferred(self):
        e = lookup_event(self.m, "4011")
        self.assertEqual(e.course, UNKNOWN_COURSE)
        self.assertEqual(e.course_par, UNKNOWN_PAR)
        self.assertEqual(e.course_yardage, UNKNOWN_YARDAGE)

    def test_exact_label_lookup_per_season(self):
        self.assertEqual(event_id_for_label(self.m, "The Masters", season=2024), "4011")
        self.assertIsNone(event_id_for_label(self.m, "The Masters", season=2025))
        self.assertIsNone(event_id_for_label(self.m, "Masters", season=2024))  # no fuzzy match

    def test_missing_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "ROW_MISSING_ID"):
            build([{"event_id": "4011", "player_name": "x"}])
        with self.assertRaisesRegex(ValueError, "ROW_MISSING_ID"):
            build([{"player_id": "p1", "event_name": "x"}])

    def test_course_field_in_row_rejected(self):
        with self.assertRaisesRegex(ValueError, "COURSE_FIELD_UNEXPECTED"):
            build([dict(ROWS[0], course="Augusta National")])

    def test_ambiguous_label_has_no_match(self):
        for rows in (ROWS, ROWS[::-1]):
            m = build(rows + [dict(ROWS[0], event_id="9999")])
            self.assertIsNone(event_id_for_label(m, "The Masters", season=2024))

    def test_round_without_season_joins_unique_calendar(self):
        row = dict(ROWS[0])
        del row["season"]
        cal = [{"event_id": "4011", "season": 2024, "label": "Masters"}]
        m = build([row], calendar=cal)
        self.assertEqual(event_id_for_label(m, "Masters", season=2024), "4011")
        self.assertEqual(event_id_for_label(m, "The Masters", season=2024), "4011")
        m = build([row], calendar=cal + [dict(cal[0], season=2025)])
        self.assertIsNone(event_id_for_label(m, "The Masters", season=2024))

    def test_spaces_around_an_id_do_not_make_a_second_golfer(self):
        """Regression: " 12" and "12" were two golfers and "e1 " was a second event."""
        m = build([dict(player_id=" 12", event_id="e1", player_name="A"), dict(player_id=12, event_id="e1 ", player_name="A")])
        self.assertEqual((list(m.golfers), list(m.events)), (["12"], ["e1"]))

    def test_empty_map_ok(self):
        m = build([])
        self.assertIsInstance(m, IdMap)
        self.assertIsNone(lookup_player(m, "p1"))


if __name__ == "__main__":
    unittest.main()
