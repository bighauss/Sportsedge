"""Torvik super_sked pre-game parser (synthetic 55-column row; no real Torvik bytes)."""
import unittest
from tvk_pregame import pregame, LayoutError, NCOL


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

    # Dot review 8104317393 claim 1 (break-test TV-1/TV-2): named LayoutError, never IndexError/NaN/bool.
    def test_short_or_non_list_is_named_layout_error(self):
        for pre in ("['G1', '20250101', 'x', 70.0, 86.2]", "5", "{'a': 1}", "['G1', '20250101'", "abc("):
            with self.subTest(pre=pre), self.assertRaisesRegex(LayoutError, "PREGAME_LIST"):
                pregame(row(pre))

    def test_non_finite_bool_or_text_number_refused(self):
        for v in ("'nan'", "'inf'", "1e999", "-1e999", "True", "None", "'70x'"):
            with self.subTest(v=v), self.assertRaisesRegex(LayoutError, "PREGAME_VALUE_INVALID"):
                pregame(row(f"['G1', '20250101', 'x', {v}, 86.2, 82.0, 72.0, 0, 0, 68.4]"))
        with self.assertRaisesRegex(LayoutError, "PREGAME_VALUE_INVALID"):     # finals and tempo checked too
            pregame(row("['G1', '20250101', 'x', 70.0, 86.2, 82.0, False, 0, 0, 68.4]"))
        with self.assertRaisesRegex(LayoutError, "PREGAME_VALUE_INVALID"):
            pregame(row("['G1', '20250101', 'x', 70.0, 86.2, 82.0, 72.0, 0, 0, 'nan']"))
        r = row(); r[27] = "nan"
        with self.assertRaisesRegex(LayoutError, "PREGAME_VALUE_INVALID"):
            pregame(r)

    def test_numeric_strings_accepted(self):
        # on-disk Torvik 2022/2025/2026/2027 lists hold numbers as strings ('70.0'); they must keep parsing
        g = pregame(row("['G1', '20250101', 'x', '70.0', '86.2', '82', '72', '0', '0', '68.4']"))
        self.assertEqual(g[2:], (70.0, 86.2, 68.4, 82.0, 72.0))

    def test_zero_zero_final_is_not_a_played_game(self):
        # on disk, unplayed = empty list + blank cols 27/28 (2027 file); a present 0-0 list never occurs: not played
        r = row("['G1', '20250101', 'x', 70.0, 86.2, 0, 0, 0, 0, 68.4]")
        for c in (("", ""), ("0", "0"), ("82", "72")):
            r[27], r[28] = c
            with self.subTest(c=c):
                self.assertIsNone(pregame(r))

    def test_conflicting_final_fields_held(self):
        # list finals vs cols 27/28 disagree, or cols blank while the list says played: hold (skip), not a game
        for c27, c28 in (("82", "71"), ("72", "82"), ("", ""), ("82", "")):
            r = row(); r[27], r[28] = c27, c28
            with self.subTest(c=(c27, c28)), self.assertRaisesRegex(ValueError, "PREGAME_FINAL_CONFLICT") as cm:
                pregame(r)
            self.assertNotIsInstance(cm.exception, LayoutError)     # row-level hold: consumers skip the row


if __name__ == "__main__":
    unittest.main()
