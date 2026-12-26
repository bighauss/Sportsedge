"""CFB availability (manual injury/opt-out review file) through the Run it dispatcher.

The dispatcher previously never passed an availability file, so every CFB run stopped at
INJURY_INTAKE_MISSING. The file rides inside the hash-pinned inputs document and is checked
by the CFB lane's prospective loader and bowl review check (#790: load_manual_capture and
_prospective_postseason_review). Until those exist the run holds by name. SYNTHETIC; the runner's
run() is stubbed, the loader and review check are the real ones.
"""
import json
import sys
import unittest

import sportsedge.runit.dispatch as D

D._on_path(D.ROOT / "models" / "cfb")
import cfb_injury_intake  # noqa: E402
import cfb_run_it  # noqa: E402

HAS_790 = hasattr(cfb_injury_intake, "load_manual_capture") and hasattr(cfb_run_it, "_prospective_postseason_review")

GOOD = {"schema": "sportsedge-cfb-injuries-v1", "reviewed_utc": "2026-12-17T15:00:00Z",
        "teams_reviewed": ["Team A", "Team B"],
        "injuries": [{"team": "Team A", "player": "A Player", "position": "QB",
                      "status": "OUT", "starter": True, "source": "team release"}]}


def base(**extra):
    doc = {"intake": {"lines": []}, "cap": {"games": []}, "now_utc": "2026-12-17T16:00:00Z"}
    doc.update(extra)
    return doc


class CfbAvailability(unittest.TestCase):
    def setUp(self):
        self.runner = cfb_run_it
        self.real_now = D._service_now
        D._service_now = lambda: D._when("2026-12-17T16:05:00Z")
        self.real = cfb_run_it.run
        self.calls = []

        def fake(intake, cap, now, *a, **kw):
            self.calls.append((intake, kw))
            if "injuries" not in intake and kw.get("injury_file") is None and not kw.get("allow_no_injury_feed"):
                raise cfb_run_it.Fail("INJURY_INTAKE_MISSING")
            return None
        cfb_run_it.run = fake

    def tearDown(self):
        self.runner.run = self.real
        D._service_now = self.real_now

    def test_missing_availability_is_a_named_hold(self):
        got = D._execute_cfb(base())
        self.assertEqual(got["hold"], "CFB_AVAILABILITY_REQUIRED")
        self.assertEqual(self.calls, [])

    def test_holds_by_name_until_the_prospective_loader_exists(self):
        saved = cfb_injury_intake.__dict__.pop("load_manual_capture", None)
        try:
            got = D._execute_cfb(base(availability=GOOD))
        finally:
            if saved is not None:
                cfb_injury_intake.load_manual_capture = saved
        self.assertEqual(got["hold"], "CFB_AVAILABILITY_LOADER_UNAVAILABLE")
        self.assertEqual(self.calls, [])

    @unittest.skipUnless(HAS_790, "needs #790's prospective availability loader")
    def test_availability_document_reaches_the_runner(self):
        got = D._execute_cfb(base(availability=GOOD))
        self.assertEqual(got["hold"], "PAPER_NOT_CERTIFIED")
        (_intake, kw), = self.calls
        doc, label = kw["injury_file"]
        self.assertEqual(doc, GOOD)
        self.assertEqual(label, "dispatch:inputs.availability")
        self.assertIs(kw["allow_no_injury_feed"], False)
        self.assertEqual(got["availability"]["teams_reviewed"], 2)
        self.assertEqual(len(got["availability"]["sha256"]), 64)

    def test_inline_injuries_still_accepted(self):
        got = D._execute_cfb(base(intake={"lines": [], "injuries": []}))
        self.assertEqual(got["hold"], "PAPER_NOT_CERTIFIED")
        self.assertIsNone(self.calls[0][1].get("injury_file"))

    @unittest.skipUnless(HAS_790, "needs #790's prospective availability loader")
    def test_invalid_availability_fails_closed(self):
        bad = [dict(GOOD, schema="other"),
               dict(GOOD, reviewed_utc="yesterday"),
               # the four cases the CFB lane found reaching the runner (#687 7817125475)
               dict(GOOD, teams_reviewed=[], injuries=[]),
               dict(GOOD, reviewed_utc="2026-12-17T16:30:00Z"),      # after now_utc
               dict(GOOD, reviewed_utc="2026-12-17T15:00:00"),       # no offset
               dict(GOOD, teams_reviewed=["Team A", 7]),
               dict(GOOD, injuries=[{"team": "Team C", "player": "X", "status": "OUT"}]),
               dict(GOOD, injuries=[{"team": "Team A", "player": "X", "status": "MAYBE"}]),
               "not a document"]
        for b in bad:
            with self.subTest(doc=b):
                got = D._execute_cfb(base(availability=b))
                self.assertEqual(got["hold"], "CFB_AVAILABILITY_INVALID")
                self.assertTrue(got["availability_error"].startswith("INJURY_FILE_"))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
