"""Repair regressions for #673 (PAPER / 0u / NON_COUNTED). Synthetic ESPN-shape fixtures.

1. Game binding must fail closed: a summary with no header.id cannot prove it is the
   selection's game, so settle_cbb_prop() refuses it instead of grading.
2. didNotPlay=True together with real stat values is contradictory evidence; it is refused
   (DNP_WITH_STATS), never silently settled VOID.
"""
import copy
import unittest

from sportsedge.grading.espn_cbb_box import espn_cbb_players, settle_cbb_prop
from sportsedge.grading.settlement import SettlementInputError
from sportsedge.grading.test_espn_cbb_team_resolver import EVENT, make_summary, sel


class GameBindingFailsClosed(unittest.TestCase):
    def test_summary_without_header_id_is_refused(self):
        for hid in (None, ""):
            s = make_summary()
            if hid is None:
                s.pop("header")
            else:
                s["header"]["id"] = hid
            with self.assertRaises(SettlementInputError) as cm:
                settle_cbb_prop(sel("pts", 14.5, "5243212"), EVENT, s)
            self.assertEqual(str(cm.exception), "SUMMARY_EVENT_ID_MISSING")

    def test_other_game_summary_still_refused(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle_cbb_prop(sel("pts", 14.5, "5243212"), EVENT, make_summary(hid="999"))
        self.assertEqual(str(cm.exception), "SUMMARY_EVENT_ID_MISMATCH")

    def test_bound_summary_still_grades(self):
        rec, _ = settle_cbb_prop(sel("pts", 14.5, "5243212"), EVENT, make_summary())
        self.assertEqual(rec.result, "W")


class DnpWithStatsRefused(unittest.TestCase):
    def _dnp_summary(self, stats):
        s = make_summary()
        rows = s["boxscore"]["players"][0]["statistics"][0]["athletes"]
        rows[1] = dict(copy.deepcopy(rows[1]), stats=stats)     # 5351304 is didNotPlay=True
        return s

    def test_dnp_with_real_stats_raises(self):
        stats = ["12", "4", "1-3", "0-1", "2-2", "1", "0", "0", "1", "0", "0", "1", "0"]
        with self.assertRaises(SettlementInputError) as cm:
            espn_cbb_players(self._dnp_summary(stats))
        self.assertEqual(str(cm.exception), "DNP_WITH_STATS")

    def test_dnp_with_blank_stats_is_still_void(self):
        p = espn_cbb_players(self._dnp_summary(["--"] * 13))
        self.assertIs(p["5351304"]["participated"], False)
        rec, _ = settle_cbb_prop(sel("pts", 0.5, "5351304"), EVENT, self._dnp_summary(["--"] * 13))
        self.assertEqual(rec.result, "VOID")


if __name__ == "__main__":
    unittest.main()
