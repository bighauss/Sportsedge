"""Hostile audit tests for bowl_forward_logger (2026-12-26). PAPER / 0u.

Each test targets a gap found when the logger was checked against
docs/research/CFB_BOWL_FORWARD_VALIDATION_DESIGN_20261223.md: late writes with a backdated
capture time, registration earlier than the design commit, whitespace duplicate identities,
forecasts with no side, settlement of pushes / overtime / 1H / cancelled games, and a Holm
family count that shrank to whichever families had data. Synthetic teams, probabilities and
receipts only: nothing here is a real quote or a validation result.
"""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bowl_forward_logger as BFL  # noqa: E402

SHA_A = "sha256:" + hashlib.sha256(b"synthetic-capture").hexdigest()
SHA_B = "sha256:" + hashlib.sha256(b"synthetic-final").hexdigest()
KO = "2026-12-26T20:00:00Z"
CAP = "2026-12-26T18:00:00Z"
NOW = "2026-12-26T18:05:00Z"
AFTER = "2026-12-27T06:00:00Z"


def pred(lp, **over):
    kw = dict(
        game_id="G1", family="BOWL_SPREAD", home_team="Home U", away_team="Away St",
        kickoff_utc=KO, captured_utc=CAP, registration_utc=BFL.REGISTRATION_UTC,
        p_model=0.55, p_market_novig=0.5, dk_odds=-110, source_receipt_sha256=SHA_A,
        source_url="owner-capture:synthetic", side="HOME", line=-3.5, now_utc=NOW,
    )
    kw.update(over)
    return BFL.record_prediction(lp, **kw)


def final(h, a, hls=None, als=None, status="FINAL"):
    f = {"status": status, "home_points": h, "away_points": a}
    if hls is not None:
        f["home_line_scores"], f["away_line_scores"] = hls, als
    return f


def settle(lp, game_id="G1", family="BOWL_SPREAD", fin=None, **over):
    kw = dict(game_id=game_id, family=family, final=fin, settled_utc="2026-12-27T01:00:00Z",
              final_receipt_sha256=SHA_B, second_source_confirmed=True, now_utc=AFTER)
    kw.update(over)
    return BFL.record_settlement(lp, **kw)


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.lp = Path(self._td.name) / "bowl.jsonl"

    def tearDown(self):
        self._td.cleanup()


class LateEntryTests(Tmp):
    def test_backdated_capture_written_after_kickoff_is_refused(self):
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LOGGED_AT_OR_AFTER_KICKOFF"):
            pred(self.lp, now_utc="2026-12-26T23:00:00Z")
        self.assertFalse(self.lp.exists())

    def test_default_wall_clock_refuses_a_game_already_kicked_off(self):
        # 2026-12-24 Frisco Bowl slot: after registration, before today's wall clock.
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LOGGED_AT_OR_AFTER_KICKOFF"):
            pred(self.lp, kickoff_utc="2026-12-24T02:00:00Z", captured_utc="2026-12-24T01:50:00Z", now_utc=None)

    def test_write_exactly_at_kickoff_refused_one_second_before_accepted(self):
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LOGGED_AT_OR_AFTER_KICKOFF"):
            pred(self.lp, now_utc=KO)
        e = pred(self.lp, captured_utc="2026-12-26T19:59:58Z", now_utc="2026-12-26T19:59:59Z")
        self.assertEqual(e["logged_utc"], "2026-12-26T19:59:59+00:00")

    def test_capture_stamped_after_the_write_is_refused(self):
        with self.assertRaisesRegex(BFL.ForwardValidationError, "CAPTURE_AFTER_LOG_TIME"):
            pred(self.lp, captured_utc="2026-12-26T19:00:00Z", now_utc=NOW)

    def test_offsets_are_compared_in_utc(self):
        # 14:00 CST == 20:00Z kickoff: a capture at 14:00-06:00 is at kickoff.
        with self.assertRaisesRegex(BFL.ForwardValidationError, "CAPTURE_AT_OR_AFTER_KICKOFF"):
            pred(self.lp, kickoff_utc="2026-12-26T14:00:00-06:00", captured_utc=KO)
        e = pred(self.lp, kickoff_utc="2026-12-26T14:00:00-06:00")
        self.assertEqual(e["kickoff_utc"], "2026-12-26T20:00:00+00:00")

    def test_registration_cannot_predate_design_commit(self):
        # Old behaviour: a caller-chosen early registration admitted a Dec 23 game.
        with self.assertRaisesRegex(BFL.ForwardValidationError, "REGISTRATION_BEFORE_DESIGN_COMMIT"):
            pred(self.lp, registration_utc="2026-12-20T00:00:00Z", kickoff_utc="2026-12-23T19:00:00Z",
                 captured_utc="2026-12-23T18:00:00Z", now_utc="2026-12-23T18:10:00Z")
        with self.assertRaisesRegex(BFL.ForwardValidationError, "GAME_BEFORE_PREREGISTRATION"):
            pred(self.lp, kickoff_utc="2026-12-24T01:30:00Z", captured_utc="2026-12-24T01:00:00Z",
                 now_utc="2026-12-24T01:10:00Z")


