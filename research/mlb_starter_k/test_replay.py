from unittest import TestCase

from research.mlb_starter_k.replay import compare_starts, read_starts


class StarterKReplayTests(TestCase):
    def test_same_date_is_not_training_and_denominator_is_preserved(self):
        rows = [(20250601 + i, f"h{i}", "pitcher", 4, 20) for i in range(8)]
        rows += [(20250701, "a", "pitcher", 0, 20),
                 (20250701, "b", "pitcher", 8, 40),
                 (20250701, "r", "rookie", 5, 20)]
        result = compare_starts(rows, start_date=20250701)
        self.assertEqual((result["target"], result["matched"], result["held"]), (3, 2, 1))
        self.assertEqual(result["baseline"]["MAE"], 4.0)
        self.assertEqual(result["challenger"]["MAE"], 4.0)
        self.assertEqual(result["date_clusters"], 1)

    def test_duplicate_or_impossible_starter_rows_fail_closed(self):
        head = b"date,gid,id,p_k,p_bfp,gametype,p_gs,stattype\n"
        row = b"20250701,game,pitcher,8,21,regular,1,value\n"
        self.assertEqual(read_starts(head + row), [(20250701, "game", "pitcher", 8, 21)])
        with self.assertRaisesRegex(ValueError, "DUPLICATE_START"):
            read_starts(head + row + row)
        with self.assertRaisesRegex(ValueError, "INVALID_START"):
            read_starts(head + row.replace(b",8,21,", b",22,21,"))
