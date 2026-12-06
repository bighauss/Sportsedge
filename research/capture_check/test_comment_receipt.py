"""comment_receipt tests: the GitHub comment API is a stub. Synthetic hashes only."""
import unittest

import comment_receipt as C

SHA, N, DID = "ab" * 32, 22194, "1mzsfi956I6tt7Q-_C3irgnIKbaysjpE7"
REF = "o/n#57:101"
T = C.aware("2026-12-06T18:00:00Z")


def comment(**kw):
    c = dict(id=101, issue_url="https://api.github.com/repos/o/n/issues/57", user=dict(login="owner"),
             performed_via_github_app=dict(slug="claude-github-mcp-connector"),
             created_at="2026-12-06T16:07:00Z", updated_at="2026-12-06T16:07:00Z",
             body=f"Capture posted.\n- cbb_lines_20261206_morning.csv | {DID} | {N} bytes | sha256 {SHA}\n")
    c.update(kw); return c


def chk(c=None, sha=SHA, n=N, did=DID, t=T, authors=("owner",), app="claude-github-mcp-connector", ref=REF):
    return C.check(ref, sha, n, did, t, authors, app, get=lambda repo, cid: c if c is not None else comment())


class CommentReceipt(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(chk(), (C.aware("2026-12-06T16:07:00Z"), None))

    def test_comma_separated_receipt_line(self):
        csv_line = comment(body=f"nfl_inactives_x.csv, {DID}, {N}, {SHA}\n")      # name, id, bytes, sha
        self.assertEqual(chk(csv_line), (C.aware("2026-12-06T16:07:00Z"), None))
        for body in (f"{DID} 1,{N} {SHA}\n", f"{DID} {N},5 {SHA}\n", f"{DID} 9{N}, {SHA}\n"):
            self.assertEqual(chk(comment(body=body)), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"), body)
        thousands = comment(body=f"{DID} 22,194 {SHA}\n")                     # '194' inside '22,194' is not 194 bytes
        self.assertEqual(chk(thousands, n=194), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"))

    def test_edited_comment_rejected(self):
        self.assertEqual(chk(comment(updated_at="2026-12-06T16:09:00Z")), (None, "COMMENT_EDITED"))

    def test_late_and_cutoff_equality(self):
        self.assertEqual(chk(t=C.aware("2026-12-06T16:00:00Z")), (None, "POSTED_NOT_BEFORE_CUTOFF"))
        self.assertEqual(chk(t=C.aware("2026-12-06T16:07:00Z")), (None, "POSTED_NOT_BEFORE_CUTOFF"))

    def test_mismatched_hash_size_or_id(self):
        for kw in (dict(sha="cd" * 32), dict(n=N + 1), dict(n=2219), dict(did="1mzsfi956I6tt7Q")):
            self.assertEqual(chk(**kw), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"), kw)
        split = comment(body=f"{DID} {N} bytes\nsha256 {SHA}\n")           # parts on different lines
        self.assertEqual(chk(split), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"))
        longer = comment(body=f"x {DID} {N} {SHA}ff\n")                     # hash is a prefix of a longer token
        self.assertEqual(chk(longer), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"))
        upper = comment(body=f"x {DID} {N} {SHA.upper()}\n")
        self.assertEqual(chk(upper), (None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"))

    def test_wrong_author_app_issue(self):
        self.assertEqual(chk(comment(user=dict(login="someone"))), (None, "AUTHOR_NOT_ALLOWED"))
        self.assertEqual(chk(authors=()), (None, "NO_ALLOWED_AUTHOR_GIVEN"))
        self.assertEqual(chk(comment(performed_via_github_app=None)), (None, "APP_NOT_ALLOWED"))
        self.assertEqual(chk(comment(issue_url="https://api.github.com/repos/o/n/issues/58")), (None, "COMMENT_NOT_ON_ISSUE"))
        self.assertEqual(chk(comment(id=999)), (None, "COMMENT_NOT_ON_ISSUE"))

    def test_bad_inputs_and_unavailable(self):
        self.assertEqual(chk(ref="o/n:101"), (None, "BAD_COMMENT_REF"))
        self.assertEqual(chk(sha=SHA.upper()), (None, "SHA_NOT_LOWERCASE_HEX"))
        self.assertEqual(chk(comment(created_at="2026-12-06T16:07:00")), (None, "COMMENT_TIMES_UNREADABLE"))
        def boom(repo, cid): raise RuntimeError("404")
        self.assertEqual(C.check(REF, SHA, N, DID, T, ("owner",), get=boom), (None, "COMMENT_UNAVAILABLE"))

    def test_verified_before_takes_earliest_valid(self):
        cs = {101: comment(), 102: comment(id=102, created_at="2026-12-06T15:00:00Z", updated_at="2026-12-06T15:30:00Z"),
              103: comment(id=103, created_at="2026-12-06T16:30:00Z", updated_at="2026-12-06T16:30:00Z")}
        best, why = C.verified_before(["o/n#57:101", "o/n#57:102", "o/n#57:103"], SHA, N, DID, T, ("owner",),
                                      get=lambda repo, cid: cs[cid])
        self.assertEqual((best, why), (C.aware("2026-12-06T16:07:00Z"), ["COMMENT_EDITED"]))


if __name__ == "__main__":
    unittest.main()