class IdentityAndSideTests(Tmp):
    def test_whitespace_duplicate_game_id_refused(self):
        pred(self.lp)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "DUPLICATE_PREDICTION"):
            pred(self.lp, game_id="  G1 ")

    def test_side_is_required_and_family_specific(self):
        with self.assertRaises(TypeError):
            BFL.record_prediction(self.lp, game_id="G1", family="BOWL_ML", home_team="H", away_team="A",
                                  kickoff_utc=KO, captured_utc=CAP, registration_utc=BFL.REGISTRATION_UTC,
                                  p_model=0.5, p_market_novig=0.5, dk_odds=-110,
                                  source_receipt_sha256=SHA_A, source_url="x", now_utc=NOW)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SIDE_INVALID"):
            pred(self.lp, side="OVER")
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SIDE_INVALID"):
            pred(self.lp, family="BOWL_TOTAL_FROZEN", side="HOME", line=55.5)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LINE_NOT_ALLOWED_FOR_ML"):
            pred(self.lp, family="BOWL_ML", line=-3.5)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LINE_REQUIRED"):
            pred(self.lp, line=None)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "TOTAL_LINE_NOT_POSITIVE"):
            pred(self.lp, family="BOWL_TOTAL_FROZEN", side="OVER", line=0)
        self.assertFalse(self.lp.exists())


