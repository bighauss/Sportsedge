from unittest import TestCase

from research.mlb_starter_k.replay import compare_starts, read_gameinfo, read_starts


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

    def test_suspended_start_unavailable_on_completion_date(self):
        dates = [20250601+i for i in range(8)] + [20250701, 20250702]
        rows = [(d, f"game-{d}", "pitcher", 4, 20) for d in dates]
        raw = ("gid,date,gametype,suspend\n" + "".join(
            f"game-{d},{d},regular,{20250701 if d == 20250608 else ''}\n"
            for d in dates)).encode()
        meta = read_gameinfo(raw)
        got = compare_starts(rows, start_date=20250701, gameinfo=meta)
        self.assertEqual((got["target"], got["matched"], got["held"]), (2, 1, 1))
        self.assertEqual(got["completion_date_policy"], "GAMEINFO_STRICT_PRIOR_DATE")
        legacy = compare_starts(rows, start_date=20250701)
        self.assertEqual(legacy["matched"], 2)
        self.assertEqual(legacy["completion_date_policy"], "ORIGINAL_DATE_ONLY_UNVERIFIED")
        with self.assertRaisesRegex(ValueError, "GAMEINFO_START_MISMATCH"):
            compare_starts(rows, start_date=20250701, gameinfo={})
        with self.assertRaisesRegex(ValueError, "GAMEINFO_START_MISMATCH"):
            compare_starts(rows, start_date=20250701,
                           gameinfo={**meta, "game-20250601":(20250602, 20250602)})

    def test_gameinfo_rejects_duplicate_and_impossible_completion_dates(self):
        head = b"gid,date,gametype,suspend\n"
        row = b"game,20250601,regular,20250602\n"
        for invalid in (row + row, row.replace(b"20250602", b"20250600"),
                        row.replace(b"20250602", b"20250531")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "GAMEINFO_INVALID"):
                read_gameinfo(head + invalid)

    def test_cli_pins_optional_gameinfo_bytes(self):
        from contextlib import redirect_stderr, redirect_stdout
        from hashlib import sha256
        from io import StringIO
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from research.mlb_starter_k.replay import main

        with TemporaryDirectory() as d:
            pitching, info = Path(d) / "pitch.csv", Path(d) / "games.csv"
            pitching.write_text("date,gid,id,p_k,p_bfp,gametype,p_gs,stattype\n"
                                "20250701,g,p,8,21,regular,1,value\n")
            info.write_text("gid,date,gametype,suspend\ng,20250701,regular,\n")
            args = ["replay", str(pitching), "--season", "2025", "--pitching-sha256",
                    sha256(pitching.read_bytes()).hexdigest(), "--gameinfo-csv", str(info)]
            for tail, reason in (([], "GAMEINFO_FLAGS_REQUIRED_TOGETHER"),
                                 (["--gameinfo-sha256", "0" * 64], "GAMEINFO_SHA256_MISMATCH")):
                err = StringIO()
                with patch("sys.argv", args + tail), redirect_stderr(err), self.assertRaises(SystemExit):
                    main()
                self.assertIn(reason, err.getvalue())
            digest = sha256(info.read_bytes()).hexdigest()
            out = StringIO()
            with patch("sys.argv", args + ["--gameinfo-sha256", digest]), redirect_stdout(out):
                main()
            report = json.loads(out.getvalue())
            self.assertEqual(report["gameinfo_sha256"], digest)
            self.assertEqual(report["completion_date_policy"], "GAMEINFO_STRICT_PRIOR_DATE")
