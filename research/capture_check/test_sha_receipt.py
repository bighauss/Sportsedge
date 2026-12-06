"""sha_receipt tests: a real temporary git repo; the GitHub activity API is replaced by a stub."""
import subprocess, tempfile, unittest
from argparse import Namespace
from pathlib import Path

import sha_receipt as R


class Receipt(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.d)], check=True)
        (self.d / "card.csv").write_text("a,b\n1,2\n")
        R.main(["record", "--file", f"{self.d / 'card.csv'}=card", "--out", str(self.d / "r.json")])
        g = ["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(g + ["add", "r.json"], check=True); subprocess.run(g + ["commit", "-qm", "r"], check=True)
        self.sha = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def verify(self, acts, path="r.json"):
        a = Namespace(receipts=str(self.d / path), repo_path=path, commit=self.sha, repo="o/n", branch="b",
                      out=str(self.d / "v.json"))
        import os
        cwd = os.getcwd(); os.chdir(self.d)
        try:
            return R.verify(a, gh=lambda _: acts)
        finally:
            os.chdir(cwd)

    def test_verified_and_before(self):
        v = self.verify([dict(after=self.sha, timestamp="2026-12-06T15:00:00Z")])
        self.assertEqual((v["status"], v["push_utc"]), ("VERIFIED", "2026-12-06T15:00:00+00:00"))
        card = R.sha256(self.d / "card.csv")
        self.assertIsNotNone(R.verified_before([self.d / "v.json"], card, R.aware("2026-12-06T18:00:00Z")))
        self.assertIsNone(R.verified_before([self.d / "v.json"], card, R.aware("2026-12-06T14:00:00Z")))
        self.assertIsNone(R.verified_before([self.d / "v.json"], "0" * 64, R.aware("2026-12-06T18:00:00Z")))

    def test_no_push_or_tampered(self):
        self.assertEqual(self.verify([])["status"], "NO_SERVER_PUSH_RECEIPT")
        (self.d / "r.json").write_text((self.d / "r.json").read_text() + " ")     # local file differs from commit
        self.assertEqual(self.verify([dict(after=self.sha, timestamp="2026-12-06T15:00:00Z")])["status"], "BLOB_MISMATCH")


if __name__ == "__main__":
    unittest.main()
