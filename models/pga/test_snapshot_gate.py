import hashlib
import json
import unittest
from snapshot_gate import validate_snapshot

SG={"sg_ott":0.1,"sg_app":0.2,"sg_arg":0.0,"sg_putt":0.1}
RAW=json.dumps({"players":[{"dg_id":x,**SG} for x in ("a","b")]}).encode()
def field():
    return [{"player_id":x,"identity_verified":True,"sg_ott":0.1,"sg_app":0.2,
             "sg_arg":0.0,"sg_putt":0.1,"round_sd":2.8} for x in ("a","b")]
def snap(**kwargs):
    x=dict(provider="SYNTHETIC",event_id="synthetic-tournament",
           captured_utc="2026-11-15T12:00:00Z",event_start_utc="2026-11-16T12:00:00Z",
           source_sha256=hashlib.sha256(RAW).hexdigest(),players=field())
    x.update(kwargs)
    return x

class TestSnapshot(unittest.TestCase):
    def test_valid_evidence_not_model_validation(self):
        r=validate_snapshot(snap(),RAW,provider_verified=True)
        self.assertEqual(r["status"],"PREGAME_EVIDENCE_ONLY_UNCALIBRATED")
        self.assertEqual(r["betting_status"],"PAPER_0U")
    def test_default_blocks_provider(self):
        self.assertIn("PROVIDER_NOT_VERIFIED",validate_snapshot(snap(),RAW)["reasons"])
    def test_hash_mismatch(self):
        self.assertIn("SOURCE_HASH_MISMATCH",validate_snapshot(snap(),b"tampered",provider_verified=True)["reasons"])
    def test_post_start(self):
        self.assertIn("POST_START_CAPTURE",validate_snapshot(snap(captured_utc="2026-11-17T12:00:00Z"),RAW,provider_verified=True)["reasons"])
    def test_duplicate_ids(self):
        p=field();p[1]["player_id"]="a"
        self.assertIn("DUPLICATE_PLAYER",validate_snapshot(snap(players=p),RAW,provider_verified=True)["reasons"])
    def test_unverified_ids(self):
        p=field();p[1]["identity_verified"]=False
        self.assertIn("PLAYER_ID_NOT_VERIFIED",validate_snapshot(snap(players=p),RAW,provider_verified=True)["reasons"])
    def test_nonfinite_sg(self):
        p=field();p[0]["sg_ott"]=float("nan")
        self.assertIn("INVALID_SG_OTT",validate_snapshot(snap(players=p),RAW,provider_verified=True)["reasons"])
    def test_missing_source_bytes(self):
        self.assertIn("SOURCE_BYTES_REQUIRED",validate_snapshot(snap(),None,provider_verified=True)["reasons"])

    def test_provider_flag_must_be_true_not_truthy(self):
        """Regression: provider_verified="False" opened the gate."""
        for flag in ("False","no",1):
            self.assertIn("PROVIDER_NOT_VERIFIED",validate_snapshot(snap(),RAW,provider_verified=flag)["reasons"])

    def _with_source(self,doc,**kw):
        raw=doc if isinstance(doc,bytes) else json.dumps(doc).encode()
        return validate_snapshot(snap(source_sha256=hashlib.sha256(raw).hexdigest(),**kw),raw,provider_verified=True)
    def test_stats_must_be_in_the_source_bytes(self):
        """Regression: source bytes {} with a matching hash vouched for any invented strokes-gained numbers."""
        for doc in ({},[],b"not json",{"players":[{"dg_id":"a",**SG}]},{"players":[{"dg_id":x} for x in "ab"]},
                    {"players":[{"dg_id":"a",**SG},{"dg_id":"b",**SG,"sg_app":1.2}]},
                    {"players":[{"dg_id":"a",**SG},{"dg_id":"b",**SG},{"dg_id":"b",**SG,"sg_ott":True}]},
                    {"players":[{"dg_id":x,**SG,"round_sd":3.1} for x in "ab"]}):
            r=self._with_source(doc)
            self.assertEqual((r["status"],r["reasons"]),("BLOCKED",["STATS_NOT_IN_SOURCE"]),doc)
    def test_source_layout_and_number_ids_are_accepted(self):
        p=field();p[0]["player_id"],p[1]["player_id"]="11","12"
        r=self._with_source([{"rows":[{"player_id":i,**SG,"round_sd":2.8} for i in (11,12)]}],players=p)
        self.assertEqual(r["status"],"PREGAME_EVIDENCE_ONLY_UNCALIBRATED")
        self.assertEqual(r["not_in_source"],[])
        self.assertEqual(validate_snapshot(snap(),RAW,provider_verified=True)["not_in_source"],["round_sd"])
    def test_huge_integer_is_refused_not_a_crash(self):
        p=field();p[0]["sg_ott"]=10**400
        self.assertIn("INVALID_SG_OTT",validate_snapshot(snap(players=p),RAW,provider_verified=True)["reasons"])

if __name__=="__main__":
    unittest.main()
