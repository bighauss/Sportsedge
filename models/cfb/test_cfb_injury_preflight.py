"""A bad operator injury file must not spend CFBD quota."""
import contextlib
import datetime as dt
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cfb_run_it as runner
import cfb_injury_intake as injury


START = dt.datetime(2026, 12, 17, 18, 0, tzinfo=dt.timezone.utc)      # six hours after the files' review time


class InjuryPreflight(unittest.TestCase):
    def setUp(self):
        clock = patch.object(runner, "_service_start_utc", return_value=START)
        clock.start()
        self.addCleanup(clock.stop)

    def test_invalid_bowl_injury_inputs_hold_before_cfbd(self):
        template = {
            "schema": injury.SCHEMA, "reviewed_utc": "2026-12-17T12:00:00+00:00",
            "teams_reviewed": ["A"], "injuries": [],
        }
        invalid_nested = (
            ("non-string-team", dict(template, teams_reviewed=["A", 42])),
            ("non-string-player", dict(template, injuries=[
                dict(team="A", player=["synthetic"], status="OUT"),
            ])),
            ("date-only", dict(template, reviewed_utc="2026-12-17")),
            ("no-timezone", dict(template, reviewed_utc="2026-12-17T12:00:00")),
        )
        for label, contents in (
            ("missing", None),
            ("json", b"{"),
            ("non-object", b"[]"),
            ("non-object-row", json.dumps({
                "schema": injury.SCHEMA, "reviewed_utc": "2026-12-17T12:00:00+00:00",
                "teams_reviewed": ["A"], "injuries": [42],
            }).encode()),
        ) + tuple((label, json.dumps(doc).encode()) for label, doc in invalid_nested):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                intake_file = root / "intake.json"
                intake_file.write_text('{"lines": []}')
                injury_file = root / "availability.json"
                if contents is not None:
                    injury_file.write_bytes(contents)
                messages = io.StringIO()
                with patch.dict(os.environ, {"CFBD_API_KEY": "synthetic"}), \
                     patch.object(runner, "capture_cfbd", side_effect=runner.Fail("CAPTURE_CALLED")) as provider, \
                     contextlib.redirect_stderr(messages):
                    result = runner.main([str(intake_file), "--season", "2026",
                                          "--include-postseason", "--injuries", str(injury_file),
                                          "--private-dir", str(root / "private"),
                                          "--out", str(root / "out")])
                self.assertEqual(result, 2)
                provider.assert_not_called()
                self.assertIn("BLOCKED INJURY_FILE_", messages.getvalue())
                self.assertNotIn(str(root), messages.getvalue())
                self.assertFalse((root / "out").exists())
                self.assertFalse((root / "private").exists())

    def test_valid_bowl_file_reaches_cfbd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            intake_file = root / "intake.json"
            intake_file.write_text('{"lines": []}')
            injury_file = root / "availability.json"
            injury_file.write_text(json.dumps({
                "schema": injury.SCHEMA, "reviewed_utc": "2026-12-17T12:00:00+00:00",
                "teams_reviewed": ["A", "B"], "injuries": [],
            }))
            with patch.dict(os.environ, {"CFBD_API_KEY": "synthetic"}), \
                 patch.object(runner, "capture_cfbd", side_effect=runner.Fail("CAPTURE_CALLED")) as provider, \
                 contextlib.redirect_stderr(io.StringIO()):
                result = runner.main([str(intake_file), "--season", "2026",
                                      "--include-postseason", "--injuries", str(injury_file),
                                      "--private-dir", str(root / "private")])
            self.assertEqual(result, 2)
            provider.assert_called_once_with(2026, "synthetic", include_postseason=True)

    def test_capture_receipt_uses_original_validated_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            intake_file = root / "intake.json"
            intake_file.write_text('{"lines": []}')
            injury_file = root / "availability.json"
            expected = json.dumps({
                "schema": injury.SCHEMA, "reviewed_utc": "2026-12-17T12:00:00+00:00",
                "teams_reviewed": ["A", "B"], "injuries": [],
            }).encode()
            injury_file.write_bytes(expected)

            def capture(*args, **kwargs):
                injury_file.write_bytes(b'not the originally validated input')
                return {}, {}, []

            ctx = dict(prop_coverage=[], aggregate_vintage_unverified=False,
                       input_vintage_unverified=False)
            private = root / "private"
            output = root / "out"
            with patch.dict(os.environ, {"CFBD_API_KEY": "synthetic"}), \
                 patch.object(runner, "capture_cfbd", side_effect=capture), \
                 patch.object(runner, "run", return_value=([], [], [], ctx)) as project, \
                 patch.object(runner, "to_doc", return_value={}), \
                 patch.object(runner, "render", return_value=""), \
                 contextlib.redirect_stdout(io.StringIO()):
                result = runner.main([str(intake_file), "--season", "2026",
                                      "--include-postseason", "--injuries", str(injury_file),
                                      "--private-dir", str(private), "--out", str(output)])
            self.assertEqual(result, 0)
            self.assertEqual(project.call_args.kwargs["injury_file"][0], json.loads(expected))
            self.assertEqual((private / "manual_injuries.json").read_bytes(), expected)
            receipt, = [r for r in json.loads((output / "receipts.json").read_bytes())
                        if r["source"] == "manual_injuries"]
            self.assertEqual(receipt["sha256"], runner.sha256(expected))


