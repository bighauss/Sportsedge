from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qb_injury_feed import (match_official, normalize_name, official_status, optional_team_feed,  # noqa: E402
                            position_group, qb_value, read_source, resolve_qb, to_runner_adjustments)

try:
    import bs4  # noqa: F401
    HAVE_BS4 = True
except ImportError:
    HAVE_BS4 = False


class Rows(list):
    def iter_rows(self, named):
        return iter(self)


def qb(pid, rank, status="UNREPORTED", roster=True):
    return {"player_id": pid, "rank": rank, "status": status, "roster_match": roster}


class PregameFeedTest(unittest.TestCase):
    def test_receipt_cutoff_and_integrity(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, "data")
            path.write_bytes(b"archive")
            receipt = {"path": "data", "sha256": sha256(b"archive").hexdigest(),
                       "retrieved_at": "2026-11-29T12:00:00Z"}
            with self.assertRaisesRegex(ValueError, "after forecast"):
                read_source(directory, receipt, "2026-11-29T11:59:59Z")
            self.assertEqual(read_source(directory, receipt, receipt["retrieved_at"]), b"archive")
            path.write_bytes(b"revised")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                read_source(directory, receipt, receipt["retrieved_at"])

    def test_prior_only_and_shrinkage(self):
        def row(player, game, attempts, epa):
            return dict(player_id=player, game_id=game, attempts=attempts, passing_epa=epa,
                        sacks_suffered=0, team="H", position="QB")
        stats = Rows([row("starter", "past", 30, 6), row("backup", "past", 1, -1)])
        dates = {"past": "2026-11-20T00:00:00Z", "later": "2026-11-30T00:00:00Z"}
        def estimate():
            return qb_value(stats, "H", "starter", "backup", dates, "2026-11-29T12:00:00Z")
        result = estimate()
        self.assertTrue(-1.2 * 31 < result["replacement_minus_starter_points"] < 0)
        stats.extend([row("backup", "later", 50, 900), row("backup", "unverified", 45, 800)])
        self.assertEqual(result, estimate())
        stats.append(stats[0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            estimate()

    @unittest.skipUnless(HAVE_BS4, "beautifulsoup4 not installed")
    def test_official_team_and_game_status_column(self):
        html = b"""<div class="d3-o-section-sub-title">Jets</div><table>
        <thead><tr><th>Player</th><th>Practice Status</th><th>Game Status</th></tr></thead>
        <tbody><tr><td>Test QB Jr.</td><td>Full</td><td>Questionable</td></tr></tbody></table>"""
        self.assertEqual(official_status(html, "Jets"), {"Test QB Jr.": "QUESTIONABLE"})
        with self.assertRaises(ValueError):
            official_status(html, "Giants")

    def test_optional_failure(self):
        result = optional_team_feed("/absent", team="BUF", nickname="Bills",
                kickoff="2026-11-29T18:00:00Z", cutoff="2026-11-29T18:00:00Z",
                season=2026, week=12)
        self.assertIsNone(result["qb_scenario"])
        self.assertTrue(result["notes"])

    # ---- Track B repairs ----
    def test_normalize_name_suffixes_and_punctuation(self):
        self.assertEqual(normalize_name("D.J. Moore Jr."), "dj moore")
        self.assertEqual(normalize_name("Odell Beckham Jr"), "odell beckham")
        self.assertEqual(normalize_name("Amon-Ra St. Brown"), "amon ra st brown")
        self.assertEqual(normalize_name("Michael Pittman III"), "michael pittman")
        self.assertEqual(normalize_name("José Ramírez"), "jose ramirez")

    def test_match_official_logs_every_miss(self):
        players = [{"player_id": "00-1", "player_name": "D.J. Moore"},
                   {"player_id": "00-2", "player_name": "Josh Allen"},
                   {"player_id": "00-3", "player_name": "Josh Allen"}]
        official = {"DJ Moore Jr.": "OUT", "Josh Allen": "QUESTIONABLE", "Nobody Here": "OUT"}
        matched, unmatched, ambiguous = match_official(players, official)
        self.assertEqual(matched, {"00-1": "OUT"})
        self.assertEqual(unmatched, ["Nobody Here"])
        self.assertEqual(ambiguous, ["Josh Allen"])
        self.assertEqual(len(matched) + len(unmatched) + len(ambiguous), len(official))

    def test_position_coverage(self):
        for pos, grp in [("TE", "TE"), ("SS", "S"), ("FS", "S"), ("MLB", "LB"), ("WLB", "LB"),
                         ("LOLB", "EDGE"), ("ROLB", "EDGE"), ("NB", "SLOT_CB"), ("LCB", "CB"),
                         ("LT", "OL"), ("C", "OL"), ("RB", "RB"), ("WR", "WR"), ("QB", "QB")]:
            self.assertEqual(position_group(pos), grp, pos)
        self.assertIsNone(position_group("K"))

    def test_resolve_qb_healthy(self):
        self.assertEqual(resolve_qb([qb("a", 1), qb("b", 2)]), ("a", "a", "b", "STARTER_EXPECTED"))

    def test_resolve_qb_out_and_doubtful_fall_back(self):
        self.assertEqual(resolve_qb([qb("a", 1, "OUT"), qb("b", 2)]), ("b", "a", "b", "STARTER_OUT"))
        self.assertEqual(resolve_qb([qb("a", 1, "DOUBTFUL"), qb("b", 2)]), ("b", "a", "b", "STARTER_DOUBTFUL"))

    def test_questionable_starter_unresolved(self):
        self.assertEqual(resolve_qb([qb("a", 1, "QUESTIONABLE"), qb("b", 2)]),
                         (None, "a", "b", "QB1_QUESTIONABLE"))

    def test_uncertain_backup_cannot_replace_starter(self):
        for starter in ("OUT", "DOUBTFUL"):
            for backup in ("QUESTIONABLE", "DOUBTFUL", "UNKNOWN"):
                with self.subTest(starter=starter, backup=backup):
                    result = resolve_qb([qb("a", 1, starter), qb("b", 2, backup)])
                    self.assertEqual(result, (None, "a", "b", f"QB1_{starter}_NO_BACKUP"))

    def test_resolve_qb_unresolved_cases(self):
        self.assertEqual(resolve_qb([qb("a", 1, "OUT"), qb("b", 2, "OUT")])[3], "QB1_OUT_NO_BACKUP")
        self.assertEqual(resolve_qb([qb("a", 1, "CONFLICT"), qb("b", 2)])[3], "QB_STATUS_CONFLICT")
        self.assertEqual(resolve_qb([qb("a", 1), qb("b", 1)])[3], "DUPLICATE_QB_RANK")
        self.assertEqual(resolve_qb([qb("a", 1, roster=False), qb("b", 2)])[3], "QB1_NOT_ON_ROSTER")
        self.assertEqual(resolve_qb([])[3], "NO_QB_ON_DEPTH")
        self.assertIsNone(resolve_qb([qb("a", 1, "CONFLICT"), qb("b", 2)])[0])

    def test_runner_adjustments_only_when_backup_starts(self):
        scen = {"replacement_minus_starter_points": -3.25}
        adj, _ = to_runner_adjustments({"qb_flag": "STARTER_OUT", "qb_scenario": scen, "expected_qb": "b"},
                                       "NYJ@BUF", "home")
        self.assertEqual(adj, [{"game": "NYJ@BUF", "side": "home", "points": -3.25,
                                "source": "qb_injury_feed", "reason": "STARTER_OUT: backup b"}])
        none, notes = to_runner_adjustments({"qb_flag": "STARTER_EXPECTED", "qb_scenario": scen}, "NYJ@BUF", "home")
        self.assertEqual(none, [])
        self.assertTrue(any("non-QB adjustment 0" in n for n in notes))
        missing, notes = to_runner_adjustments({"qb_flag": "STARTER_OUT", "qb_scenario": None}, "NYJ@BUF", "away")
        self.assertEqual(missing, [])
        self.assertTrue(any("QB value unavailable" in n for n in notes))


if __name__ == "__main__":
    unittest.main(verbosity=2)
