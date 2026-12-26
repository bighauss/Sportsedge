"""Tests for the bowl settlement matrix (synthetic games; PAPER / 0u)."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bowl_forward_logger as BFL  # noqa: E402
import bowl_settlement_matrix as M  # noqa: E402

SHA = "sha256:" + hashlib.sha256(b"synthetic").hexdigest()


def g(gid, start, completed=False, cls="fbs", notes="Synthetic Bowl"):
    return {"id": gid, "startDate": start, "completed": completed, "neutralSite": True, "notes": notes,
            "homeTeam": "H", "awayTeam": "A", "homeClassification": cls, "awayClassification": cls}


GAMES = [
    g(1, "2026-12-23T19:00:00.000Z", True),          # before registration
    g(2, "2026-12-24T19:30:00.000Z", True),          # admissible, kicked off, never logged
    g(3, "2026-12-26T20:00:00.000Z"),                # admissible, still open, not logged
    g(4, "2026-12-26T20:00:00.000Z", True),          # logged + final, not settled
    g(5, "2026-12-26T20:00:00.000Z", True),          # logged + settled
    g(6, "2026-12-26T20:00:00.000Z"),                # logged, pending
    g(7, "2026-12-20T00:00:00.000Z", True, cls="fcs"),
]


class MatrixTests(unittest.TestCase):
    def test_statuses_and_no_backfill(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "log.jsonl"
            for gid in ("4", "5", "6"):
                BFL.record_prediction(lp, game_id=gid, family="BOWL_ML", home_team="H", away_team="A",
                                      kickoff_utc="2026-12-26T20:00:00Z", captured_utc="2026-12-26T18:00:00Z",
                                      registration_utc=BFL.REGISTRATION_UTC, p_model=0.5, p_market_novig=0.5,
                                      dk_odds=-110, source_receipt_sha256=SHA, source_url="synthetic",
                                      side="HOME", now_utc="2026-12-26T18:01:00Z")
            BFL.record_settlement(lp, game_id="5", family="BOWL_ML",
                                  final={"status": "FINAL", "home_points": 21, "away_points": 14},
                                  settled_utc="2026-12-27T01:00:00Z", final_receipt_sha256=SHA,
                                  second_source_confirmed=True, now_utc="2026-12-27T02:00:00Z")
            m = M.build_matrix(GAMES, as_of="2026-12-26T00:38:00Z", log_entries=BFL.load_and_verify(lp))
        st = {r["game_id"]: r["status"] for r in m["games"]}
        self.assertEqual(st, {
            "1": "PRE_REGISTRATION_INADMISSIBLE",
            "2": "NOT_LOGGED_CLOSED",
            "3": "NOT_LOGGED_OPEN",
            "4": "LOGGED_FINAL_AWAITING_SECOND_SOURCE",
            "5": "SETTLED",
            "6": "LOGGED_PENDING_RESULT",
            "7": "OUT_OF_SCOPE_NON_FBS",
        })
        self.assertEqual((m["mode"], m["stake_u"]), ("PAPER", 0))
        self.assertFalse(any("points" in k for r in m["games"] for k in r))

    def test_empty_log_marks_every_admissible_game_not_logged(self):
        m = M.build_matrix(GAMES, as_of="2027-02-01T00:00:00Z")
        admissible = [r for r in m["games"] if r["status"] not in ("PRE_REGISTRATION_INADMISSIBLE", "OUT_OF_SCOPE_NON_FBS")]
        self.assertTrue(admissible)
        self.assertTrue(all(r["status"] == "NOT_LOGGED_CLOSED" and not r["forecast_logged"] for r in admissible))

    def test_espn_snapshot_adds_only_missing_cfp_games(self):
        snap = {"events": [
            {"id": "9", "date": "2027-01-15T00:30Z", "competitions": [{"notes": [{"headline": "College Football Playoff Semifinal"}]}]},
            {"id": "3", "date": "2026-12-26T20:00Z", "competitions": [{"notes": [{"headline": "College Football Playoff X"}]}]},
            {"id": "8", "date": "2026-12-20T00:00Z", "competitions": [{"notes": [{"headline": "FCS Championship"}]}]},
        ]}
        m = M.build_matrix(GAMES, as_of="2026-12-26T00:38:00Z", espn_snapshot=snap)
        extra = [r for r in m["games"] if r["schedule_source"] != "CFBD"]
        self.assertEqual([(r["game_id"], r["result"], r["status"]) for r in extra],
                         [("9", "TBD_NOT_IN_CFBD", "NOT_LOGGED_OPEN")])


if __name__ == "__main__":
    unittest.main()
