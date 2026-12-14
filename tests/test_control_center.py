"""Synthetic tests: no sportsbook inputs, network, credentials or spending."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sportsedge.control_center import RunRegistry, RunSpec, parse_run_command, SPORTS


def spec(sport="NFL"):
    return RunSpec(sport, "a"*40, "b"*64, "c"*64, "d"*64,
                   "2026-12-13T23:00:00Z")


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = RunRegistry(self.root)

    def test_command_aliases_and_all(self):
        self.assertEqual(parse_run_command(" RUN IT  nfl "), ("NFL",))
        self.assertEqual(parse_run_command("sportsedge run NFL"), ("NFL",))
        self.assertEqual(parse_run_command("Run it"), SPORTS)
        for bad in ("run it NBA", "run it NHL", "run it nfl; echo nope", "run it tomorrow"):
            with self.assertRaises(ValueError):
                parse_run_command(bad)

    def test_same_pins_same_run_across_restarts(self):
        first, = self.db.submit("run it NFL", [spec()])
        second, = RunRegistry(self.root).submit("sportsedge run nfl", [spec()])
        self.assertEqual(first, second)
        self.assertEqual(len(self.db.list_runs()), 1)

    def test_changed_pin_new_identity(self):
        first, = self.db.submit("run it NFL", [spec()])
        second, = self.db.submit("run it NFL", [replace(spec(), model_sha256="e"*64)])
        self.assertNotEqual(first, second)

    def test_missing_or_conflicting_sports_refused_atomically(self):
        for rows in ([spec()], [spec(), spec()]):
            with self.assertRaises(ValueError):
                self.db.submit("run it", rows)
        self.assertEqual(self.db.list_runs(), [])
        jobs = self.db.submit("run it", [spec(s) for s in SPORTS])
        self.assertEqual(len(set(jobs)), 5)

    def test_invalid_pins(self):
        for change in ({"commit_sha":"main"}, {"snapshot_sha256":"missing"},
                       {"cutoff_utc":"2026-12-13"}, {"sport":"NBA"}):
            with self.assertRaises(ValueError):
                replace(spec(), **change)

    def test_utc_equivalence(self):
        other = replace(spec(), cutoff_utc="2026-12-13T23:00:00+00:00")
        self.assertEqual(spec().run_id, other.run_id)

    def test_parallel_submit_dedup(self):
        def submit(_):
            return RunRegistry(self.root).submit("run it NFL", [spec()])[0]
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(submit, range(20)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.db.list_runs()), 1)

    def test_parallel_claim_single_winner(self):
        self.db.submit("run it NFL", [spec()])
        def claim(i):
            return RunRegistry(self.root).claim_next(f"worker-{i}", 60)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(claim, range(20)))
        self.assertEqual(sum(c is not None for c in claims), 1)

    def test_expired_claim_fenced_and_terminal_immutable(self):
        run_id, = self.db.submit("run it NFL", [spec()])
        with patch("sportsedge.control_center.time.time", return_value=100):
            old = self.db.claim_next("worker-a", 5)
        with patch("sportsedge.control_center.time.time", return_value=105):
            new = self.db.claim_next("worker-b", 10)
            self.assertNotEqual(old.generation, new.generation)
            self.assertFalse(self.db.complete(old, "e"*64))
            self.assertTrue(self.db.complete(new, "f"*64))
            self.assertFalse(self.db.complete(new, "e"*64))
            self.assertIsNone(self.db.claim_next("worker-c", 10))
        self.assertEqual(self.db.get(run_id)["artifact_sha256"], "f"*64)
        self.assertEqual(self.db.get(run_id)["state"], "DONE")

    def test_expired_completion_without_reclaim_refused(self):
        self.db.submit("run it NFL", [spec()])
        with patch("sportsedge.control_center.time.time", return_value=100):
            claim = self.db.claim_next("worker", 5)
        with patch("sportsedge.control_center.time.time", return_value=105):
            self.assertFalse(self.db.complete(claim, "e"*64))

    def test_bad_digest_cannot_finish(self):
        self.db.submit("run it NFL", [spec()])
        claim = self.db.claim_next("worker", 60)
        with self.assertRaises(ValueError):
            self.db.complete(claim, "not-a-hash")

    def test_private_store(self):
        self.assertEqual((self.root / "control-center.sqlite3").stat().st_mode & 0o777, 0o600)
        public = self.root / "public"
        public.mkdir(mode=0o755)
        with self.assertRaises(ValueError):
            RunRegistry(public)

    def test_quarantine_terminal(self):
        run_id, = self.db.submit("run it NFL", [spec()])
        claim = self.db.claim_next("worker", 60)
        self.assertTrue(self.db.quarantine(claim, "NO_DATA"))
        self.assertFalse(self.db.complete(claim, "e"*64))
        self.assertIsNone(self.db.claim_next("worker2", 60))
        self.assertEqual(self.db.get(run_id)["state"], "QUARANTINED")
        self.assertEqual(self.db.get(run_id)["reason"], "NO_DATA")

if __name__ == "__main__":
    unittest.main()
