from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
import csv
import hashlib
import os
import json
from pathlib import Path
import tempfile
import unittest

from sportsedge.control_center import RunSpec, RunRegistry
from sportsedge.control_center_api import create_server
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

    def test_real_nfl_r2_runner_to_receipt(self):
        # Actual canonical runner, deterministic synthetic historical rows. No provider.
        from models.nfl import runit_nfl as native
        stage=self.root/"stage"; stage.mkdir(mode=0o700)
        h=stage/"history.raw"; b=stage/"board.raw"; model=stage/"model.raw"
        hdr=["game_id","season","game_type","week","gameday","gametime","away_team","away_score",
             "home_team","home_score","location","away_rest","home_rest","spread_line","total_line",
             "roof","temp","wind","away_qb_id","home_qb_id"]
        teams=["BUF","NYJ","KC","LV"]
        with h.open("w",newline="") as stream:
            w=csv.writer(stream); w.writerow(hdr)
            for wk in range(1,15):
                for a,home in [(teams[wk%4],teams[(wk+1)%4]),(teams[(wk+2)%4],teams[(wk+3)%4])]:
                    w.writerow([f"2025_{wk}_{a}_{home}",2025,"REG",wk,f"2025-09-{wk+6:02d}","13:00",a,20,home,
                                30 if home in ("BUF","KC") else 17,"Home",7,7,-3,44,"outdoors",60,5,a+"QB",home+"QB"])
        def game(a,h):
            return dict(book="DK",away=a,home=h,spread=-3.5,sp_a=-110,sp_h=-110,total=44.5,o=-110,u=-110,
                        ml_a=150,ml_h=-170,h1_spread=-1.5,h1_a=-110,h1_h=-110,h1_total=22.5,
                        h1_o=-110,h1_u=-110,h1_ml_a=140,h1_ml_h=-160)
        b.write_bytes(pack({"games":[game("NYJ","BUF"),game("LV","KC")],"props":[]}))
        model.write_bytes((Path(native.__file__).parent/"game_model_r2"/"nfl_game_model.py").read_bytes())
        m=stage/"manifest.json"
        m.write_bytes(pack({"schema":1,"model":{"file":model.name,"sha256":digest(model.read_bytes())},
                            "files":[{"source":source,"file":f.name,"sha256":digest(f.read_bytes())}
                                     for source,f in [("board",b),("history",h)]]}))
        for f in (h,b,model,m):
            f.chmod(0o600)
        spec=RunSpec("NFL","a"*40,digest(model.read_bytes()),digest(b.read_bytes()),digest(m.read_bytes()),
                     "2025-12-01T17:00:00Z")
        # Fixture credentials prove distinct local identities, not deployment
        # or connectivity from external agent runtimes.
        tokens = {"dot":"D"*43,"chatgpt":"C"*43}
        catalog = self.root/"approved-paper-runs.json"
        catalog.write_bytes(pack({"schema":1, "mode":"PAPER_REPLAY_ONLY",
                                  "sports": {"NFL": {k:v for k,v in vars(spec).items() if k!="sport"}}}))
        token_path = self.root/"command-api-agents.json"
        token_path.write_bytes(pack({"schema":1,"agents":{
            name:{"token_sha256":digest(token.encode()),"sports":["NFL"],"permissions":["submit"]}
            for name,token in tokens.items()}}))
        for f in (catalog, token_path):
            f.chmod(0o600)

        def pair(server):
            def submit(request):
                actor, command = request
                c = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    c.request("POST", "/v1/commands", pack({"command":command}),
                              {"Content-Type":"application/json", "Authorization":"Bearer "+tokens[actor]})
                    r = c.getresponse()
                    return r.status, json.loads(r.read())
                finally:
                    c.close()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(submit, (("dot","run it NFL"),("chatgpt","SportsEdge run NFL"))))

        def start(server):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            return thread

        from unittest.mock import patch
        from sportsedge.control_center_worker import run_nfl_once
        import subprocess
        checkout = Path(native.__file__).resolve().parents[2]
        with create_server(self.root, port=0, agent_auth=True) as server:
            th = start(server)
            try:
                queued = pair(server)
                expected = {"sport":"NFL", "run_id":spec.run_id,"state":"QUEUED"}
                self.assertTrue(all(code==200 and body["runs"]==[expected] for code,body in queued))
            finally:
                server.shutdown()
                th.join()

        # Actual runner subprocess. Only checkout attestation is mocked because
        # the fixture commit is synthetic; all input/artifact hash checks run.
        with patch("sportsedge.control_center_worker.check_checkout"), patch(
            "sportsedge.control_center_worker.subprocess.run", wraps=subprocess.run
        ) as launch:
            with ThreadPoolExecutor(max_workers=2) as pool:
                states = list(pool.map(lambda name: run_nfl_once(
                    RunRegistry(self.root),spec.run_id,stage,checkout,name), ("A","B")))
            self.assertEqual(states.count("ACCEPTED_PAPER_REPLAY"),1)
            self.assertEqual(launch.call_count,1)
        reopened = RunRegistry(self.root)
        self.assertEqual(run_nfl_once(reopened,spec.run_id,stage,checkout,"worker"),"ALREADY_ACCEPTED")
        self.assertEqual(len(reopened.list_runs()),1)
        self.assertEqual(reopened.get(spec.run_id)["generation"],1)
        attempt = self.root/spec.run_id/"1"
        receipt = read_accepted_receipt(reopened,spec.run_id,self.root)
        self.assertEqual(len(receipt["artifacts"]),3)
        self.assertEqual(len((attempt/"outputs"/"ledger.jsonl").read_bytes().splitlines()),24)
        card = attempt/"outputs"/"experimental_card.json"
        self.assertEqual(receipt["model_sha256"],spec.model_sha256)
        self.assertEqual(receipt["snapshot_sha256"],spec.snapshot_sha256)
        self.assertEqual(receipt["inputs_sha256"],spec.inputs_sha256)
        with create_server(self.root, port=0, agent_auth=True) as server:
            th = start(server)
            try:
                completed = pair(server)
                self.assertEqual({code for code,_ in completed},{200})
                self.assertEqual({body["authenticated_agent"] for _,body in completed},{"dot","chatgpt"})
                self.assertEqual(completed[0][1]["runs"],completed[1][1]["runs"])
                _, body = completed[0]
                self.assertEqual(body["runs"],[{
                    **expected,"state":"DONE","receipt_sha256":digest((attempt/"verified.json").read_bytes()),
                    "card_sha256":digest(card.read_bytes())}])
                card.write_bytes(card.read_bytes()+b" ")
                for code, body in pair(server):
                    self.assertEqual(code,409)
                    self.assertEqual(body["blocked"],{"NFL":"ACCEPTED_ARTIFACT_DRIFT"})
                    # Retain the same run identity, but never return a bad receipt or card digest.
                    self.assertEqual(body["runs"],[{**expected,"state":"HELD"}])
                    self.assertNotIn("receipt_sha256", body["runs"][0])
                    self.assertNotIn("card_sha256", body["runs"][0])
            finally:
                server.shutdown()
                th.join()

    def test_all_sports_routes_and_no_fake_card(self):
        self.assertEqual(set(PIPELINES), {"NFL","CBB","CFB","MLB","PGA"})
        self.assertIsNone(PIPELINES["MLB"].card)
        self.assertIsNone(PIPELINES["PGA"].card)
        for sport in ("MLB","PGA"):
            spec=RunSpec(sport,"a"*40,"b"*64,"c"*64,"d"*64,self.cutoff)
            with self.assertRaisesRegex(IntakeError,"NATIVE_ARTIFACT_UNREADABLE"):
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

    def test_owner_delivery_prepares_only_the_accepted_canonical_bytes(self):
        from sportsedge.control_center_pipeline import prepare_owner_card
        spec, claim, attempt = self.fixture("NFL")
        with self.assertRaisesRegex(IntakeError, "NO_ACCEPTED_ARTIFACT"):
            prepare_owner_card(self.registry, spec.run_id, self.root)
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        prepared = prepare_owner_card(self.registry, spec.run_id, self.root)
        card = attempt/"outputs"/PIPELINES["NFL"].card
        self.assertEqual(prepared.card_bytes, card.read_bytes())
        self.assertEqual(prepared.card_sha256, digest(prepared.card_bytes))
        self.assertEqual(prepared.receipt_sha256, digest((attempt/"verified.json").read_bytes()))
        self.assertEqual(prepared.run_id, spec.run_id)
        self.assertNotIn("card_bytes", repr(prepared))
        self.assertNotIn("card_bytes", read_accepted_receipt(self.registry, spec.run_id, self.root))
        elsewhere = attempt/"outputs"/"other.json"
        card.rename(elsewhere)
        card.symlink_to(elsewhere)
        with self.assertRaises(IntakeError):
            prepare_owner_card(self.registry, spec.run_id, self.root)

    def test_owner_delivery_rejects_bytes_changed_after_receipt_verification(self):
        from unittest.mock import patch
        from sportsedge import control_center_pipeline as pipeline
        spec, claim, attempt = self.fixture("NFL")
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        card = attempt/"outputs"/PIPELINES["NFL"].card
        original_file = pipeline._file
        def changed(directory, name, **kwargs):
            result = original_file(directory, name, **kwargs)
            if name == "verified.json":
                card.write_bytes(card.read_bytes() + b" ")
            return result
        with patch.object(pipeline, "_file", side_effect=changed):
            with self.assertRaisesRegex(IntakeError, "ACCEPTED_ARTIFACT_DRIFT"):
                pipeline.prepare_owner_card(self.registry, spec.run_id, self.root)

    def test_private_delivery_claim_resumes_without_duplicate_send(self):
        from unittest.mock import Mock
        from sportsedge.control_center_delivery import OwnerRoute, deliver_owner_card
        spec, claim, attempt = self.fixture("NFL")
        route = OwnerRoute("test-owner", "test-private-room")
        upload, send = Mock(return_value="library-file"), Mock(return_value="message-id")
        def invoke(owner_context=route):
            return deliver_owner_card(RunRegistry(self.root), spec.run_id, self.root,
                                      configured_owner=route, verified_private_context=owner_context,
                                      upload=upload, send=send)
        self.assertEqual(invoke(OwnerRoute("test-owner","wrong-room"))["status"], "OWNER_ROUTE_DENIED")
        self.assertEqual(invoke()["status"], "CARD_NOT_READY")
        upload.assert_not_called()
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: invoke(), range(2)))
        result = invoke()
        self.assertEqual(result["status"], "DELIVERY_ACCEPTED")
        self.assertEqual(result["message_id"], "message-id")
        upload.assert_called_once()
        self.assertEqual(upload.call_args.args[0].card_bytes,
                         (attempt/"outputs"/PIPELINES["NFL"].card).read_bytes())
        send.assert_called_once_with(route, "library-file")

    def test_final_delivery_requires_exact_owner_pins_before_side_effects(self):
        from unittest.mock import Mock
        from sportsedge.control_center_delivery import OwnerRoute, deliver_final_owner_card
        from sportsedge.control_center_pipeline import prepare_owner_card
        spec, claim, _ = self.fixture("NFL")
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        card = prepare_owner_card(self.registry, spec.run_id, self.root)
        route = OwnerRoute("test-owner", "test-private-room")
        upload = Mock(return_value="library-file")
        send = Mock(return_value="message-id")

        def deliver(receipt_sha256, card_sha256):
            return deliver_final_owner_card(
                self.registry, spec.run_id, self.root,
                expected_receipt_sha256=receipt_sha256, expected_card_sha256=card_sha256,
                configured_owner=route, verified_private_context=route,
                upload=upload, send=send,
            )

        for pins in (("", card.card_sha256),
                     ("f" * 64, card.card_sha256),
                     (card.receipt_sha256, "e" * 64)):
            with self.subTest(pins=pins):
                self.assertEqual(deliver(*pins)["status"], "FINAL_CARD_PIN_MISMATCH")
        upload.assert_not_called()
        send.assert_not_called()
        for _ in range(2):
            result = deliver(card.receipt_sha256, card.card_sha256)
            self.assertEqual(result["status"], "DELIVERY_ACCEPTED")
            self.assertEqual(result["message_id"], "message-id")
        upload.assert_called_once()
        send.assert_called_once_with(route, "library-file")

    def test_uncertain_delivery_is_not_retried_or_reuploaded(self):
        from unittest.mock import Mock
        from sportsedge.control_center_delivery import OwnerRoute, deliver_owner_card
        spec, claim, _ = self.fixture("NFL")
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        route = OwnerRoute("test-owner", "test-private-room")
        upload = Mock(return_value="library-file")
        send = Mock(side_effect=TimeoutError("provider outcome unknown"))
        for _ in range(2):
            result = deliver_owner_card(RunRegistry(self.root), spec.run_id, self.root,
                                        configured_owner=route, verified_private_context=route,
                                        upload=upload, send=send)
            self.assertEqual(result["status"], "DELIVERY_UNCERTAIN")
        upload.assert_called_once()
        send.assert_called_once()

    def test_card_changed_after_upload_is_never_dispatched(self):
        from unittest.mock import Mock
        from sportsedge.control_center_delivery import OwnerRoute, deliver_owner_card
        spec, claim, attempt = self.fixture("NFL")
        self.assertTrue(accept_attempt(self.registry, claim, self.root))
        def upload(_):
            p = attempt/"outputs"/PIPELINES["NFL"].card
            p.write_bytes(p.read_bytes()+b" ")
            return "library-file"
        route = OwnerRoute("test-owner", "test-private-room")
        send = Mock(return_value="message-id")
        self.assertEqual(deliver_owner_card(self.registry, spec.run_id, self.root,
                                           configured_owner=route, verified_private_context=route,
                                           upload=upload, send=send)["status"], "CARD_CHANGED_BEFORE_SEND")
        send.assert_not_called()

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
