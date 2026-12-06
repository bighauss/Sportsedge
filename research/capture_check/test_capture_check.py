"""capture_check tests. Synthetic files only."""
import json, tempfile, unittest
from pathlib import Path

import capture_check as C

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"
GAMES = ("game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team\n"
         "g1,2026,REG,13,2026-12-06,Sunday,13:00,ATL,DET\n"      # 18:00Z
         "g2,2026,REG,13,2026-12-06,Sunday,16:05,LAC,TB\n"       # 21:05Z
         "g3,2026,REG,13,2026-12-06,Sunday,20:20,HOU,PIT\n")     # 01:20Z Dec 7
ROW = "A B,ATL,ATL Falcons @ DET Lions,Receptions,4.5,-110,-110,10:38 AM\n"
ROW2 = "C D,LAC,LA Chargers @ TB Buccaneers,Receptions,3.5,-120,+100,10:39 AM\n"


class Check(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "games.csv").write_text(GAMES)

    def run_(self, body, created="2026-12-06T16:41:00Z", modified=None, extra=(), expect=("2026-12-06T18:00:00Z",
             "2026-12-06T21:05:00Z"), size=None, revisions=1):
        f = self.d / "cap.csv"; f.write_bytes((HDR + body).encode())
        b = f.read_bytes()
        meta = [dict(id="x", name="nfl_props_20261206_a.csv", createdTime=created, modifiedTime=modified or created,
                     fileSize=size or str(len(b)), revisions=revisions)] + list(extra)
        (self.d / "m.json").write_text(json.dumps(meta))
        args = ["--meta", str(self.d / "m.json"), "--file", str(f), "--drive-id", "x", "--window-start", "2026-12-06T16:30:00Z",
                "--window-end", "2026-12-06T17:00:00Z", "--capture-date", "2026-12-06", "--games",
                str(self.d / "games.csv"), "--out", str(self.d / "o.json")] + sum([["--expect-kickoff", k] for k in expect], [])
        code = C.main(args)
        return code, json.loads((self.d / "o.json").read_text())

    def test_ok(self):
        code, o = self.run_(ROW + ROW2)
        self.assertEqual((code, o["verdict"]), (0, "OK"), o)
        self.assertEqual(o["info"]["games"], {"ATL@DET": 1, "LAC@TB": 1})

    def test_overwritten_size_revisions(self):
        self.assertEqual(self.run_(ROW + ROW2, modified="2026-12-06T18:30:00Z")[1]["fail"], {"OVERWRITTEN_AFTER_CREATION": 1})
        self.assertEqual(self.run_(ROW + ROW2, size="5")[1]["fail"], {"SIZE_MISMATCH": 1})
        self.assertEqual(self.run_(ROW + ROW2, revisions=2)[1]["fail"], {"NOT_SINGLE_REVISION": 1})
        self.assertEqual(self.run_(ROW + ROW2, revisions=-1)[1]["fail"], {"NOT_SINGLE_REVISION": 1})

    def test_missing_wave_and_outside_window(self):
        code, o = self.run_(ROW)                                   # afternoon game absent
        self.assertEqual((code, o["fail"]), (2, {"EXPECTED_GAME_MISSING": 1}))
        self.assertEqual(o["info"]["expected_games_missing"], ["LAC@TB"])
        o = self.run_(ROW + ROW2, created="2026-12-06T18:10:00Z")[1]
        self.assertEqual(o["fail"], {"NO_FILE_CREATED_IN_WINDOW": 1, "FILE_CREATED_OUTSIDE_WINDOW": 1})

    def test_row_after_receipt_and_degradations(self):
        late = "E F,ATL,ATL Falcons @ DET Lions,Receptions,2.5,-110,-110,10:45 AM\n"
        self.assertEqual(self.run_(ROW + ROW2 + late)[1]["fail"], {"ROW_CAPTURED_AFTER_DRIVE_RECEIPT": 1})
        bad = ("- summary: x,,junk,,,,,\n"
               "G H,ATL,ATL Falcons @ DET Lions,Receptions,1.5,-110,abc,10:38 AM\n"
               "M N,ATL,ATL Falcons @ DET Lions,Anytime TD,,+550,,10:38 AM\n"
               "A B,ATL,ATL Falcons @ DET Lions,Receptions,4.5,-115,-105,10:38 AM\n"
               "I J,HOU,HOU Texans @ PIT Steelers,Receptions,1.5,-110,-110,10:38 AM\n"
               "K L,ATL,ATL Falcons @ DET Lions,Receptions,1.5,-110,-110,noon\n")
        code, o = self.run_(ROW + ROW2 + bad)
        self.assertEqual(code, 1)
        self.assertEqual(o["degraded"], {"MALFORMED_ROW": 1, "INVALID_PRICE": 1, "CONFLICTING_DUPLICATE_ROWS": 1,
                                         "UNPARSEABLE_CAPTURE_TIME": 1, "GAME_OUTSIDE_EXPECTED_WAVES": 1})

    def test_second_file_in_window(self):
        other = dict(id="y", name="nfl_props_20261206_b.csv", createdTime="2026-12-06T16:50:00Z",
                     modifiedTime="2026-12-06T16:50:00Z", fileSize="9", revisions=1)
        self.assertEqual(self.run_(ROW + ROW2, extra=[other])[1]["degraded"], {"MULTIPLE_FILES_IN_WINDOW": 1})

    def test_owner_repro_row_nine_hours_outside_window(self):
        # owner #57 c7448391705: window 16:30-17:00Z, Drive 16:41Z, row at 1:00 AM CT (07:00Z) -> old verdict OK, exit 0
        early = "A B,ATL,ATL Falcons @ DET Lions,Receptions,4.5,-110,-110,1:00 AM\n"
        code, o = self.run_(early + ROW2)
        self.assertEqual((code, o["fail"]), (2, {"ROW_OUTSIDE_CAPTURE_WINDOW": 1, "EXPECTED_GAME_MISSING": 1}))
        self.assertEqual(o["info"]["expected_games_missing"], ["ATL@DET"])     # quarantined row gives no coverage

    def test_capture_utc_must_agree(self):
        hdr = HDR.strip() + ",capture_utc\n"
        body = (hdr + ROW.strip() + ",2026-12-06T16:38:00Z\n" + ROW2.strip() + ",2026-12-06T12:00:00Z\n")
        o = self.run_raw(body)
        self.assertEqual(o["fail"], {"CONTRADICTORY_CAPTURE_TIMES": 1, "EXPECTED_GAME_MISSING": 1})

    def run_raw(self, text):
        f = self.d / "cap.csv"; f.write_bytes(text.encode()); b = f.read_bytes()
        (self.d / "m.json").write_text(json.dumps([dict(id="x", name="n.csv", createdTime="2026-12-06T16:41:00Z",
                                                       modifiedTime="2026-12-06T16:41:00Z", fileSize=str(len(b)), revisions=1)]))
        C.main(["--meta", str(self.d / "m.json"), "--file", str(f), "--drive-id", "x", "--window-start", "2026-12-06T16:30:00Z",
                "--window-end", "2026-12-06T17:00:00Z", "--capture-date", "2026-12-06", "--games", str(self.d / "games.csv"),
                "--expect-kickoff", "2026-12-06T18:00:00Z", "--expect-kickoff", "2026-12-06T21:05:00Z", "--out", str(self.d / "o.json")])
        return json.loads((self.d / "o.json").read_text())

    def test_coverage_counts_eligible_rows_only(self):
        bad = "C D,LAC,LA Chargers @ TB Buccaneers,Receptions,3.5,abc,-110,10:39 AM\n"     # only afternoon row is invalid
        code, o = self.run_(ROW + bad)
        self.assertEqual(o["fail"], {"EXPECTED_GAME_MISSING": 1})
        self.assertEqual(o["info"]["games"], {"ATL@DET": 1, "LAC@TB": 1})
        self.assertEqual(o["info"]["games_eligible"], {"ATL@DET": 1})
        self.assertEqual(o["info"]["rows_quarantined_by_reason"], {"INVALID_PRICE": 1})

    def test_sha_receipt_anchor(self):
        import hashlib, subprocess
        import sha_receipt as R
        code, o = self.run_(ROW + ROW2)
        self.assertEqual((o["info"]["sha_receipt"]["status"], o["evidence_status"]), ("METADATA_ONLY_UNVERIFIED", "NOT_EVIDENCE_GRADE"))
        sha = hashlib.sha256((self.d / "cap.csv").read_bytes()).hexdigest()
        repo = self.d / "repo"; subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "r.json").write_text(json.dumps(dict(files=[dict(label="cap", sha256=sha, bytes=1)])))
        g = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(g + ["add", "r.json"], check=True); subprocess.run(g + ["commit", "-qm", "r"], check=True)
        commit = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        (self.d / "p.json").write_text(json.dumps(dict(repo="o/n", branch="b", commit=commit, receipts="r.json")))
        (self.d / "forged.json").write_text(json.dumps(dict(status="VERIFIED", push_utc="2026-12-06T16:50:00Z", sha256=[sha])))
        orig = R.activity
        try:
            for ptr, push, want in (("p.json", "2026-12-06T16:50:00Z", "SHA_VERIFIED_BEFORE_START"),
                                    ("p.json", "2026-12-06T18:00:00Z", "METADATA_ONLY_UNVERIFIED"),   # == kickoff: not before
                                    ("forged.json", "2026-12-06T16:50:00Z", "METADATA_ONLY_UNVERIFIED")):
                R.activity = lambda repo_, branch, push=push: [dict(after=commit, ref="refs/heads/b", timestamp=push)]
                C.main(["--meta", str(self.d / "m.json"), "--file", str(self.d / "cap.csv"), "--drive-id", "x",
                        "--window-start", "2026-12-06T16:30:00Z", "--window-end", "2026-12-06T17:00:00Z",
                        "--capture-date", "2026-12-06", "--games", str(self.d / "games.csv"),
                        "--expect-kickoff", "2026-12-06T18:00:00Z", "--expect-kickoff", "2026-12-06T21:05:00Z",
                        "--sha-verify", str(self.d / ptr), "--receipt-repo", str(repo), "--out", str(self.d / "o.json")])
                o = json.loads((self.d / "o.json").read_text())
                self.assertEqual(o["info"]["sha_receipt"]["status"], want, (ptr, push))
                ok = want == "SHA_VERIFIED_BEFORE_START"
                self.assertEqual("NO_SHA_RECEIPT_BEFORE_START" in o["degraded"], not ok)
                self.assertEqual(o["evidence_status"], "EVIDENCE_GRADE" if ok else "NOT_EVIDENCE_GRADE")
        finally:
            R.activity = orig

    def test_comment_receipt_source(self):
        import hashlib
        import comment_receipt as CR
        self.run_(ROW + ROW2)
        b = (self.d / "cap.csv").read_bytes(); sha = hashlib.sha256(b).hexdigest()
        body = f"- nfl_props_20261206_a.csv | x | {len(b)} bytes | sha256 {sha}"
        base = dict(id=5, issue_url="https://api.github.com/repos/o/n/issues/57", user=dict(login="owner"), body=body)
        orig = CR.fetch
        try:
            for created, updated, author, want in (
                    ("2026-12-06T16:45:00Z", "2026-12-06T16:45:00Z", "owner", "SHA_VERIFIED_BEFORE_START"),
                    ("2026-12-06T16:45:00Z", "2026-12-06T16:50:00Z", "owner", "METADATA_ONLY_UNVERIFIED"),   # edited
                    ("2026-12-06T18:00:00Z", "2026-12-06T18:00:00Z", "owner", "METADATA_ONLY_UNVERIFIED"),   # at kickoff
                    ("2026-12-06T16:45:00Z", "2026-12-06T16:45:00Z", "other", "METADATA_ONLY_UNVERIFIED")):
                CR.fetch = lambda repo, cid, c=dict(base, created_at=created, updated_at=updated, user=dict(login=author)): c
                C.main(["--meta", str(self.d / "m.json"), "--file", str(self.d / "cap.csv"), "--drive-id", "x",
                        "--window-start", "2026-12-06T16:30:00Z", "--window-end", "2026-12-06T17:00:00Z",
                        "--capture-date", "2026-12-06", "--games", str(self.d / "games.csv"),
                        "--expect-kickoff", "2026-12-06T18:00:00Z", "--expect-kickoff", "2026-12-06T21:05:00Z",
                        "--comment-receipt", "o/n#57:5", "--comment-author", "owner", "--out", str(self.d / "o.json")])
                o = json.loads((self.d / "o.json").read_text())
                self.assertEqual(o["info"]["sha_receipt"]["status"], want, (created, updated, author))
                self.assertEqual(o["evidence_status"] == "EVIDENCE_GRADE", want == "SHA_VERIFIED_BEFORE_START")
                if want == "SHA_VERIFIED_BEFORE_START":
                    self.assertEqual(o["info"]["sha_receipt"]["source"], "ISSUE_COMMENT")
        finally:
            CR.fetch = orig

    def test_ct_suffix_format(self):
        import datetime as dt
        self.assertEqual(C.ct_time("09:08 CT", dt.date(2026, 12, 6)).isoformat(), "2026-12-06T15:08:00+00:00")
        self.assertIsNone(C.ct_time("13:08 PM", dt.date(2026, 12, 6)))
        self.assertEqual(C.ct_time("2026-11-30 09:14 CT", dt.date(2026, 12, 6)).isoformat(), "2026-11-30T15:14:00+00:00")


if __name__ == "__main__":
    unittest.main()
