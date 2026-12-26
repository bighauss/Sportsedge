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


if __name__ == "__main__":
    unittest.main()
