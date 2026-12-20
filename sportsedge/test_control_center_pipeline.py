import csv
import hashlib
import os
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
                 "ledger_rows":1, "card_count":0, "experimental_card_count":0, "config":{"approved_stake_u":0,"experimental_card_weight":0.25}})
            write("outputs", "ledger.jsonl", pack({"approved_stake_u":0})+b"\n")
            put("experimental_card.json", {"status":"PAPER / 0u / NON_COUNTED","label":"EXPERIMENTAL_CBB_PARITY_UNVALIDATED",
                                           "weight":0.25,"plays":[],"withheld":[]})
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

    def nfl_selected_fixture(self):
        spec, claim, path = self.fixture("NFL")
        out = path/"outputs"
        row = {"game":"AWAY@HOME", "kind":"game", "market":"Moneyline",
               "selection":"HOME", "odds":100, "model_p":0.6, "market_p":0.5,
               "p_push":0.0, "status":"eligible", "policy_holds":[],
               "approved_stake_u":0, "card_ev":0.0}
        second = dict(row, market="Spread", selection="HOME -1.5")
        def experimental(r):
            return {**{k:v for k,v in r.items() if k!="card_ev"},
                    "experimental_ev":0.05, "experimental_label":"EXPERIMENTAL_CBB_PARITY_UNVALIDATED"}
        card = json.loads((out/"experimental_card.json").read_bytes())
        card["plays"] = [dict(experimental(row), experimental_rank=1)]
        card["withheld"] = [{"row":experimental(second), "reason":"STACK_CAP_CLUSTER"}]
        manifest = json.loads((out/"manifest.json").read_bytes())
        manifest.update(ledger_rows=2, experimental_card_count=1)
        (out/"ledger.jsonl").write_bytes(b"".join(pack(r)+b"\n" for r in (row,second)))
        (out/"manifest.json").write_bytes(pack(manifest))
        (out/"experimental_card.json").write_bytes(pack(card))
        return spec, claim, out, card, row, second, manifest

    def test_nfl_selected_and_withheld_rows_match_native_ledger(self):
        spec, claim, out, _, _, _, _ = self.nfl_selected_fixture()
        self.assertEqual(verify_attempt(spec,out.parent)["status"],"PAPER_0U_UNVERIFIED_SOURCE")
        self.assertTrue(accept_attempt(self.registry,claim,self.root))

    def test_nfl_same_counts_do_not_admit_forged_experimental_rows(self):
        spec, claim, out, card, _, _, _ = self.nfl_selected_fixture()
        for key,value in (("odds",5000), ("selection","AWAY"), ("game","OTHER@HOME"),
                          ("experimental_ev",2.0), ("experimental_rank",True),
                          ("experimental_label","VALIDATED"), ("model_p",0.99)):
            with self.subTest(key=key):
                changed = json.loads(pack(card))
                changed["plays"][0][key] = value
                (out/"experimental_card.json").write_bytes(pack(changed))
                with self.assertRaises(IntakeError):
                    verify_attempt(spec,out.parent)
        self.assertEqual(self.registry.get(spec.run_id)["state"],"CLAIMED")

    def test_nfl_withheld_row_and_weight_must_be_bound(self):
        spec, _, out, card, _, _, _ = self.nfl_selected_fixture()
        for mode in ("withheld_odds", "withheld_duplicate_play", "weight", "label"):
            with self.subTest(mode=mode):
                changed = json.loads(pack(card))
                if mode=="withheld_odds":
                    changed["withheld"][0]["row"]["odds"]=5000
                elif mode=="withheld_duplicate_play":
                    changed["withheld"][0]["row"] = {k:v for k,v in changed["plays"][0].items()
                                                      if k!="experimental_rank"}
                elif mode=="weight":
                    changed["weight"]=0.9
                else:
                    changed["label"]="VALIDATED"
                (out/"experimental_card.json").write_bytes(pack(changed))
                with self.assertRaises(IntakeError):
                    verify_attempt(spec,out.parent)

    def test_nfl_matching_but_held_or_ambiguous_row_is_refused(self):
        spec, _, out, card, row, second, manifest = self.nfl_selected_fixture()
        for mode in ("held", "contradicts", "duplicate"):
            with self.subTest(mode=mode):
                selected = dict(row)
                changed = json.loads(pack(card))
                count = 2
                if mode=="held":
                    selected["policy_holds"]=["GAP_HOLD"]
                    changed["plays"][0]["policy_holds"]=["GAP_HOLD"]
                elif mode=="contradicts":
                    selected["status"]="filtered_contradicts_projection"
                    changed["plays"][0]["status"]="filtered_contradicts_projection"
                rows = [selected,second]
                if mode=="duplicate":
                    rows.append(selected)
                    count=3
                (out/"ledger.jsonl").write_bytes(b"".join(pack(r)+b"\n" for r in rows))
                (out/"manifest.json").write_bytes(pack(dict(manifest,ledger_rows=count)))
                (out/"experimental_card.json").write_bytes(pack(changed))
                with self.assertRaises(IntakeError):
                    verify_attempt(spec,out.parent)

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
        rid,=self.registry.submit("run it NFL",[spec])
        claim=self.registry.claim_next("worker")
        parent=self.root/rid; parent.mkdir(mode=0o700)
        attempt=parent/str(claim.generation); attempt.mkdir(mode=0o700)
        stage.rename(attempt/"inputs")
        # Existing native create-only writer honors the private worker umask.
        before=os.umask(0o077)
        try:
            native.main(["--board",str(attempt/"inputs"/b.name),"--history",str(attempt/"inputs"/h.name),
                         "--asof-utc",spec.cutoff_utc,"--out",str(attempt/"outputs")])
        finally:
            os.umask(before)
        self.assertTrue(accept_attempt(self.registry,claim,self.root))
        receipt=read_accepted_receipt(self.registry,rid,self.root)
        self.assertEqual(len(receipt["artifacts"]),3)
        self.assertEqual(len((attempt/"outputs"/"ledger.jsonl").read_bytes().splitlines()),24)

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
