"""Torvik super_sked pre-game parser (synthetic 55-column row; no real Torvik bytes)."""
import unittest
from tvk_pregame import pregame, NCOL


def row(pre_list="['G1', '20250101', 'x', 70.0, 86.2, 82.0, 72.0, 0, 0, 68.4]"):
    r = [""] * NCOL
    r[0], r[1], r[8], r[14] = "G1", "20250101", "AwayU", "HomeU"
    r[13], r[19], r[20] = "71.9", "1", "68.0"        # current-rating columns: must never be read
    r[27], r[28], r[29], r[30] = "82", "72", "AwayU", "HomeU"
    r[-1] = pre_list
    return r


class Pregame(unittest.TestCase):
    def test_reads_frozen_list_not_current_columns(self):
        a, b, pa, pb, tempo, sa, sb = pregame(row())
        self.assertEqual((a, b), ("AwayU", "HomeU"))
        self.assertEqual((pa, pb, tempo), (70.0, 86.2, 68.4))   # B favoured by 16.2 pre-game
        self.assertEqual(sa - sb, 10.0)                         # away won by 10 (old loader gave -10)

    def test_unplayed_fails_closed(self):
        self.assertIsNone(pregame(row("")))

    def test_layout_and_id_checks(self):
        with self.assertRaisesRegex(ValueError, "LAYOUT"):
            pregame(row()[:-1])
        with self.assertRaisesRegex(ValueError, "ID_MISMATCH"):
            pregame(row("['G2', '20250101', 'x', 70.0, 86.2, 82.0, 72.0, 0, 0, 68.4]"))


if __name__ == "__main__":
    unittest.main()
