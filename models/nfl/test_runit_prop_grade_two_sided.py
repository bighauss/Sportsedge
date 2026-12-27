"""Two-sided (Over/Under at a line) NFL prop grader for P2S-1 / U1 forward rows. PAPER/0u.

Same two-source rule as the k+ rung grader: graded only when nflverse weekly stats and the ESPN box agree.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runit_prop_grade as P   # noqa: E402
from test_runit_prop_grade import CAP, GAME, summary   # noqa: E402

KICK = GAME["kickoff_utc"]
HEAD = ("player_id,player_display_name,team,season,week,game_id,completions,attempts,passing_yards,passing_tds,"
        "passing_interceptions,carries,rushing_yards,rushing_tds,receptions,receiving_yards,receiving_tds\n")
NV = (HEAD +
      "p1,Jared Goff,DET,2026,14,2026_14_TEN_DET,22,30,290,2,1,2,3,0,0,0,0\n"
      "p2,Amon-Ra St. Brown,DET,2026,14,2026_14_TEN_DET,0,0,0,0,0,0,0,0,7,88,1\n"
      "p3,Jahmyr Gibbs,DET,2026,14,2026_14_TEN_DET,0,0,0,0,0,15,71,1,3,20,0\n").encode()
ESPN = summary([("Jared Goff", "11", "8", "passing", ["C/ATT", "YDS", "TD", "INT"], ["22/30", "290", "2", "1"]),
                ("Jared Goff", "11", "8", "rushing", ["ATT", "YDS", "TD"], ["2", "3", "0"]),
                ("Amon-Ra St. Brown", "12", "8", "receiving", ["REC", "YDS", "TD"], ["7", "88", "1"]),
                ("Jahmyr Gibbs", "13", "8", "rushing", ["ATT", "YDS", "TD"], ["15", "71", "1"]),
                ("Jahmyr Gibbs", "13", "8", "receiving", ["REC", "YDS", "TD"], ["3", "20", "0"])])


def row(player, market, line, game="TEN@DET"):
    return {"player": player, "game": game, "market": market, "line": line}


class TwoSided(unittest.TestCase):
    def go(self, rows, nv=NV, espn=ESPN, nv_cap=CAP):
        return P.grade_two_sided(rows, {"TEN@DET": GAME}, nv, nv_cap, {"403": (espn, CAP)})

    def test_over_under_on_half_lines_across_families(self):
        got = self.go([row("Jared Goff", "Pass Yds", "289.5"), row("Jared Goff", "Passing Attempts", "30.5"),
                       row("Jared Goff", "Pass Completions", "21.5"), row("Jared Goff", "Interceptions", "0.5"),
                       row("Jared Goff", "Pass+Rush Yds", "292.5"), row("Jahmyr Gibbs", "Rush Attempts", "15.5"),
                       row("Jahmyr Gibbs", "Rush TDs", "0.5"), row("Amon-Ra St. Brown", "Rec TDs", "0.5"),
                       row("Jahmyr Gibbs", "Rush+Rec Yds", "90.5"), row("Amon-Ra St. Brown", "Receptions", "7.5")])
        self.assertEqual(got, ["OVER", "UNDER", "OVER", "OVER", "OVER", "UNDER", "OVER", "OVER", "OVER", "UNDER"])

    def test_negative_quarter_and_bool_lines_are_not_a_single_side(self):
        # Before the fix these settled OVER: Over -0.5 and a quarter line are
        # not posted whole/half props, and float(True) is 1.0.
        bad = [row("Jared Goff", "Pass Yds", line) for line in
               (-0.5, "-0.5", 2.25, "2.25", True, False, "1e2", "289.25")]
        self.assertEqual(self.go(bad), ["BAD_LINE"] * len(bad))
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "289.5"),
                                  row("Jared Goff", "Pass Yds", "+290.0")]),
                         ["OVER", "PUSH"])
        self.assertEqual(self.go([row("Amon-Ra St. Brown", "Rec Yds", "88"), row("Amon-Ra St. Brown", "Receptions", 7),
                                  row("Jared Goff", "Pass Yds", "290.0")]), ["PUSH", "PUSH", "PUSH"])

    def test_category_absent_for_listed_player_is_zero(self):
        self.assertEqual(self.go([row("Amon-Ra St. Brown", "Rush Yds", "0.5")]), ["UNDER"])

    def test_bad_lines_and_unknown_or_ungraded_markets_held_by_name(self):
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "nan"), row("Jared Goff", "Pass Yds", ""),
                                  row("Jared Goff", "Pass Yds", "inf"), row("Jared Goff", "Pass Yds", "1e400")]),
                         ["BAD_LINE"] * 4)
        self.assertEqual(self.go([row("Jared Goff", "Fantasy Points", "20.5")]), ["UNKNOWN_MARKET"])
        # DK anytime/2+ TD also settles on return and fumble-recovery TDs; no second source confirms those here.
        self.assertEqual(self.go([row("Jahmyr Gibbs", "Anytime TD", "0.5"), row("Jahmyr Gibbs", "2+ TDs", "1.5"),
                                  row("Jahmyr Gibbs", "Longest Rush", "15.5")]),
                         ["NO_GRADER:anytime_td", "NO_GRADER:td_2plus", "NO_GRADER:longest_rush"])

    def test_player_with_snaps_and_no_stat_line_settles_as_zero(self):
        """nflverse and ESPN list no row for a player who played and recorded nothing. Holding him drops only
        losing Overs. With a snap file (third source) he grades 0; without it, or without snaps, he stays held."""
        snaps = ("game_id,player,team,offense_snaps,defense_snaps,st_snaps\n"
                 "2026_14_TEN_DET,Quiet Receiver Jr.,DET,31,0,2\n2026_14_TEN_DET,Kick Cover,DET,0,0,9\n"
                 "2026_14_TEN_DET,Two Names,DET,5,0,0\n2026_14_TEN_DET,Two Names,TEN,7,0,0\n").encode()
        rows = [row("Quiet Receiver", "Receptions", "1.5"), row("Quiet Receiver", "Pass Yds", "0.5"), row("Kick Cover", "Rec Yds", "0.5"),
                row("Two Names", "Rec Yds", "0.5"), row("Nobody Here", "Rec Yds", "10.5"), row("Amon-Ra St. Brown", "Rec Yds", "80.5")]
        games = {"TEN@DET": GAME}
        got = P.grade_two_sided(rows, games, NV, CAP, {"403": (ESPN, CAP)}, snaps=snaps)
        held = "PLAYER_NOT_IN_NFLVERSE"
        self.assertEqual(got, ["UNDER", "UNDER", held, held, held, "OVER"])
        self.assertEqual(self.go(rows[:1]), [held])
        rung = {"game": "TEN@DET", "kind": "prop", "market": "Receptions", "selection": "Quiet Receiver 2+ Receptions"}
        self.assertEqual(P.grade([rung], games, NV, CAP, {"403": (ESPN, CAP)}, snaps=snaps), ["L"])
        # ESPN lists him: the sources disagree, so he is held even with snaps
        espn = summary([("Quiet Receiver", "19", "8", "receiving", ["REC", "YDS", "TD"], ["2", "9", "0"])])
        self.assertEqual(P.grade_two_sided(rows[:1], games, NV, CAP, {"403": (espn, CAP)}, snaps=snaps), [held])

    def test_two_source_rule_holds(self):
        nv = NV.replace(b",7,88,1\n", b",7,90,1\n")
        self.assertEqual(self.go([row("Amon-Ra St. Brown", "Rec Yds", "88.5")], nv=nv), ["SECOND_SOURCE_STAT_MISMATCH"])
        self.assertEqual(self.go([row("Nobody Here", "Rec Yds", "10.5")]), ["PLAYER_NOT_IN_NFLVERSE"])
        nv2 = NV + b"p9,Jared Goff,DET,2026,14,2026_14_TEN_DET,1,1,1,0,0,0,0,0,0,0,0\n"
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "289.5")], nv=nv2), ["PLAYER_NAME_AMBIGUOUS"])
        nv3 = NV + b"p4,Sam LaPorta,DET,2026,14,2026_14_TEN_DET,0,0,0,0,0,0,0,0,4,40,0\n"
        self.assertEqual(self.go([row("Sam LaPorta", "Rec Yds", "30.5")], nv=nv3), ["PLAYER_NOT_IN_ESPN_BOX"])
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "289.5", game="A@B")]), ["GAME_NOT_IN_PLAN"])

    def test_fractional_nflverse_stat_cannot_masquerade_as_agreement(self):
        rung = {"game": "TEN@DET", "kind": "prop", "market": "Pass Yds",
                "selection": "Jared Goff 290+ Pass Yds"}
        for value in (b"290.9", b"290.00000000000000001"):
            with self.subTest(value=value):
                nv = NV.replace(b",290,2,", b"," + value + b",2,")
                self.assertEqual(self.go([row("Jared Goff", "Pass Yds", 290)], nv=nv),
                                 ["NFLVERSE_STAT_MISSING"])
                self.assertEqual(P.grade([rung], {"TEN@DET": GAME}, nv, CAP, {"403": (ESPN, CAP)}),
                                 ["NFLVERSE_STAT_MISSING"])
        nv = NV.replace(b",290,2,", b",290.0,2,")
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", 290)], nv=nv), ["PUSH"])

    def test_missing_nflverse_column_holds_not_zero(self):
        nv = NV.replace(b",passing_interceptions,", b",other_col,")
        self.assertEqual(self.go([row("Jared Goff", "Interceptions", "0.5")], nv=nv), ["NFLVERSE_STAT_MISSING"])

    def test_legacy_interceptions_column_name_accepted(self):
        nv = NV.replace(b",passing_interceptions,", b",interceptions,")
        self.assertEqual(self.go([row("Jared Goff", "Interceptions", "0.5")], nv=nv), ["OVER"])

    def test_timing_and_finality_fail_closed(self):
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "289.5")], nv_cap="2026-12-13T17:00:00Z"),
                         ["NFLVERSE_CAPTURED_BEFORE_KICKOFF"])
        self.assertEqual(self.go([row("Jared Goff", "Pass Yds", "289.5")], espn=summary([], final=False)),
                         ["ESPN_FINAL_REJECTED:FINAL_STATUS_NOT_CONFIRMED"])

    def test_k_plus_rung_grader_unchanged(self):
        r = {"game": "TEN@DET", "kind": "prop", "market": "Pass Yds", "selection": "Jared Goff 290+ Pass Yds"}
        self.assertEqual(P.grade([r], {"TEN@DET": GAME}, NV, CAP, {"403": (ESPN, CAP)}), ["W"])


if __name__ == "__main__":
    unittest.main()
