import gzip
import json
from tempfile import TemporaryDirectory
import unittest

from research.nfl_warehouse import advanced_feed_coverage as A, warehouse as W

REC = ("season,week,season_type,player_gsis_id,targets,avg_separation,"
       "avg_yac_above_expectation,avg_intended_air_yards,catch_percentage\n"
       "2026,0,REG,00-0000001,100,5,3,7,80\n"
       "2026,12,REG,00-0000001,4,5,3,7,80\n"
       "2026,13,REG,00-0000001,4,5,NaN,7,80\n"
       "2026,14,REG,00-0000002,4,5,3,7,80\n"
       "2026,15,REG,00-0000002,4,5,3,7,80\n"
       "2025,10,REG,00-0000002,4,5,3,7,80\n")
FTN = (b"season,week,nflverse_game_id,nflverse_play_id\n"
       b"2026,13,2026_13_AAA_BBB,4\n2026,14,2026_14_AAA_BBB,4\n2026,15,2026_15_AAA_BBB,6\n")
CAND = [{"market": "receiving yards", "player_gsis_id": "00-0000001"},
        {"market": "receptions", "player_gsis_id": "00-0000002"},
        {"market": "receptions", "player_gsis_id": "fake_name"},
        {"market": "passing yards", "player_gsis_id": "00-0000001"},
        {"market": "rushing yards", "player_gsis_id": "00-0000001"}]
TIMES = {"freeze_utc": "2026-12-13T17:00:00.500Z", "capture_utc": "2026-12-13T17:10:00Z",
         "receipt_utc": "2026-12-13T17:20:00Z", "prediction_utc": "2026-12-13T17:30:00Z",
         "kickoff_utc": "2026-12-13T18:00:00Z"}


def add(d, table, content, obs="2026-12-13T16:59:59Z", url=None):
    return W.capture(table, content, obs, url or W.catalog([2026])[table], d)


class Coverage(unittest.TestCase):
    def test_only_prior_valid_ngs_and_ftn_data_and_no_private_rows(self):
        with TemporaryDirectory() as d:
            add(d, "ngs_receiving", gzip.compress(REC.encode()))
            add(d, "ftn_charting_2026", FTN)
            z = A.coverage(d, CAND, season=2026, target_week=14, **TIMES)
        self.assertEqual(z["feeds"]["ngs_receiving"]["qualified_player_week_rows"], 1)
        self.assertEqual(z["feeds"]["ftn_charting_2026"]["prior_charted_play_rows"], 1)
        self.assertEqual(z["candidate_counts"], dict(NGS_CANDIDATE_INPUT_ONLY=1, NGS_NOT_QUALIFIED=1,
                         NO_VERIFIED_PLAYER_ID=1, OUTSIDE_N2_NGS_PREREG=1, NO_PRE_FREEZE_SOURCE=1))
        self.assertEqual((z["priced"], z["enrolled"]), (0, 0))
        self.assertNotIn("00-0000001", json.dumps(z))

    def test_refuses_ambiguous_source_tamper_and_untrusted_url(self):
        with TemporaryDirectory() as d:
            add(d, "ngs_receiving", gzip.compress((REC + REC.splitlines()[2] + "\n").encode()))
            rec = add(d, "ftn_charting_2026", FTN)
            add(d, "ngs_rushing", b"test", url="https://example.invalid/rush.csv.gz")
            from pathlib import Path
            (Path(d) / rec["file"]).write_bytes(FTN + b"x")
            z = A.coverage(d, CAND, season=2026, target_week=14, **TIMES)
        self.assertTrue(all(x["state"] == "SOURCE_REFUSED" for x in z["feeds"].values()))

    def test_no_same_second_legacy_capture_or_future_reads(self):
        with TemporaryDirectory() as d:
            add(d, "ngs_receiving", gzip.compress(REC.encode()), "2026-12-13T17:00:00Z")
            add(d, "ftn_charting_2026", FTN, "2026-12-13T17:00:01Z")
            z = A.coverage(d, CAND, season=2026, target_week=14, **TIMES)
        self.assertEqual(z["feeds"]["ngs_receiving"]["state"], "SOURCE_REFUSED")
        self.assertEqual(z["feeds"]["ftn_charting_2026"]["state"], "NO_PRE_FREEZE_SOURCE")

    def test_clock_at_kickoff_is_refused(self):
        with TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "PREGAME_CLOCK_ORDER"):
                A.coverage(d,CAND,season=2026,target_week=14,
                           **(TIMES | {"prediction_utc":TIMES["kickoff_utc"]}))

    def test_malformed_candidates_are_counted_without_losing_valid_neighbors(self):
        with TemporaryDirectory() as d:
            add(d, "ngs_receiving", gzip.compress(REC.encode()))
            invalid = [None, {}, {"market": []}, {"market": 12}, {"market": " "}]
            z = A.coverage(d, [*invalid, *CAND], season=2026, target_week=14, **TIMES)
        self.assertEqual(sum(z["candidate_counts"].values()), len(CAND) + len(invalid))
        self.assertEqual(z["candidate_counts"]["MALFORMED_CANDIDATE"], len(invalid))
        self.assertEqual(z["candidate_counts"]["NGS_CANDIDATE_INPUT_ONLY"], 1)
        self.assertEqual(z["candidate_counts"]["OUTSIDE_N2_NGS_PREREG"], 1)
        self.assertEqual((z["priced"], z["enrolled"]), (0, 0))
