"""A transcribed DraftKings lane capture goes through the staged board converter inside the
dispatcher, so every agent that sends the same transcription runs the same board (SYNTHETIC:
made-up teams and prices; the runner's build() is stubbed)."""
import unittest

import sportsedge.runit.dispatch as D

D._on_path(D.ROOT / "models" / "cbb")
import cbb_run_it  # noqa: E402

LANE = """game,market,team,player,line,over_price,under_price,capture_time_ct
Synth Away @ Synth Home,Spread,,,-6.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Moneyline,,,,-250,+200,10:00 AM
Synth Away @ Synth Home,Total,,,140.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Team Total,Synth Home,,73.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Team Total,Synth Away,,67.5,-110,-110,10:00 AM
"""
LANE_DOC = {"lane_csv": LANE, "scan": "900001 Synth Away @ Synth Home 7:00 PM\n",
            "date": "2026-01-10", "keying": {"spread": "home", "moneyline": "home"}}
REST = {k: None for k in D.CBB_FIELDS if k not in ("board_rows", "now_utc")}
REST["now_utc"] = "2026-01-10T17:00:00Z"


class BoardLane(unittest.TestCase):
    def setUp(self):
        self.real, self.seen = cbb_run_it.build, []

        def fake(**kw):
            self.seen.append(kw["board_rows"])
            return {"rows": [], "card_sha256": "0" * 64, "official_counted": 0}, {}, {}
        cbb_run_it.build = fake

    def tearDown(self):
        cbb_run_it.build = self.real

    def test_same_transcription_gives_the_same_board(self):
        a = D._execute_cbb(dict(REST, board_lane=LANE_DOC))
        b = D._execute_cbb(dict(REST, board_lane=dict(LANE_DOC)))
        self.assertEqual(a["board_conversion"], b["board_conversion"])
        self.assertEqual(self.seen[0], self.seen[1])
        self.assertEqual({r["status"] for r in self.seen[0]}, {"PRICED"})
        self.assertEqual(a["board_conversion"]["rows"], 5)
        self.assertEqual(a["board_conversion"]["held_rows"], 0)
        self.assertEqual(a["hold"], "PAPER_NOT_CERTIFIED")

    def test_unverifiable_orientation_rides_in_as_held_rows(self):
        # moneyline missing and spread at pick'em: no decisive evidence, so SPREAD is held
        lane = LANE.replace("Spread,,,-6.5", "Spread,,,0").replace(
            "Synth Away @ Synth Home,Moneyline,,,,-250,+200,10:00 AM\n", "")
        got = D._execute_cbb(dict(REST, board_lane=dict(LANE_DOC, lane_csv=lane)))
        held = [r for r in self.seen[0] if r["status"] != "PRICED"]
        self.assertEqual(got["board_conversion"]["held_rows"], len(held))
        self.assertTrue(held)
        kept, _ = cbb_run_it.admit_converter_status(self.seen[0])
        self.assertNotIn("SPREAD", {r["market"] for r in kept})

    def test_converter_refusal_holds_by_name(self):
        got = D._execute_cbb(dict(REST, board_lane=dict(LANE_DOC, scan="")))
        self.assertEqual(got["hold"], "CBB_BOARD_CONVERTER_REFUSED")
        self.assertEqual(got["converter_exit"], 4)   # game absent from the scan: identity refusal
        self.assertEqual(self.seen, [])

    def test_undeclared_keying_holds(self):
        got = D._execute_cbb(dict(REST, board_lane=dict(LANE_DOC, keying={})))
        self.assertEqual(got["hold"], "CBB_BOARD_CONVERTER_REFUSED")
        self.assertEqual(self.seen, [])

    def test_lane_and_board_rows_together_are_ambiguous(self):
        got = D._execute_cbb(dict(REST, board_lane=LANE_DOC, board_rows=[]))
        self.assertEqual(got["hold"], "CBB_BOARD_AMBIGUOUS")

    def test_malformed_lane_document_holds(self):
        got = D._execute_cbb(dict(REST, board_lane={"lane_csv": 5}))
        self.assertEqual(got["hold"], "CBB_BOARD_LANE_INVALID")


    # Two independent transcriptions of one screenshot must give the same board before pricing.
    def test_second_transcription_that_agrees_prices_once(self):
        reordered = LANE.splitlines()
        second = "\n".join([reordered[0]] + list(reversed(reordered[1:]))) + "\n"
        got = D._execute_cbb(dict(REST, board_lane=LANE_DOC,
                                  board_lane_check=dict(LANE_DOC, lane_csv=second.replace("+200", "200"))))
        self.assertEqual(got["hold"], "PAPER_NOT_CERTIFIED")
        self.assertTrue(got["board_conversion"]["transcriptions_agree"])
        self.assertNotEqual(got["board_conversion"]["lane_sha256"], got["board_conversion"]["check_lane_sha256"])
        self.assertEqual(len(self.seen), 1)

    def test_second_transcription_that_disagrees_holds_without_pricing(self):
        other = dict(LANE_DOC, lane_csv=LANE.replace("140.5", "141.5"))
        got = D._execute_cbb(dict(REST, board_lane=LANE_DOC, board_lane_check=other))
        self.assertEqual(got["hold"], "CBB_TRANSCRIPTIONS_DISAGREE")
        self.assertEqual(self.seen, [])
        self.assertNotIn("141.5", repr(got))
        self.assertNotEqual(got["board_conversion"]["board_sha256"], got["board_conversion"]["check_board_sha256"])

    def test_second_transcription_that_refuses_holds(self):
        got = D._execute_cbb(dict(REST, board_lane=LANE_DOC, board_lane_check=dict(LANE_DOC, scan="")))
        self.assertEqual(got["hold"], "CBB_BOARD_CONVERTER_REFUSED")
        self.assertEqual(self.seen, [])

    def test_check_without_a_lane_is_ambiguous(self):
        got = D._execute_cbb(dict(REST, board_rows=[], board_lane_check=LANE_DOC))
        self.assertEqual(got["hold"], "CBB_BOARD_AMBIGUOUS")


if __name__ == "__main__":
    unittest.main()
