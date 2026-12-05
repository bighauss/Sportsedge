"""Round-4 (2026-12-05) owner-approved CBB re-pin at #630 display-only bytes: fail-closed regressions."""
import copy
import json
import unittest
from unittest import mock

import verify_versioned_transition as V
from verify_code_freezes import FreezeViolation


class Round4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = V.LEGACY.read_bytes()
        cls.legacy = json.loads(raw)
        r2 = V.checked_round2(V.checked_manifest(cls.legacy, json.loads(V.TRANSITION.read_text()), raw),
                              json.loads(V.TRANSITION_2.read_text()))
        cls.round3 = V.checked_round3(r2, json.loads(V.TRANSITION_3.read_text()))
        cls.t4 = json.loads(V.TRANSITION_4.read_text())

    def test_repins_cbb_only(self):
        out = V.checked_round4(self.round3, self.t4)
        (sport, path, old, new, *_), = V.TRANSITIONS_4
        self.assertEqual(out["sports"][sport]["sources"][path], new)
        for s in ("PGA", "MLB", "NFL", "CFB"):
            self.assertEqual(out["sports"].get(s), self.round3["sports"].get(s))
        self.assertEqual(out["frozen_engine"], self.legacy["frozen_engine"])

    def test_rejects_tampered_record(self):
        for field, value in (("approved_stake_u", 1), ("official_counted", 1), ("owner_decision", "PRODUCTION"),
                             ("frozen_engine_v5_unchanged", False), ("owner_decision_record", " "),
                             ("prior_transition", "code_identity_transitions_20261128.json")):
            with self.subTest(field=field):
                t = copy.deepcopy(self.t4); t[field] = value
                with self.assertRaisesRegex(FreezeViolation, "UNAUTHORIZED_OR_UNVERSIONED_CODE_TRANSITION_4"):
                    V.checked_round4(self.round3, t)
        t = copy.deepcopy(self.t4); t["candidates"][0]["unchanged_functions_required"] = []
        with self.assertRaises(FreezeViolation):
            V.checked_round4(self.round3, t)

    def test_cannot_skip_round3_or_apply_twice(self):
        once = V.checked_round4(self.round3, self.t4)
        with self.assertRaisesRegex(FreezeViolation, "ROUND3_PIN_INVALID_4"):
            V.checked_round4(once, self.t4)

    def test_git_provenance_and_pricing_function_unchanged(self):
        V._check_round4(V.ROOT)

    def test_pricing_function_change_is_refused(self):
        real = V._function_sources
        calls = []
        def fake(text):
            out = real(text); calls.append(1)
            if len(calls) == 1:  # introduced version: pretend project_game changed
                out["project_game"] = out["project_game"] + "\n# changed"
            return out
        with mock.patch.object(V, "_function_sources", side_effect=fake):
            with self.assertRaisesRegex(FreezeViolation, "PRICING_FUNCTION_CHANGED_4:CBB:project_game"):
                V._check_round4(V.ROOT)

    def test_full_run_green(self):
        r = V.run()
        self.assertEqual(r["status"], "VERSIONED_CODE_IDENTITY_ONLY_PAPER_0U")


if __name__ == "__main__":
    unittest.main()
