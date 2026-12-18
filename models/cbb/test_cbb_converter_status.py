"""Board converter v2.1 status contract inside the canonical CBB runner (SYNTHETIC fixtures).

A v2.1.1 board carries `status` on every row; only PRICED rows may be priced. A held
(HELD_ORIENTATION_UNVERIFIED), blank or unknown status must never reach full-game,
ladder or first-half pricing, and must stay in the intake census with a reason.
Boards without a status column (legacy) are unchanged."""
import tempfile, unittest
import cbb_run_it as R
from test_cbb_run_it import run, BOARD

FG = [dict(b) for b in BOARD[:3]]          # Synthetic 2 @ Synthetic 1: spread, total (fixture leaves total order unverified), ML


def with_status(rows, statuses):
    return [dict(b, status=s) for b, s in zip(rows, statuses)]


def priced(card, gid, market):
    row = next(r for r in card["rows"] if r["game_id"] == gid)
    return next(m for m in row["markets"] if m["market"] == market)["status"] == "PRICED_PAPER"


class ConverterStatus(unittest.TestCase):
    def build(self, board):
        with tempfile.TemporaryDirectory() as d:
            return run(d, board_rows=board)

    def test_legacy_board_without_status_is_unchanged(self):
        card, _, extra = self.build(FG)
        self.assertTrue(priced(card, "9001", "spread"))
        self.assertFalse(any("CONVERTER_HELD" in u[2] for u in extra["quotes_unmatched"]))

    def test_held_spread_is_never_priced_and_is_counted(self):
        board = with_status(FG, ["HELD_ORIENTATION_UNVERIFIED", "PRICED", "PRICED"])
        card, _, extra = self.build(board)
        self.assertFalse(priced(card, "9001", "spread"))
        self.assertTrue(priced(card, "9001", "moneyline"))   # PRICED rows still price
        held = [u for u in extra["quotes_unmatched"] if u[2].startswith("CONVERTER_HELD")]
        self.assertEqual([(u[1], u[2]) for u in held],
                         [("SPREAD", "CONVERTER_HELD: HELD_ORIENTATION_UNVERIFIED")])
        self.assertEqual(extra["board_rows"], 3)
        census = {(c["market"], c["state"]): c["rows"] for c in extra["board_coverage"]}
        self.assertEqual(census[("SPREAD", "CONVERTER_HELD")], 1)

    def test_blank_or_unknown_status_fails_closed(self):
        for bad in ("", "  ", "priced", "HELD_SOMETHING_NEW"):
            with self.subTest(status=bad):
                board = with_status(FG, [bad, "PRICED", "PRICED"])
                card, _, extra = self.build(board)
                self.assertFalse(priced(card, "9001", "spread"))
                self.assertTrue(any(u[1] == "SPREAD" and u[2].startswith("CONVERTER_HELD")
                                    for u in extra["quotes_unmatched"]))

    def test_held_rows_do_not_reach_screenshot_binding_or_1h(self):
        seen = []
        orig = R.bind_screenshot_events
        R.bind_screenshot_events = lambda rows: (seen.extend(rows), orig(rows))[1]
        try:
            h1 = dict(FG[0], period="1H", line="-1.5")
            board = with_status(FG + [h1], ["HELD_ORIENTATION_UNVERIFIED", "PRICED", "PRICED",
                                            "HELD_ORIENTATION_UNVERIFIED"])
            self.build(board)
        finally:
            R.bind_screenshot_events = orig
        self.assertTrue(seen)
        self.assertTrue(all(b["status"] == "PRICED" for b in seen))

    def test_split_helper(self):
        kept, held = R.admit_converter_status(with_status(FG, ["PRICED", "HELD_ORIENTATION_UNVERIFIED", None]))
        self.assertEqual([b["market"] for b in kept], ["SPREAD"])
        self.assertEqual([h[2] for h in held], ["CONVERTER_HELD: HELD_ORIENTATION_UNVERIFIED",
                                                "CONVERTER_HELD: BLANK_STATUS"])
        self.assertEqual(R.admit_converter_status(FG), (FG, []))


if __name__ == "__main__":
    unittest.main()
