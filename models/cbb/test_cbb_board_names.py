"""Names and signs as DraftKings prints them (SYNTHETIC prices; PAPER / 0u).

24 of 413 team spellings in the Nov 30 - Dec 22 2026 captures carry a poll rank ("5 Kansas") and 15 more use a
wording the runner did not know ("Miami FL", "NC Central"). Every price of those games was refused, and a ranked
owner exclusion ("4 Illinois") was not recognised as one.
"""
import copy, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import cbbd_paper_synthetic as S
import test_cbb_run_it as T
from test_cbb_screenshot_bindings import game


def one(away, home):
    return [{"game_id": "1", "_home": home, "_away": away, "tipoff_utc": S.TIP}]


def priced(board):
    with tempfile.TemporaryDirectory() as d:
        card, _, extra = T.run(d, board_rows=board, totals_order_verified=True)
    return {(m["market"], m["quote"]["line"], m["quote"]["price_a"]) for r in card["rows"] for m in r["markets"]
            if m["status"] == "PRICED_PAPER"} | {(l["kind"], l["line"]) for l in extra["ladders"]}


class Names(unittest.TestCase):
    def test_a_poll_rank_is_not_part_of_the_name(self):
        plain = priced(game(event_id="E1"))
        self.assertTrue(plain)
        for home, away in (("5 Synthetic 1", "Synthetic 2"), ("#12 Synthetic 1", "No. 25 Synthetic 2"), ("(3) Synthetic 1", "Synthetic 2")):
            with self.subTest(home=home):
                self.assertEqual(priced(game(home=home, away=away, event_id="E1")), plain)
        self.assertEqual(R.norm("Synthetic 1"), "synthetic1")           # only a leading rank goes

    def test_a_ranked_owner_exclusion_is_still_excluded(self):
        _, refused = R.apply_owner_price_scope(game(home="4 Illinois", away="Bravo"))
        self.assertEqual(len(refused), 5)

    def test_captured_draftkings_wording_finds_the_school(self):
        for board, school in (("Miami FL", "Miami"), ("16 Miami FL", "Miami"), ("NC Central", "North Carolina Central"),
                              ("Mississippi Valley", "Mississippi Valley State"), ("MD Eastern Shore", "Maryland Eastern Shore"),
                              ("LIU", "Long Island University"), ("Seattle", "Seattle U"), ("FIU", "Florida International"),
                              ("Central Connecticut State", "Central Connecticut"), ("Prairie View", "Prairie View A&M"),
                              ("Southern University", "Southern"), ("American", "American University"), ("Albany", "UAlbany"),
                              ("CSUN", "Cal State Northridge"), ("CSU Bakersfield", "Cal State Bakersfield"), ("7 St. Johns", "St. John's")):
            with self.subTest(board=board):
                g, why = R._match(one(school, "Bravo"), "Bravo", board)
                self.assertEqual((why, g and g["game_id"]), (None, "1"))

    def test_neighbours_with_similar_names_do_not_match(self):
        for board, school in (("Miami FL", "Miami (OH)"), ("Miami OH", "Miami"), ("USC", "South Carolina"), ("South Carolina", "USC"),
                              ("Michigan", "Michigan State"), ("Southern University", "Southern Miss"), ("Saint Mary's", "Mount St. Mary's"),
                              ("Kansas", "Arkansas"), ("NC Central", "North Carolina")):
            with self.subTest(board=board):
                self.assertIsNone(R._match(one(school, "Bravo"), "Bravo", board)[0])

    def test_a_typographic_minus_sign_is_a_minus_sign(self):
        plain = game(event_id="E1")
        typo = copy.deepcopy(plain)
        for b in typo:
            for k in ("line", "price_a", "price_b"):
                b[k] = b[k].replace("-", "\u2212")
        before = copy.deepcopy(typo)
        self.assertEqual(priced(typo), priced(plain))
        self.assertEqual(typo, before)


if __name__ == "__main__":
    unittest.main()
