import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from sportsedge.control_center import RunSpec, RunRegistry
from sportsedge.control_center_pipeline import verify_attempt, accept_attempt, read_accepted_receipt, PIPELINES, IntakeError

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def pack(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.registry = RunRegistry(self.root)
        self.cutoff = "2026-12-13T18:00:00Z"

    def fixture(self, sport):
        src = {"NFL": "board", "CBB": "dk_board", "CFB": "operator_lines"}[sport]
        other = {"NFL": ["history"], "CBB": ["cbbd_ratings_adjusted", "cbbd_games", "cbbd_games_teams", "espn_scoreboard"],
                 "CFB": ["games", "advanced", "team_stats", "talent", "returning", "ratings", "teams", "venues", "player_rushing", "player_passing", "player_receiving"]}[sport]
        files = [{"source": s, "file": s+".raw", "sha256": digest(s.encode())} for s in [src, *other]]
        model = b"synthetic model bytes for "+sport.encode()
        raw = pack({"schema": 1, "model": {"file":"model.raw", "sha256":digest(model)}, "files": files})
        spec = RunSpec(sport, "a"*40, digest(model), files[0]["sha256"], digest(raw), self.cutoff)
        run_id, = self.registry.submit("run it "+sport, [spec])
        claim = self.registry.claim_next("worker")
        attempt = self.root/run_id/str(claim.generation)
        for p in [attempt.parent, attempt, attempt/"inputs", attempt/"outputs"]:
            p.mkdir(mode=0o700, exist_ok=True)
        def write(folder, name, data):
            p = attempt/folder/name
            p.write_bytes(data)
            p.chmod(0o600)
        write("inputs", "manifest.json", raw)
        write("inputs", "model.raw", model)
        for f in files:
            write("inputs", f["file"], f["source"].encode())
        put = lambda name, doc: write("outputs", name, pack(doc))
        receipts = [{"source": f["source"], "sha256": f["sha256"], "observed_utc": self.cutoff} for f in files]
        if sport == "NFL":
            put("manifest.json", {"status":"PAPER / 0u / NON_COUNTED", "asof_utc": self.cutoff,
                 "inputs_sha256": {f["source"]:f["sha256"] for f in files}, "code_sha256":{"nfl_game_model.py":spec.model_sha256},
                 "ledger_rows":1, "card_count":0, "experimental_card_count":0, "config":{"approved_stake_u":0}})
            write("outputs", "ledger.jsonl", pack({"approved_stake_u":0})+b"\n")
            put("experimental_card.json", {"status":"PAPER / 0u / NON_COUNTED","plays":[],"withheld":[]})
        elif sport == "CBB":
            card = {"schema":"sportsedge-cbbd-paper-card-v1","status":"CBBD_PAPER_CARD_PAPER_0U_UNVALIDATED",
                    "sport":"CBB","freeze_utc":self.cutoff,"model_code_sha256":spec.model_sha256,
                    "approved_stake_u":0,"official_counted":0,"rows":[],"priced_market_rows":0}
            card["card_sha256"] = digest(pack(card))
            put("cbb_card.json",card)
            put("receipts.json", receipts)
            write("outputs", "cbb_card.md", b"synthetic PAPER card")
        else:
            put("cfb_run_it.json", {"model_projections":{"model_file_sha256":spec.model_sha256,"run_utc":self.cutoff},
                  "card":{"schema":"sportsedge-cfb-run-it-card-v1","run_utc":self.cutoff,"rechecked_utc":self.cutoff,
                  "eligibility":{"state":"RESEARCH_ONLY","official_counted":0,"approved_stake_u":0},
                  "rows":[],"withheld":[],"receipts":receipts}})
            write("outputs", "cfb_card.md", b"synthetic PAPER card")
        return spec, claim, attempt

    def test_all_sports_routes_and_no_fake_card(self):
        self.assertEqual(set(PIPELINES), {"NFL","CBB","CFB","MLB","PGA"})
        self.assertIsNone(PIPELINES["MLB"].card)
        self.assertIsNone(PIPELINES["PGA"].card)
        for sport in ("MLB","PGA"):
            spec=RunSpec(sport,"a"*40,"b"*64,"c"*64,"d"*64,self.cutoff)
            with self.assertRaisesRegex(IntakeError,"NO_CANONICAL_CARD"):
                verify_attempt(spec,self.root)

    def test_nfl_accept_is_fenced_and_is_metadata_only(self):
        spec, claim, path = self.fixture("NFL")
        result = verify_attempt(spec,path)
        self.assertEqual(result["status"],"PAPER_0U_UNVERIFIED_SOURCE")
        self.assertTrue(accept_attempt(self.registry,claim,self.root))
        row = self.registry.get(spec.run_id)
        self.assertEqual(row["state"],"DONE")
        self.assertEqual(row["artifact_sha256"],digest((path/"verified.json").read_bytes()))
        self.assertFalse(accept_attempt(self.registry,claim,self.root))

    def test_native_cbb_and_cfb_receipts(self):
        for sport in ("CBB","CFB"):
            with self.subTest(sport=sport):
                spec,claim,path=self.fixture(sport)
                self.assertEqual(verify_attempt(spec,path)["sport"],sport)
                self.assertTrue(accept_attempt(self.registry,claim,self.root))

    def test_accepted_receipt_rechecks_artifacts(self):
        spec,claim,path=self.fixture("NFL")
        self.assertTrue(accept_attempt(self.registry,claim,self.root))
        self.assertEqual(read_accepted_receipt(self.registry,spec.run_id,self.root)["status"],
                         "PAPER_0U_UNVERIFIED_SOURCE")
        p=path/"outputs"/"experimental_card.json"
        p.write_bytes(p.read_bytes()+b" ")
        with self.assertRaises(IntakeError):
            read_accepted_receipt(self.registry,spec.run_id,self.root)

    def test_model_bytes_must_match(self):
        spec,claim,path=self.fixture("NFL")
        (path/"inputs"/"model.raw").write_bytes(b"other")
        with self.assertRaises(IntakeError): verify_attempt(spec,path)

    def test_tampered_input_cannot_complete(self):
        spec,claim,path=self.fixture("NFL")
        (path/"inputs"/"history.raw").write_bytes(b"tampered")
        with self.assertRaises(IntakeError): accept_attempt(self.registry,claim,self.root)
        self.assertEqual(self.registry.get(spec.run_id)["state"],"CLAIMED")

    def test_mismatched_native_manifest_and_positive_stake_block(self):
        spec,claim,path=self.fixture("NFL")
        p=path/"outputs"/"manifest.json"; m=json.loads(p.read_bytes())
        m["inputs_sha256"]["board"]="c"*64; p.write_bytes(pack(m))
        with self.assertRaises(IntakeError): verify_attempt(spec,path)
        m["inputs_sha256"]["board"]=spec.snapshot_sha256; p.write_bytes(pack(m))
        (path/"outputs"/"ledger.jsonl").write_bytes(b'{"approved_stake_u":1}\n')
        with self.assertRaises(IntakeError): verify_attempt(spec,path)

    def test_artifact_symlink_and_missing_native_receipt_block(self):
        spec,claim,path=self.fixture("CBB")
        p=path/"outputs"/"cbb_card.md"; p.unlink(); p.symlink_to(path/"inputs"/"dk_board.raw")
        with self.assertRaises(IntakeError): verify_attempt(spec,path)
        p.unlink(); p.write_bytes(b"synthetic"); p.chmod(0o600)
        (path/"outputs"/"receipts.json").write_bytes(b"[]")
        with self.assertRaises(IntakeError): verify_attempt(spec,path)

    def test_cfb_post_cutoff_receipt_is_not_pregame_evidence(self):
        spec,claim,path=self.fixture("CFB")
        p=path/"outputs"/"cfb_run_it.json"; m=json.loads(p.read_bytes())
        m["card"]["receipts"][1]["observed_utc"]="2026-12-13T18:00:01Z"; p.write_bytes(pack(m))
        with self.assertRaises(IntakeError): verify_attempt(spec,path)

if __name__=="__main__":
    unittest.main()
