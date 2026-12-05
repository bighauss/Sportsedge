"""Round-3 (2026-12-05) owner-approved PGA pin move to tournament_sim_v2.py: fail-closed regressions."""
import copy
import json
import unittest
from pathlib import Path

from verify_code_freezes import FreezeViolation, git_blob_digest
from verify_versioned_transition import (
    LEGACY, ROOT, TRANSITION, TRANSITION_2, TRANSITION_3, TRANSITIONS_3,
    apply_approved_transitions, checked_manifest, checked_round2, checked_round3, _check_round3,
)


class Round3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = LEGACY.read_bytes()
        cls.legacy = json.loads(raw)
        cls.round2 = checked_round2(checked_manifest(cls.legacy, json.loads(TRANSITION.read_text()), raw),
                                    json.loads(TRANSITION_2.read_text()))
        cls.t3 = json.loads(TRANSITION_3.read_text())

    def test_moves_pin_to_successor_and_leaves_everything_else(self):
        out = checked_round3(self.round2, self.t3)
        (sport, old_path, old, new_path, new, _), = TRANSITIONS_3
        self.assertEqual(out["sports"][sport]["sources"], {new_path: new})
        for s in ("CBB", "MLB", "NFL", "CFB"):
            self.assertEqual(out["sports"].get(s), self.round2["sports"].get(s))
        self.assertEqual(out["frozen_engine"], self.legacy["frozen_engine"])

    def test_frozen_predecessor_bytes_unchanged(self):
        (_, old_path, old, *_), = TRANSITIONS_3
        self.assertEqual(git_blob_digest((ROOT / old_path).read_bytes()), old)

    def test_successor_bytes_match_pin(self):
        (*_, new_path, new, _), = TRANSITIONS_3
        self.assertEqual(git_blob_digest((ROOT / new_path).read_bytes()), new)

    def test_rejects_tampered_record(self):
        for field, value in (("approved_stake_u", 1), ("official_counted", 1), ("owner_decision", "PRODUCTION"),
                             ("frozen_engine_v5_unchanged", False), ("owner_decision_record", ""),
                             ("prior_transition", "other.json")):
            with self.subTest(field=field):
                t = copy.deepcopy(self.t3); t[field] = value
                with self.assertRaisesRegex(FreezeViolation, "UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION_3"):
                    checked_round3(self.round2, t)
        t = copy.deepcopy(self.t3); t["candidates"][0]["approved_candidate_git_blob_sha1"] = "0" * 40
        with self.assertRaises(FreezeViolation):
            checked_round3(self.round2, t)

    def test_cannot_apply_twice_or_on_wrong_predecessor(self):
        once = checked_round3(self.round2, self.t3)
        with self.assertRaisesRegex(FreezeViolation, "ROUND2_PIN_INVALID_3"):
            checked_round3(once, self.t3)

    def test_report_view_is_idempotent(self):
        a = apply_approved_transitions(self.legacy)
        self.assertEqual(apply_approved_transitions(a), a)
        self.assertIn("models/pga/tournament_sim_v2.py", a["sports"]["PGA"]["sources"])

    def test_git_provenance(self):
        _check_round3(ROOT)


if __name__ == "__main__":
    unittest.main()
