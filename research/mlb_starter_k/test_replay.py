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

    def test_noncanonical_counts_and_padded_ids_rejected(self):
        head = b"date,gid,id,p_k,p_bfp,gametype,p_gs,stattype\n"
        row = b"20250701,game,pitcher,8,21,regular,1,value\n"
        for bad in (b"+8", b" 8", b"8 ", b"0_8", b"0000008", "８".encode()):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "INVALID_START"):
                read_starts(head + row.replace(b",8,", b"," + bad + b","))
        for old, bad in ((b",game,", b", game,"), (b",pitcher,", b",pitcher ,")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "INVALID_START"):
                read_starts(head + row.replace(old, bad))

    def test_crossed_cluster_multiplicities_and_empty_replicate(self):
        from unittest.mock import patch
        from research.mlb_starter_k.replay import crossed_interval

        cells = {(1, "a"): (-4.0, 2), (1, "b"): (3.0, 1), (2, "b"): (6.0, 1)}
        with patch("research.mlb_starter_k.replay.Random") as rng:
            rng.return_value.choices.side_effect = [
                [1, 1], ["a", "a"],    # four copies of the first observed cell
                [2, 2], ["a", "a"],    # empty intersection, not a fabricated zero
                [1, 2], ["b", "b"],    # weighted mean of the two b starts
            ]
            result = crossed_interval(cells, draws=3)
        self.assertEqual(result["interval"], [-2.0, 4.5])
        self.assertEqual(result["empty_draws"], 1)
        self.assertEqual((result["dates"], result["pitchers"]), (2, 2))

    def test_game_has_one_date_and_at_most_two_starters(self):
        header = b"date,gid,id,p_k,p_bfp,gametype,p_gs,stattype\n"
        one = b"20250701,game,pitcher_a,8,21,regular,1,value\n"
        two = one.replace(b"pitcher_a", b"pitcher_b")
        three = one.replace(b"pitcher_a", b"pitcher_c")
        self.assertEqual(len(read_starts(header + one + two)), 2)
        with self.assertRaisesRegex(ValueError, "STARTER_GAME_DATE_CONFLICT"):
            read_starts(header + one + two.replace(b"20250701", b"20250702"))
        with self.assertRaisesRegex(ValueError, "TOO_MANY_GAME_STARTERS"):
            read_starts(header + one + two + three)

    def test_replay_rejects_starts_from_outside_target_season(self):
        old = [(20240601 + i, f"h{i}", "pitcher", 4, 20) for i in range(8)]
        target = [(20250701, "target", "pitcher", 8, 30)]
        self.assertEqual(compare_starts(target, start_date=20250701)["held"], 1)
        with self.assertRaisesRegex(ValueError, "PITCHING_SEASON_MISMATCH"):
            compare_starts(old + target, start_date=20250701)
        with self.assertRaisesRegex(ValueError, "PITCHING_SEASON_MISMATCH"):
            compare_starts(target + [(20260701, "later", "pitcher", 0, 12)],
                           start_date=20250701)

    def test_duplicate_history_cannot_make_a_target_eligible(self):
        first = (20250601, "repeat", "pitcher", 4, 20)
        target = (20250701, "target", "pitcher", 8, 30)
        self.assertEqual(compare_starts([first, target], start_date=20250701)["held"], 1)
        with self.assertRaisesRegex(ValueError, "DUPLICATE_START"):
            compare_starts([first] * 8 + [target], start_date=20250701)
