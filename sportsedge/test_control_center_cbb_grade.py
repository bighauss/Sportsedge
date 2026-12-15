import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from models.cbb import cbb_run_it as _native_bootstrap
from models.cbb.test_cbbd_paper_ledger import LedgerBase, OBS, SEASON, TIP, T_LATER
from models.cbb.cbbd_paper_synthetic import provider_games
from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_cbb_grade import GameBinding, grade_cbb_replay
from sportsedge.control_center_nfl_grade import Evidence
from sportsedge.control_center_pipeline import IntakeError, _pack


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class CBBControlGrade(LedgerBase):
    def run_and_sources(self, home=80):
        card = self.make_card()
        spec = RunSpec("CBB","a"*40,"b"*64,"c"*64,"d"*64,card["freeze_utc"])
        reg = RunRegistry(self.dir)
        reg.submit("Run it CBB",[spec])
        c = reg.claim_next("gradefixture")
        reg.complete(c,"e"*64)
        dest = self.dir/spec.run_id/"1"/"outputs"
        dest.mkdir(parents=True,mode=0o700)
        b = _pack(card)
        (dest/"cbb_card.json").write_bytes(b)
        (dest/"cbb_card.json").chmod(0o600)
        original = _pack(provider_games([("9001",1,2,80,77)]))
        manifest = _pack(dict(format="CBBD_GAMES_CAPTURE_V1",provider="collegebasketballdata",
                              documented_endpoint="https://api.collegebasketballdata.com/games",
                              season=SEASON,local_observed_utc=OBS,source_sha256=sha(original),
                              source_bytes=len(original),returned_rows=1,credential_persisted=False))
        def side(k, ident, n):
            return dict(homeAway=k,team={"id":ident}, score=n,linescores=[{"value":40},{"value":n-40}])
        espn = _pack(dict(header=dict(id="401",competitions=[dict(date=TIP,
            status={"type":{"completed":True,"name":"STATUS_FINAL"}},
            competitors=[side("home","1001",home),side("away","1002",77)])])))
        return (reg,spec.run_id,original,manifest,Evidence(espn,sha(espn),OBS),
                {"sport":"CBB","artifacts":{"cbb_card.json":sha(b)}})

    def test_two_source_native_outcomes_and_idempotency(self):
        reg,rid,original,manifest,e,verified=self.run_and_sources()
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=verified):
            one=grade_cbb_replay(reg,rid,GameBinding("9001","401","1001","1002"),original,manifest,e,now=T_LATER)
            two=grade_cbb_replay(reg,rid,GameBinding("9001","401","1001","1002"),original,manifest,e,now=T_LATER)
        assert one==two
        assert one["status"]=="PAPER_REPLAY_GRADED" and one["official_counted"]==0
        assert sum(one["market_census"].values())==3
        assert len(one["market_grades"]) == 3
        assert len({g["market"] for g in one["market_grades"]}) == 3
        assert one["schema"] == 2 and len(one["adapter_sha256"]) == 64
        stored = json.loads((self.dir/"cbb-replay-grades"/(one["grade_id"]+".json")).read_text())
        assert stored["market_grades"] == one["market_grades"]
        assert len(list((self.dir/"cbb-replay-grades").glob("*.json")))==1

    def test_mismatched_scores_hold_and_wrong_espn_team_is_refused(self):
        reg,rid,original,manifest,e,verified=self.run_and_sources(home=81)
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=verified):
            r=grade_cbb_replay(reg,rid,GameBinding("9001","401","1001","1002"),original,manifest,e,now=T_LATER)
            assert r["status"]=="PAPER_REPLAY_FINAL_HELD" and not r["market_census"] and not r["market_grades"]
            with self.assertRaises(IntakeError):
                grade_cbb_replay(reg,rid,GameBinding("9001","401","1002","1001"),original,manifest,e,now=T_LATER)

    def test_overtime_requires_tied_regulation_even_when_final_scores_match(self):
        reg,rid,original,manifest,e,verified=self.run_and_sources()
        doc=json.loads(e.raw)
        home,away=doc["header"]["competitions"][0]["competitors"]
        # Final still 80–77, but these first two periods imply 75–73.
        home["linescores"]=[{"value":40},{"value":35},{"value":5}]
        away["linescores"]=[{"value":40},{"value":33},{"value":4}]
        raw=_pack(doc)
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=verified):
            with self.assertRaises(IntakeError):
                grade_cbb_replay(reg,rid,GameBinding("9001","401","1001","1002"),original,
                                 manifest,Evidence(raw,sha(raw),OBS),now=T_LATER)
        assert not list((self.dir/"cbb-replay-grades").glob("*.json"))

    def test_consistent_overtime_can_still_confirm_full_game_final(self):
        reg,rid,original,manifest,e,verified=self.run_and_sources()
        doc=json.loads(e.raw)
        home,away=doc["header"]["competitions"][0]["competitors"]
        home["linescores"]=[{"value":40},{"value":34},{"value":2},{"value":4}]
        away["linescores"]=[{"value":40},{"value":34},{"value":2},{"value":1}]
        raw=_pack(doc)
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=verified):
            result=grade_cbb_replay(reg,rid,GameBinding("9001","401","1001","1002"),original,
                                    manifest,Evidence(raw,sha(raw),OBS),now=T_LATER)
        assert result["status"]=="PAPER_REPLAY_GRADED"

    def test_same_final_bytes_with_new_capture_clock_cannot_mint_another_grade(self):
        reg,rid,original,manifest,e,verified=self.run_and_sources()
        binding=GameBinding("9001","401","1001","1002")
        recaptured=_pack({**json.loads(manifest),
                          "local_observed_utc":"2026-11-22T03:15:00.000000Z"})
        root=self.dir/"cbb-replay-grades"
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=verified):
            first=grade_cbb_replay(reg,rid,binding,original,manifest,e,now=T_LATER)
            receipt=root/(first["grade_id"]+".json")
            before=receipt.read_bytes()
            retry=grade_cbb_replay(reg,rid,binding,original,manifest,e,now=T_LATER)
            self.assertEqual(first,retry)
            with self.assertRaisesRegex(IntakeError,"REPLAY_GRADE_RECEIPT_DRIFT"):
                grade_cbb_replay(reg,rid,binding,original,recaptured,e,now=T_LATER)
        self.assertEqual(list(root.glob("*.json")),[receipt])
        self.assertEqual(receipt.read_bytes(),before)
        self.assertEqual(first["official_counted"],0)