class ProspectivePostseasonReview(unittest.TestCase):
    """Live bowl intake needs a real, already-completed availability review."""

    def _run(self, doc, *, postseason=True, now=None, service_start=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            intake_file = root / "intake.json"
            intake_file.write_text('{"lines": []}')
            injury_file = root / "availability.json"
            injury_file.write_text(json.dumps(doc))
            argv = [str(intake_file), "--season", "2026", "--injuries", str(injury_file),
                    "--private-dir", str(root / "private"), "--out", str(root / "out")]
            if postseason:
                argv.append("--include-postseason")
            if now:
                argv += ["--now", now]
            messages = io.StringIO()
            clock = patch.object(runner, "_service_start_utc",
                                 return_value=service_start) if service_start else contextlib.nullcontext()
            with patch.dict(os.environ, {"CFBD_API_KEY": "synthetic"}), \
                 patch.object(runner, "capture_cfbd", side_effect=runner.Fail("CAPTURE_CALLED")) as provider, \
                 clock, contextlib.redirect_stderr(messages):
                result = runner.main(argv)
            return result, provider, messages.getvalue(), (root / "private").exists()

    def _doc(self, reviewed, teams=("A", "B")):
        return {"schema": injury.SCHEMA, "reviewed_utc": reviewed,
                "teams_reviewed": list(teams), "injuries": []}

    START = START

    def test_holds_before_cfbd(self):
        cases = (
            ("zero-teams", self._doc("2026-12-17T12:00:00+00:00", teams=()), None,
             "INJURY_FILE_TEAMS_REVIEWED_EMPTY"),
            ("review-after-start", self._doc("2026-12-17T18:00:01+00:00"), None,
             "INJURY_FILE_REVIEWED_AFTER_RUN_START"),
            ("now-override-cannot-move-start", self._doc("2026-12-17T19:00:00+00:00"),
             "2026-12-17T20:00:00+00:00", "INJURY_FILE_REVIEWED_AFTER_RUN_START"),
        )
        for label, doc, now, code in cases:
            with self.subTest(label=label):
                result, provider, err, private = self._run(doc, now=now, service_start=self.START)
                self.assertEqual(result, 2)
                provider.assert_not_called()
                self.assertIn(code, err)
                self.assertFalse(private)

    def test_current_and_exact_boundary_reviews_reach_cfbd(self):
        for label, reviewed in (("earlier", "2026-12-17T12:00:00+00:00"),
                                ("exact-start", "2026-12-17T18:00:00+00:00"),
                                ("other-offset", "2026-12-17T11:59:00-06:00")):
            with self.subTest(label=label):
                result, provider, err, _ = self._run(self._doc(reviewed), service_start=self.START)
                self.assertEqual(result, 2)
                provider.assert_called_once()
                self.assertIn("CAPTURE_CALLED", err)

    def test_regular_season_behavior_unchanged(self):
        for label, doc in (("zero-teams", self._doc("2026-12-17T12:00:00+00:00", teams=())),
                           ("future-review", self._doc("2026-12-17T23:00:00+00:00"))):
            with self.subTest(label=label):
                result, provider, err, _ = self._run(doc, postseason=False, service_start=self.START)
                self.assertEqual(result, 2)
                provider.assert_called_once()
