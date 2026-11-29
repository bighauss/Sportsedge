from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qb_injury_feed import official_status, optional_team_feed, qb_value, read_source


class Rows(list):
    def iter_rows(self, named):
        return iter(self)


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

    def test_official_team_and_game_status_column(self):
        html = b"""<div class="d3-o-section-sub-title">Jets</div><table>
        <thead><tr><th>Player</th><th>Practice Status</th><th>Game Status</th></tr></thead>
        <tbody><tr><td>Test QB</td><td>Full</td><td>Questionable</td></tr></tbody></table>"""
        self.assertEqual(official_status(html, "Jets"), {"test qb": "QUESTIONABLE"})
        with self.assertRaises(ValueError):
            official_status(html, "Giants")

    def test_optional_failure(self):
        result = optional_team_feed("/absent", team="BUF", nickname="Bills",
                kickoff="2026-11-29T18:00:00Z", cutoff="2026-11-29T18:00:00Z",
                season=2026, week=12)
        self.assertIsNone(result["qb_scenario"])
        self.assertTrue(result["notes"])
