import json, os, stat, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import snapshot as S

HDR = "season,season_type,game_type,team,week,gsis_id,position,full_name,first_name,last_name,report_primary_injury,report_secondary_injury,report_status,practice_primary_injury,practice_secondary_injury,practice_status\n"
ROWS = ("2026,REG,REG,WAS,14,00-1,WR,A B,A,B,Knee,,Out,Knee,,Did Not Participate In Practice\n"
        "2026,REG,REG,NYJ,14,00-2,QB,C D,C,D,Ankle,,Questionable,Ankle,,Limited Participation in Practice\n"
        "2026,REG,REG,NYJ,13,00-3,RB,E F,E,F,Hip,,Out,Hip,,Did Not Participate In Practice\n")
KICK = {"DEN@NYJ": "2026-12-13T18:00:00Z", "WAS@MIN": "2026-12-13T21:25:00Z"}


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()) / "snap"

    def test_saves_private_bytes_and_receipt_with_hash(self):
        raw = (HDR + ROWS).encode()
        r = S.take(raw, "2026-12-13T17:00:00Z", 2026, 14, KICK, self.d)
        f = self.d / r["file"]
        self.assertEqual(f.read_bytes(), raw)
        self.assertEqual(stat.S_IMODE(os.stat(self.d).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        self.assertEqual(r["sha256"], S.sha(raw))
        self.assertEqual(r["week_rows"], 2)
        self.assertEqual(r["status_counts"], {"Out": 1, "Questionable": 1})

    def test_pre_kickoff_is_judged_per_game_as_instants(self):
        r = S.take((HDR + ROWS).encode(), "2026-12-13T12:30:00-06:00", 2026, 14, KICK, self.d)
        # 18:30Z: after the 18:00Z kickoff, before 21:25Z
        self.assertEqual(r["games"], {"DEN@NYJ": "POST_KICKOFF_NOT_PREGAME", "WAS@MIN": "PRE_KICKOFF"})

    def test_header_change_fails_closed(self):
        with self.assertRaises(S.Reject):
            S.take(("season,team,week,full_name\n2026,WAS,14,A B\n").encode(), "2026-12-13T17:00:00Z", 2026, 14, KICK, self.d)

    def test_wrong_season_or_missing_week_fails_closed(self):
        with self.assertRaises(S.Reject):
            S.take((HDR + ROWS.replace("2026,", "2025,")).encode(), "2026-12-13T17:00:00Z", 2026, 14, KICK, self.d)
        with self.assertRaises(S.Reject):
            S.take((HDR + ROWS).encode(), "2026-12-13T17:00:00Z", 2026, 15, KICK, self.d)

    def test_repeat_capture_keeps_both_receipts_and_flags_unchanged(self):
        raw = (HDR + ROWS).encode()
        S.take(raw, "2026-12-13T16:00:00Z", 2026, 14, KICK, self.d)
        r2 = S.take(raw, "2026-12-13T17:00:00Z", 2026, 14, KICK, self.d)
        self.assertTrue(r2["unchanged_since_previous"])
        lines = (self.d / "receipts.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(len({json.loads(x)["file"] for x in lines}), 2)


    def test_partial_reports_and_late_games_do_not_become_availability_evidence(self):
        r = S.take((HDR + ROWS).encode(), "2026-12-13T18:00:00.125Z", 2026, 14, KICK, self.d)
        self.assertEqual(r["observed_utc"], "2026-12-13T18:00:00.125000Z")
        self.assertEqual(r["game_report_coverage"], {
            "DEN@NYJ": {"state": "POST_KICKOFF_NOT_PREGAME", "teams_with_report": 1},
            "WAS@MIN": {"state": "PARTIAL_TEAM_REPORT", "teams_with_report": 1},
        })
        self.assertFalse(r["official_inactives_verified"])

    def test_report_coverage_is_not_active_status_and_omitted_teams_are_explicit(self):
        raw = (HDR + ROWS + ROWS.splitlines()[0].replace(",WAS,", ",MIN,") + "\n").encode()
        games = KICK | {"LAC@LV": "2026-12-13T21:30:00Z"}
        r = S.take(raw, "2026-12-13T17:00:00Z", 2026, 14, games, self.d)
        self.assertEqual(r["game_report_coverage"]["WAS@MIN"],
                         {"state": "BOTH_TEAMS_REPORTED_NOT_INACTIVES", "teams_with_report": 2})
        self.assertEqual(r["game_report_coverage"]["LAC@LV"],
                         {"state": "NO_TEAM_REPORTS", "teams_with_report": 0})
        self.assertFalse(r["official_inactives_verified"])

    def test_two_observations_in_one_second_are_retained_exactly(self):
        raw = (HDR + ROWS).encode()
        a = S.take(raw, "2026-12-13T17:00:00.100Z", 2026, 14, KICK, self.d)
        b = S.take(raw, "2026-12-13T17:00:00.900Z", 2026, 14, KICK, self.d)
        self.assertNotEqual(a["file"], b["file"])
        self.assertTrue(b["unchanged_since_previous"])
        with self.assertRaisesRegex(S.Reject, "DUPLICATE_CAPTURE_TIME"):
            S.take(raw, "2026-12-13T17:00:00.900Z", 2026, 14, KICK, self.d)


if __name__ == "__main__":
    unittest.main()