class SettlementTests(Tmp):
    def grade(self, family, side, line, fin):
        return BFL.settle_outcome({"family": family, "side": side, "line": line}, fin)

    def test_spread_push_win_loss(self):
        self.assertEqual(self.grade("BOWL_SPREAD", "HOME", -7.0, final(28, 21)), "P")
        self.assertEqual(self.grade("BOWL_SPREAD", "AWAY", 7.0, final(28, 21)), "P")
        self.assertEqual(self.grade("BOWL_SPREAD", "AWAY", 3.5, final(24, 21)), "W")
        self.assertEqual(self.grade("BOWL_SPREAD", "HOME", -3.5, final(24, 21)), "L")

    def test_overtime_counts_for_full_game_but_not_1h(self):
        # 5 periods (one OT): 35-33 final, regulation 20-20.
        fin = final(35, 33, [0, 3, 14, 3, 15], [0, 14, 0, 6, 13])
        self.assertEqual(self.grade("BOWL_ML", "HOME", None, fin), "W")
        self.assertEqual(self.grade("BOWL_SPREAD", "HOME", -2.5, fin), "L")
        self.assertEqual(self.grade("BOWL_TOTAL_FROZEN", "OVER", 67.5, fin), "W")
        # 1H = Q1+Q2 only: home 3, away 14.
        self.assertEqual(self.grade("BOWL_1H", "AWAY", -10.5, fin), "W")
        self.assertEqual(self.grade("BOWL_1H", "UNDER", 17.0, fin), "P")
        self.assertEqual(self.grade("BOWL_1H", "OVER", 16.5, fin), "W")

    def test_total_push(self):
        self.assertEqual(self.grade("BOWL_TOTAL_C431A", "UNDER", 49.0, final(28, 21)), "P")

    def test_bad_finals_fail_closed(self):
        with self.assertRaisesRegex(BFL.ForwardValidationError, "FINAL_TIE_INVALID_FOR_ML"):
            self.grade("BOWL_ML", "HOME", None, final(21, 21))
        for status in ("POSTPONED", "IN_PROGRESS", "SCHEDULED", ""):
            with self.assertRaisesRegex(BFL.ForwardValidationError, "NOT_FINAL"):
                self.grade("BOWL_SPREAD", "HOME", -3.5, final(0, 0, status=status))
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LINESCORE_POINTS_MISMATCH"):
            self.grade("BOWL_SPREAD", "HOME", -3.5, final(28, 21, [7, 7, 7, 0], [7, 7, 7, 0]))
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SCORE_INVALID"):
            self.grade("BOWL_SPREAD", "HOME", -3.5, final(True, 21))
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SCORE_INVALID"):
            self.grade("BOWL_SPREAD", "HOME", -3.5, final(-1, 21))
        with self.assertRaisesRegex(BFL.ForwardValidationError, "LINESCORES_REQUIRED_FOR_1H"):
            self.grade("BOWL_1H", "OVER", 24.5, final(28, 21))

    def test_cancelled_game_is_void_and_excluded(self):
        pred(self.lp)
        e = settle(self.lp, fin={"status": "Cancelled"}, settled_utc="2026-12-26T19:00:00Z")
        self.assertEqual(e["outcome"], "VOID")
        fam = BFL.evaluate_chronological(self.lp)["families"]["BOWL_SPREAD"]
        self.assertEqual((fam["n_decided"], fam["n_void"]), (0, 1))

    def test_record_settlement_stores_scores_and_refuses_future_or_pre_kickoff(self):
        pred(self.lp)
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SETTLED_IN_FUTURE"):
            settle(self.lp, fin=final(28, 21), now_utc="2026-12-27T00:30:00Z")
        with self.assertRaisesRegex(BFL.ForwardValidationError, "SETTLED_BEFORE_KICKOFF"):
            settle(self.lp, fin=final(28, 21), settled_utc="2026-12-26T19:00:00Z")
        with self.assertRaisesRegex(BFL.ForwardValidationError, "PREDICTION_NOT_FOUND"):
            settle(self.lp, game_id="G2", fin=final(28, 21))
        e = settle(self.lp, game_id=" G1", fin=final(28, 21))
        self.assertEqual((e["outcome"], e["settlement_method"], e["final"]["home_points"]), ("W", "SCORES", 28))
        with self.assertRaisesRegex(BFL.ForwardValidationError, "DUPLICATE_OUTCOME"):
            settle(self.lp, fin=final(28, 21))
        raw = self.lp.read_text(encoding="utf-8").replace('"home_points": 28', '"home_points": 20')
        self.lp.write_text(raw, encoding="utf-8")
        with self.assertRaisesRegex(BFL.ForwardValidationError, "ENTRY_HASH_MISMATCH"):
            BFL.load_and_verify(self.lp)


class EvaluationTests(Tmp):
    def _fill(self, family, n, p_model, wins, side="HOME", line=-3.5):
        for i in range(n):
            gid = f"{family}-{i}"
            pred(self.lp, game_id=gid, family=family, side=side, line=line, p_model=p_model, p_market_novig=0.5)
            h, a = (30, 20) if i < wins else (20, 30)
            settle(self.lp, game_id=gid, family=family, fin=final(h, a))

    def test_holm_uses_all_four_primary_families_even_when_only_one_has_data(self):
        self._fill("BOWL_SPREAD", 6, 0.6, 5)
        fam = BFL.evaluate_chronological(self.lp, min_n=35)["families"]["BOWL_SPREAD"]
        self.assertEqual(fam["p_value_holm"], round(min(1.0, 4 * fam["p_value_raw"]), 6))

    def test_shadow_family_is_reported_but_not_in_holm(self):
        self._fill("BOWL_TOTAL_C431A", 3, 0.6, 2, side="OVER", line=40.5)
        fam = BFL.evaluate_chronological(self.lp)["families"]["BOWL_TOTAL_C431A"]
        self.assertNotIn("p_value_holm", fam)
        self.assertEqual(fam["holm_note"], "SHADOW_NOT_IN_HOLM_FAMILY_SET")

    def test_kill_gate_when_powered_and_worse_than_market(self):
        self._fill("BOWL_SPREAD", 4, 0.7, 1)
        ev = BFL.evaluate_chronological(self.lp, min_n=4)
        fam = ev["families"]["BOWL_SPREAD"]
        self.assertEqual(fam["status"], "KILL_GATE")
        self.assertIn("DELTA_BRIER_POSITIVE", fam["kill_gate_flags"])
        self.assertGreater(fam["delta_logloss"], 0)
        self.assertEqual((ev["mode"], ev["stake_u"]), ("PAPER", 0))


if __name__ == "__main__":
    unittest.main()
