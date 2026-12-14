from unittest.mock import patch

from sportsedge.control_center_cbb_grade import grade_cbb_replay_pinned
from sportsedge.control_center_pipeline import IntakeError, _pack
from sportsedge.test_control_center_cbb_grade import CBBControlGrade as _Base, T_LATER, TIP, sha


class PinnedCrosswalk(_Base):
    def _pin(self, reg, rid, **changes):
        root = reg.path.parent/"cbb-crosswalks"
        root.mkdir(mode=0o700,exist_ok=True)
        binding = dict(cbbd_game_id="9001",cbbd_home_id="1",cbbd_away_id="2",
                       espn_event_id="401",espn_home_id="1001",espn_away_id="1002",
                       tipoff_utc=TIP,reviewed_utc="2026-11-21T18:00:00Z")
        binding.update(changes)
        raw = _pack(dict(schema=1,run_id=rid,run_receipt_sha256=reg.get(rid)["artifact_sha256"],
                         reviewed_binding=binding))
        p = root/(rid+".json")
        p.write_bytes(raw)
        p.chmod(0o600)
        return sha(raw)

    def test_pinned_cbb_crosswalk_matches_card_and_records_proof(self):
        reg,rid,original,manifest,e,r=self.run_and_sources()
        pin=self._pin(reg,rid)
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=r):
            out=grade_cbb_replay_pinned(reg,rid,pin,original,manifest,e,now=T_LATER)
        assert out["official_counted"]==0 and out["crosswalk_sha256"]==pin

    def test_late_review_wrong_card_teams_and_unpinned_bytes_block(self):
        reg,rid,original,manifest,e,r=self.run_and_sources()
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=r):
            for updates,wrong in [({"reviewed_utc":TIP},False),({"cbbd_home_id":"2"},False),({},True)]:
                pin=self._pin(reg,rid,**updates)
                with self.assertRaises(IntakeError):
                    grade_cbb_replay_pinned(reg,rid,"f"*64 if wrong else pin,
                                            original,manifest,e,now=T_LATER)
        assert not (reg.path.parent/"cbb-replay-grades").exists()


    def test_per_game_crosswalk_filename_and_binding(self):
        reg,rid,original,manifest,e,r=self.run_and_sources()
        pin=self._pin(reg,rid)
        folder=reg.path.parent/"cbb-crosswalks"
        (folder/(rid+".json")).rename(folder/(rid+"-9001.json"))
        with patch("sportsedge.control_center_cbb_grade.read_accepted_receipt",return_value=r):
            out=grade_cbb_replay_pinned(reg,rid,pin,original,manifest,e,now=T_LATER,game_id="9001")
            assert out["crosswalk_sha256"]==pin
            (folder/(rid+"-9002.json")).write_bytes((folder/(rid+"-9001.json")).read_bytes())
            (folder/(rid+"-9002.json")).chmod(0o600)
            for gid in ("9002","../9001"):
                with self.assertRaises(IntakeError):
                    grade_cbb_replay_pinned(reg,rid,pin,original,manifest,e,now=T_LATER,game_id=gid)
