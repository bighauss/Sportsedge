"""sha_receipt tests (RECEIPT-TRUST-01): a real temporary git repo; the GitHub activity API is a stub.
Fail-before/pass-after: a forged {status, push_utc, sha256} JSON passed the 2bef3ea1 verified_before; now rejected."""
import json, os, subprocess, tempfile, unittest
from argparse import Namespace
from pathlib import Path

import sha_receipt as R

T = R.aware


class Receipt(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.d)], check=True)
        (self.d / "card.csv").write_text("a,b\n1,2\n")
        R.main(["record", "--file", f"{self.d / 'card.csv'}=card", "--out", str(self.d / "r.json")])
        g = ["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(g + ["add", "r.json"], check=True); subprocess.run(g + ["commit", "-qm", "r"], check=True)
        self.commit = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.card = R.sha256(self.d / "card.csv")
        self.push = [dict(after=self.commit, ref="refs/heads/b", timestamp="2026-12-06T15:00:00Z")]

    def gh(self, acts):
        return lambda repo, branch: acts if (repo, branch) == ("o/n", "b") else []

    def ptr(self, **kw):
        p = dict(repo="o/n", branch="b", commit=self.commit, receipts="r.json"); p.update(kw)
        f = self.d / f"p{len(list(self.d.glob('p*.json')))}.json"; f.write_text(json.dumps(p)); return f

    def vb(self, files, t="2026-12-06T18:00:00Z", acts=None, sha=None):
        return R.verified_before(files, sha or self.card, T(t), self.d, self.gh(self.push if acts is None else acts))

    def test_valid_receipt(self):
        best, why = self.vb([self.ptr()])
        self.assertEqual((best, why), (T("2026-12-06T15:00:00Z"), []))

    def test_forged_verify_json_is_not_trusted(self):
        # owner repro: a hand-written {status: VERIFIED, push_utc, sha256} used to pass verified_before
        f = self.d / "forged.json"
        f.write_text(json.dumps(dict(status="VERIFIED", push_utc="2026-12-06T15:00:00Z", sha256=[self.card])))
        best, why = self.vb([f])
        self.assertIsNone(best); self.assertEqual(why, ["POINTER_MISSING_REPO"])

    def test_forged_pointer_claims_and_missing_or_tampered(self):
        cases = ((dict(commit=self.commit[:12]), "POINTER_COMMIT_NOT_FULL_SHA"),
                 (dict(commit="f" * 40), "COMMITTED_RECEIPT_NOT_FOUND"),
                 (dict(receipts="nope.json"), "COMMITTED_RECEIPT_NOT_FOUND"),
                 (dict(repo="evil/n"), "NO_SERVER_PUSH_RECEIPT"),          # server has no push for that repo
                 (dict(branch="other"), "NO_SERVER_PUSH_RECEIPT"),
                 (dict(status_at_verify="VERIFIED", push_utc_at_verify="2026-12-06T01:00:00Z", commit="0" * 40),
                  "COMMITTED_RECEIPT_NOT_FOUND"))
        for kw, want in cases:
            best, why = self.vb([self.ptr(**kw)])
            self.assertIsNone(best, kw); self.assertEqual(why, [want], kw)
        (self.d / "bad.json").write_text("{")
        self.assertEqual(self.vb([self.d / "bad.json"]), (None, ["POINTER_UNREADABLE"]))

    def test_tampered_local_receipt_does_not_add_sha(self):
        # editing the working-tree receipts file to add a hash changes nothing: only committed bytes count
        r = json.loads((self.d / "r.json").read_text()); r["files"].append(dict(label="x", sha256="a" * 64, bytes=1))
        (self.d / "r.json").write_text(json.dumps(r))
        self.assertEqual(self.vb([self.ptr()], sha="a" * 64), (None, []))

    def test_no_server_push_and_wrong_ref(self):
        self.assertEqual(self.vb([self.ptr()], acts=[]), (None, ["NO_SERVER_PUSH_RECEIPT"]))
        acts = [dict(after=self.commit, ref="refs/heads/elsewhere", timestamp="2026-12-06T15:00:00Z"),
                dict(after=self.commit, timestamp="2026-12-06T15:00:00Z")]       # ref missing is not accepted
        self.assertEqual(self.vb([self.ptr()], acts=acts), (None, ["NO_SERVER_PUSH_RECEIPT"]))
        def boom(repo, branch): raise RuntimeError("offline")
        self.assertEqual(R.verified_before([self.ptr()], self.card, T("2026-12-06T18:00:00Z"), self.d, boom),
                         (None, ["SERVER_ACTIVITY_UNAVAILABLE"]))

    def test_cutoff_is_strict(self):
        self.assertEqual(self.vb([self.ptr()], t="2026-12-06T15:00:00Z"), (None, ["PUSH_NOT_BEFORE_CUTOFF"]))
        self.assertEqual(self.vb([self.ptr()], t="2026-12-06T14:59:59Z"), (None, ["PUSH_NOT_BEFORE_CUTOFF"]))
        self.assertEqual(self.vb([self.ptr()], t="2026-12-06T15:00:01Z")[0], T("2026-12-06T15:00:00Z"))

    def test_verify_writes_untrusted_pointer(self):
        a = Namespace(receipts=str(self.d / "r.json"), repo_path="r.json", commit=self.commit, repo="o/n", branch="b",
                      out=str(self.d / "v.json"))
        cwd = os.getcwd(); os.chdir(self.d)
        try:
            v = R.verify(a, gh=self.gh(self.push))
            self.assertEqual((v["status_at_verify"], v["kind"]), ("VERIFIED", "SHA_RECEIPT_POINTER_UNTRUSTED_UNTIL_REVERIFIED"))
            (self.d / "r.json").write_text((self.d / "r.json").read_text() + " ")
            self.assertEqual(R.verify(a, gh=self.gh(self.push))["status_at_verify"], "LOCAL_FILE_DIFFERS_FROM_COMMIT")
        finally:
            os.chdir(cwd)
        # a pointer whose cached status was edited to VERIFIED still re-verifies from authority
        p = json.loads((self.d / "v.json").read_text()); p["status_at_verify"] = "VERIFIED"
        (self.d / "v.json").write_text(json.dumps(p))
        self.assertEqual(self.vb([self.d / "v.json"], acts=[]), (None, ["NO_SERVER_PUSH_RECEIPT"]))


if __name__ == "__main__":
    unittest.main()
