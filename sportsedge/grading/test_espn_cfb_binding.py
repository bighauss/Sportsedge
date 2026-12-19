"""Repair regressions for #674 (PAPER / 0u / NON_COUNTED). Synthetic ESPN-shape fixtures.

The CFB adapter had no game binding: any summary's players could grade any selection.
settle_cfb_prop() binds the summary to the selection's event and fails closed when the
summary cannot prove which game it is (no header.id) or names another game.
"""
import unittest

from sportsedge.grading.espn_cfb_box import settle_cfb_prop
from sportsedge.grading.settlement import SettlementInputError
from sportsedge.grading.test_settlement_espn_cfb import (EVENT, PASS_K, QB, grp, sel,
                                                          summary)


def bound(hid="401"):
    s = summary(grp("passing", PASS_K, QB))
    if hid is not None:
        s["header"] = {"id": hid}
    return s


class CfbGameBinding(unittest.TestCase):
    def test_bound_summary_grades(self):
        self.assertEqual(settle_cfb_prop(sel("pass_yds", 280.5), EVENT, bound()).result, "W")

    def test_missing_header_id_refused(self):
        for hid in (None, ""):
            with self.assertRaises(SettlementInputError) as cm:
                settle_cfb_prop(sel("pass_yds", 280.5), EVENT, bound(hid))
            self.assertEqual(str(cm.exception), "SUMMARY_EVENT_ID_MISSING")

    def test_other_game_refused(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle_cfb_prop(sel("pass_yds", 280.5), EVENT, bound("999"))
        self.assertEqual(str(cm.exception), "SUMMARY_EVENT_ID_MISMATCH")


if __name__ == "__main__":
    unittest.main()


class CfbDnpSameRowStats(unittest.TestCase):
    def test_dnp_row_with_its_own_stats_refused(self):
        from sportsedge.grading.espn_cfb_box import espn_cfb_players
        from sportsedge.grading.test_settlement_espn_cfb import RUSH_K, ath
        with self.assertRaises(SettlementInputError) as cm:
            espn_cfb_players(summary(grp("rushing", RUSH_K, ath("9", ["4", "31", "7.8", "0", "12"], dnp=True))))
        self.assertEqual(str(cm.exception), "DNP_WITH_STATS")

    def test_dnp_row_with_blank_stats_is_void_input(self):
        from sportsedge.grading.espn_cfb_box import espn_cfb_players
        from sportsedge.grading.test_settlement_espn_cfb import RUSH_K, ath
        p = espn_cfb_players(summary(grp("rushing", RUSH_K, ath("9", ["--"] * 5, dnp=True))))
        self.assertIs(p["9"]["participated"], False)
