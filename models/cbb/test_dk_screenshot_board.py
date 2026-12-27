"""Synthetic tests for the DK screenshot -> board converter (no real prices). PAPER / 0u."""
import unittest

from models.cbb.dk_screenshot_board import BoardConflict, build

D = "2026-12-19"


def game(away, home, t="11:00 AM", sp=("-6.5", "-106", "+6.5", "-114"), ml=("-279", "+226")):
    return dict(time_ct=t, away=away, home=home, sp=list(sp),
                tot=["O 150.5", "-110", "U 150.5", "-110"], ml=list(ml))


def look(away, home, tip="2026-12-19T17:00:00Z", neutral="False"):
    return dict(away_cbbd=away, home_cbbd=home, tip_utc=tip, neutral=neutral)


def by(rows, market, period="FG"):
    return [r for r in rows if r["market"] == market and r["period"] == period]


class T(unittest.TestCase):
    def test_same_orientation_binds_home_prices(self):
        rows, _ = build(D, [("FG", [game("Alpha", "Bravo")])], [], [look("Alpha", "Bravo")])
        sp, ml = by(rows, "SPREAD")[0], by(rows, "ML")[0]
        self.assertEqual((sp["home"], sp["line"], sp["price_a"], sp["price_b"]), ("Bravo", "+6.5", "-114", "-106"))
        self.assertEqual((ml["price_a"], ml["price_b"]), ("+226", "-279"))

    def test_neutral_swap_binds_by_team_identity(self):
        # DK lists Kansas @ Ohio State; CBBD lists Ohio State @ Kansas (neutral). Kansas is -6.5 either way.
        rows, audit = build(D, [("FG", [game("Kansas", "Ohio State")])], [],
                            [look("Ohio State", "Kansas", neutral="True")])
        sp, ml = by(rows, "SPREAD")[0], by(rows, "ML")[0]
        self.assertEqual((sp["home"], sp["line"], sp["price_a"], sp["price_b"]), ("Kansas", "-6.5", "-106", "-114"))
        self.assertEqual((ml["home"], ml["price_a"], ml["price_b"]), ("Kansas", "-279", "+226"))
        self.assertTrue(any("NEUTRAL_ORIENTATION_SWAP" in a[2] for a in audit))

    def test_swap_at_home_venue_withheld(self):
        rows, audit = build(D, [("FG", [game("Kansas", "Ohio State")])], [], [look("Ohio State", "Kansas")])
        self.assertEqual(rows, [])
        self.assertIn("HOME_AWAY_DESIGNATION_CONFLICT", audit[0][2])

    def test_tip_mismatch_withheld(self):
        rows, audit = build(D, [("FG", [game("Alpha", "Bravo", t="1:00 PM")])], [], [look("Alpha", "Bravo")])
        self.assertEqual(rows, [])
        self.assertTrue(audit[0][2].startswith("TIP_MISMATCH"))

    def test_owner_exclusion(self):
        rows, audit = build(D, [("FG", [game("Murray State", "Illinois State")])], [],
                            [look("Murray State", "Illinois State")])
        self.assertEqual(rows, [])
        self.assertEqual(audit[0][2], "OWNER_EXCLUSION")

    def test_indiana_state_is_not_excluded(self):
        rows, _ = build(D, [("FG", [game("Murray State", "Indiana State")])], [],
                        [look("Murray State", "Indiana State"), look("Tulsa", "Illinois State", "2026-12-19T18:00:00Z")])
        self.assertEqual({r["home"] for r in rows}, {"Indiana State"})

    def test_ambiguous_match_withheld(self):
        rows, audit = build(D, [("FG", [game("Alpha", "Bravo")])], [], [look("Alpha", "Bravo"), look("Alpha", "Bravo")])
        self.assertEqual(rows, [])
        self.assertTrue(audit[0][2].startswith("NO_UNIQUE_CBBD_MATCH"))

    def test_state_twin_is_a_different_school(self):
        # Feb 20 2027: both Dakota pairs tip together. If one game is missing from the schedule lookup, its
        # prices must not land on the other pair.
        rows, audit = build(D, [("FG", [game("South Dakota State", "North Dakota State")])], [],
                            [look("South Dakota", "North Dakota")])
        self.assertEqual(rows, [])
        self.assertTrue(audit[0][2].startswith("NO_UNIQUE_CBBD_MATCH"))
        # a short form with no twin still matches
        rows, _ = build(D, [("FG", [game("Alcorn", "Bravo")])], [], [look("Alcorn State", "Bravo")])
        self.assertEqual({r["away"] for r in rows}, {"Alcorn State"})

    def test_accented_school_name_matches(self):
        rows, _ = build(D, [("FG", [game("San Jose State", "Bravo")])], [], [look("San José State", "Bravo")])
        self.assertEqual({r["away"] for r in rows}, {"San José State"})

    def test_team_total_exact_only(self):
        # "Louisiana Tech" must not attach to a Louisiana game via substring.
        rows, audit = build(D, [("FG", [game("Marshall", "Louisiana")])],
                            [("FG", [dict(team="Louisiana Tech", over="70.5", op="-110", up="-110"),
                                     dict(team="Louisiana", over="72.5", op="-115", up="-105")])],
                            [look("Marshall", "Louisiana")])
        tt = by(rows, "TT_HOME")
        self.assertEqual([(r["home"], r["line"]) for r in tt], [("Louisiana", "72.5")])
        self.assertIn(("FG", "TT Louisiana Tech", "TT_NO_GAME(0)"), audit)

    def test_missing_ml_is_labeled(self):
        rows, audit = build(D, [("FG", [game("Alpha", "Bravo", ml=())])], [], [look("Alpha", "Bravo")])
        self.assertEqual(by(rows, "ML"), [])
        self.assertIn(("FG", "Alpha @ Bravo", "ML_NOT_POSTED"), audit)

    def test_conflicting_duplicate_refused(self):
        with self.assertRaises(BoardConflict):
            build(D, [("FG", [game("Alpha", "Bravo"), game("Alpha", "Bravo", sp=("-7.5", "-110", "+7.5", "-110"))])],
                  [], [look("Alpha", "Bravo")])

    def test_identical_inputs_identical_output(self):
        args = (D, [("FG", [game("Kansas", "Ohio State")])], [], [look("Ohio State", "Kansas", neutral="True")])
        self.assertEqual(build(*args), build(*args))

    def test_two_loose_name_matches_are_not_a_game(self):
        # The real game is missing from the lookup; another one tips at the same minute.
        for dk, cb in ((("Georgia", "Tennessee"), ("Georgia Southern", "Tennessee Tech")), (("Kansas", "Miami"), ("Arkansas", "Miami (OH)")),
                       (("South Dakota St.", "North Dakota St."), ("South Dakota", "North Dakota")),       # Feb 20 2027
                       (("Michigan St", "Bravo"), ("Michigan", "Bravo")), (("Miami OH", "Bravo"), ("Miami", "Bravo")),
                       (("Miami", "Bravo"), ("Miami (OH)", "Bravo")), (("Saint Mary's", "Bravo"), ("Mount St. Mary's", "Bravo")),
                       (("North Carolina…", "Bravo"), ("North Carolina", "Bravo"))):                       # shown cut off, so a longer name
            with self.subTest(dk=dk):
                rows, audit = build(D, [("FG", [game(*dk)])], [], [look(*cb)])
                self.assertEqual(rows, [])
                self.assertTrue(audit[0][2].startswith("NO_UNIQUE_CBBD_MATCH"))

    def test_real_short_forms_still_match(self):
        for dk, cb in ((("Michigan St.", "Iowa St"), ("Michigan State", "Iowa State")), (("Miami FL", "Bravo"), ("Miami", "Bravo")),
                       (("Miami OH", "Bravo"), ("Miami (OH)", "Bravo")), (("Prairie View", "Bravo"), ("Prairie View A&M", "Bravo")),
                       (("North Carolina A…", "Bravo"), ("North Carolina A&T", "Bravo")), (("#5 Kansas", "12 Bravo"), ("Kansas", "Bravo")),
                       (("Saint John's", "Bravo"), ("St. John's", "Bravo"))):
            with self.subTest(dk=dk):
                rows, _ = build(D, [("FG", [game(*dk)])], [], [look(*cb), look("Michigan", "Iowa")])
                self.assertEqual({(r["away"], r["home"]) for r in rows}, {cb})

    def test_a_cut_off_team_total_name_is_not_the_shorter_school(self):
        rows, audit = build(D, [("FG", [game("North Carolina", "Bravo")])],
                            [("FG", [dict(team="North Carolina…", over="70.5", op="-110", up="-110")])], [look("North Carolina", "Bravo")])
        self.assertEqual(by(rows, "TT_AWAY"), [])
        self.assertIn(("FG", "TT North Carolina…", "TT_NO_GAME(0)"), audit)

    def test_spread_sides_that_do_not_mirror_stop_the_build(self):
        for sp in (("-6.5", "-106", "+7.5", "-114"), ("-6.5", "-106", "-6.5", "-114")):
            with self.subTest(sp=sp), self.assertRaises(BoardConflict):
                build(D, [("FG", [game("Alpha", "Bravo", sp=sp)])], [], [look("Alpha", "Bravo")])
        rows, _ = build(D, [("FG", [game("Alpha", "Bravo", sp=("0", "-110", "0", "-110"))])], [], [look("Alpha", "Bravo")])
        self.assertEqual(by(rows, "SPREAD")[0]["line"], "+0")

    def test_a_market_not_posted_is_named_and_the_rest_kept(self):
        for k, market, code in (("sp", "SPREAD", "SPREAD_NOT_POSTED"), ("tot", "TOTAL", "TOTAL_NOT_POSTED")):
            with self.subTest(k=k):
                rows, audit = build(D, [("FG", [dict(game("Alpha", "Bravo"), **{k: []}), game("Kansas", "Ohio State")])], [],
                                    [look("Alpha", "Bravo"), look("Kansas", "Ohio State")])
                self.assertEqual(len(by(rows, market)), 1)
                self.assertEqual(len(rows), 5)
                self.assertIn(("FG", "Alpha @ Bravo", code), audit)


if __name__ == "__main__":
    unittest.main()
