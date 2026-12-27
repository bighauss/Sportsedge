"""NFL player-prop grader: a rung is graded only when nflverse weekly stats and the ESPN box score agree. PAPER/0u."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runit_prop_grade as P   # noqa: E402

KICK, CAP = "2026-12-13T18:00:00Z", "2026-12-14T03:00:00Z"
HEAD = "player_id,player_display_name,team,season,week,game_id,passing_yards,passing_tds,rushing_yards,receptions,receiving_yards\n"


def nflverse(*rows):
    return (HEAD + "".join(",".join(map(str, r)) + "\n" for r in rows)).encode()


def summary(players, final=True):
    def side(name, ident, ab):
        return dict(homeAway=name, team={"id": ident, "abbreviation": ab}, score=21 if name == "home" else 10,
                    linescores=[{"value": v} for v in ((7, 7, 0, 7) if name == "home" else (0, 3, 7, 0))])
    cats = {}
    for name, pid, team, cat, labels, stats in players:
        cats.setdefault((team, cat, tuple(labels)), []).append(
            {"athlete": {"id": pid, "displayName": name}, "stats": stats})
    groups = {}
    for (team, cat, labels), ath in cats.items():
        groups.setdefault(team, []).append({"name": cat, "labels": list(labels), "athletes": ath})
    st = {"completed": final, "name": "STATUS_FINAL" if final else "STATUS_SCHEDULED"}
    return json.dumps({"header": {"id": "403", "competitions": [dict(id="403", date=KICK, status={"type": st},
                       competitors=[side("home", "8", "DET"), side("away", "10", "TEN")])]},
                       "boxscore": {"players": [{"team": {"id": t}, "statistics": g} for t, g in groups.items()]}}).encode()


GAME = {"event_id": "403", "home_id": "8", "away_id": "10", "kickoff_utc": KICK, "nflverse_game_id": "2026_14_TEN_DET"}
NV = nflverse(("p1", "Jared Goff", "DET", 2026, 14, "2026_14_TEN_DET", 290, 2, 3, 0, 0),
              ("p2", "Amon-Ra St. Brown", "DET", 2026, 14, "2026_14_TEN_DET", 0, 0, 0, 7, 88),
              ("p3", "Jahmyr Gibbs", "DET", 2026, 14, "2026_14_TEN_DET", 0, 0, 71, 3, 20))
ESPN = summary([("Jared Goff", "11", "8", "passing", ["C/ATT", "YDS", "TD"], ["22/30", "290", "2"]),
                ("Jared Goff", "11", "8", "rushing", ["ATT", "YDS", "TD"], ["2", "3", "0"]),
                ("Amon-Ra St. Brown", "12", "8", "receiving", ["REC", "YDS", "TD"], ["7", "88", "1"]),
                ("Jahmyr Gibbs", "13", "8", "rushing", ["ATT", "YDS", "TD"], ["15", "71", "1"]),
                ("Jahmyr Gibbs", "13", "8", "receiving", ["REC", "YDS", "TD"], ["3", "20", "0"])])


def prop(sel, market, odds=-110):
    return {"game": "TEN@DET", "kind": "prop", "market": market, "selection": sel, "odds": odds}


class PropGrade(unittest.TestCase):
    def go(self, rows, nv=NV, espn=ESPN, nv_cap=CAP):
        return P.grade(rows, {"TEN@DET": GAME}, nv, nv_cap, {"403": (espn, CAP)})

    def test_both_sources_agree_win_and_loss(self):
        got = self.go([prop("Jared Goff 290+ Pass Yds", "Pass Yds"), prop("Jared Goff 3+ Pass TDs", "Pass TDs"),
                       prop("Amon-Ra St. Brown 7+ Receptions", "Receptions"),
                       prop("Jahmyr Gibbs 91+ Rush+Rec Yds", "Rush+Rec Yds"),
                       prop("Amon-Ra St. Brown 89+ Rec Yds", "Rec Yds")])
        self.assertEqual(got, ["W", "L", "W", "W", "L"])

    def test_half_point_rungs_settle_and_other_fractions_do_not_parse(self):
        got = self.go([prop(f"Amon-Ra St. Brown {k}+ Rec Yds", "Rec Yds") for k in ("87.5", "88", "88.5", "88.25")])
        self.assertEqual(got, ["W", "W", "L", "SELECTION_UNPARSEABLE"])

    def test_category_absent_for_a_listed_player_is_zero(self):
        self.assertEqual(self.go([prop("Amon-Ra St. Brown 1+ Rush Yds", "Rush Yds")]), ["L"])

    def test_disagreement_missing_and_ambiguity_hold(self):
        nv = NV.replace(b",88\n", b",90\n")
        self.assertEqual(self.go([prop("Amon-Ra St. Brown 89+ Rec Yds", "Rec Yds")], nv=nv),
                         ["SECOND_SOURCE_STAT_MISMATCH"])
        self.assertEqual(self.go([prop("Nobody Here 10+ Rec Yds", "Rec Yds")]), ["PLAYER_NOT_IN_NFLVERSE"])
        nv2 = NV + b"p9,Jared Goff,DET,2026,14,2026_14_TEN_DET,1,0,0,0,0\n"
        self.assertEqual(self.go([prop("Jared Goff 290+ Pass Yds", "Pass Yds")], nv=nv2), ["PLAYER_NAME_AMBIGUOUS"])
        nv3 = NV + b"p4,Sam LaPorta,DET,2026,14,2026_14_TEN_DET,0,0,0,4,40\n"
        self.assertEqual(self.go([prop("Sam LaPorta 30+ Rec Yds", "Rec Yds")], nv=nv3), ["PLAYER_NOT_IN_ESPN_BOX"])

    def test_timing_and_finality_fail_closed(self):
        self.assertEqual(self.go([prop("Jared Goff 290+ Pass Yds", "Pass Yds")], nv_cap="2026-12-13T17:00:00Z"),
                         ["NFLVERSE_CAPTURED_BEFORE_KICKOFF"])
        self.assertEqual(self.go([prop("Jared Goff 290+ Pass Yds", "Pass Yds")], espn=summary([], final=False)),
                         ["ESPN_FINAL_REJECTED:FINAL_STATUS_NOT_CONFIRMED"])

    def test_times_compare_as_instants_not_strings(self):
        g = dict(GAME, kickoff_utc="2026-12-13T18:00Z")          # ESPN's own format, no seconds
        espn = ESPN.replace(b'"date": "2026-12-13T18:00:00Z"', b'"date": "2026-12-13T18:00Z"')
        got = P.grade([prop("Jared Goff 290+ Pass Yds", "Pass Yds")], {"TEN@DET": g}, NV,
                      "2026-12-13T18:00:30Z", {"403": (espn, CAP)})
        self.assertEqual(got, ["W"])

    def test_unparseable_selection_and_unknown_game(self):
        self.assertEqual(self.go([prop("Jared Goff Pass Yds", "Pass Yds"), dict(prop("X 1+ Rec Yds", "Rec Yds"), game="A@B")]),
                         ["SELECTION_UNPARSEABLE", "GAME_NOT_IN_PLAN"])


if __name__ == "__main__":
    unittest.main()
