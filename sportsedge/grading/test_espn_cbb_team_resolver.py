"""Team-label resolver for the CBB prop grader (#57 grader gap on #673; PAPER / 0u / NON_COUNTED).

Real-shape fixtures: the team objects are copied from the live ESPN summary for event 401906786
(UGA @ DUKE, 2026-12-08) fetched 2026-12-09 (id, location, abbreviation, displayName,
shortDisplayName only; the header competitor objects really carry shortDisplayName=None).
Fixtures marked SYNTHETIC are invented to exercise ambiguity and are not real ESPN data."""
import copy
import unittest

from sportsedge.grading.espn_cbb_box import (TEAM_UNRESOLVED_CODES, espn_cbb_players,
                                             espn_game_teams, resolve_espn_team, settle_cbb_prop)
from sportsedge.grading.settlement import SettlementInputError, settle

REAL_KEYS = ["minutes", "points", "fieldGoalsMade-fieldGoalsAttempted",
             "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
             "freeThrowsMade-freeThrowsAttempted", "rebounds", "assists", "turnovers",
             "steals", "blocks", "offensiveRebounds", "defensiveRebounds", "fouls"]

UGA = {"id": "61", "location": "Georgia", "abbreviation": "UGA",
       "displayName": "Georgia Bulldogs", "shortDisplayName": "Georgia"}
DUKE = {"id": "150", "location": "Duke", "abbreviation": "DUKE",
        "displayName": "Duke Blue Devils", "shortDisplayName": "Duke"}
UGA_H = dict(UGA, shortDisplayName=None)      # header.competitors shape (real)
DUKE_H = dict(DUKE, shortDisplayName=None)

ROWS_UGA = [{"athlete": {"id": "5243212"}, "didNotPlay": False, "active": True,
             "stats": ["27", "15", "5-16", "2-8", "3-6", "5", "1", "4", "2", "0", "1", "4", "2"]},
            {"athlete": {"id": "5351304"}, "didNotPlay": True, "active": False, "stats": []}]
ROWS_DUKE = [{"athlete": {"id": "5287474"}, "didNotPlay": False, "active": True,
              "stats": ["33", "10", "3-8", "0-5", "4-8", "10", "2", "2", "0", "1", "3", "7", "3"]}]


def make_summary(t1=UGA, t2=DUKE, h1=UGA_H, h2=DUKE_H, rows1=ROWS_UGA, rows2=ROWS_DUKE, hid="401906786"):
    s = {"boxscore": {
        "players": [{"team": dict(t1), "statistics": [{"keys": REAL_KEYS, "athletes": copy.deepcopy(rows1)}]},
                    {"team": dict(t2), "statistics": [{"keys": REAL_KEYS, "athletes": copy.deepcopy(rows2)}]}],
        "teams": [{"team": dict(t1)}, {"team": dict(t2)}]}}
    if hid is not None:
        s["header"] = {"id": hid, "competitions": [{"competitors": [{"id": h2["id"], "team": dict(h2)},
                                                                    {"id": h1["id"], "team": dict(h1)}]}]}
    return s


SUMMARY = make_summary()
EVENT = {"sport": "CBB", "event_id": "401906786", "status": "final", "home_score": 74, "away_score": 63}


def sel(market, line, pid, side="over", **kw):
    s = {"sport": "CBB", "event_id": "401906786", "market": market, "player_id": pid,
         "side": side, "line": line, "price": -115}
    s.update(kw)
    return s


class RealShapeResolution(unittest.TestCase):
    def test_game_teams_from_real_shape(self):
        teams, why = espn_game_teams(SUMMARY)
        self.assertIsNone(why)
        self.assertEqual(teams["61"]["shortDisplayName"], "Georgia")   # header None does not erase it
        self.assertEqual(sorted(teams), ["150", "61"])

    def test_every_label_form_resolves_to_the_espn_id(self):
        cases = {"UGA": ("61", ["abbreviation"]), "uga": ("61", ["abbreviation"]),
                 " Georgia  ": ("61", ["location", "shortDisplayName"]),
                 "Georgia Bulldogs": ("61", ["displayName"]), "61": ("61", ["id"]),
                 "DUKE": ("150", ["abbreviation", "location", "shortDisplayName"]), "Duke": ("150", ["abbreviation", "location", "shortDisplayName"]),
                 "Duke Blue Devils": ("150", ["displayName"]), "150": ("150", ["id"])}
        for label, (tid, fields) in cases.items():
            got, info = resolve_espn_team(SUMMARY, label)
            self.assertEqual(got, tid, label)
            self.assertEqual(info["matched"], fields, label)

    def test_label_keyed_prop_grades_like_id_keyed(self):
        p = espn_cbb_players(SUMMARY)
        for label in ("UGA", "Georgia", "Georgia Bulldogs", "61"):
            rec, info = settle_cbb_prop(sel("pts", 14.5, "5243212", team=label), EVENT, SUMMARY)
            ref = settle(sel("pts", 14.5, "5243212", team="61"), EVENT, p)
            self.assertEqual((rec.result, rec.profit_units, rec.graded_value),
                             (ref.result, ref.profit_units, ref.graded_value))
            self.assertEqual(rec.result, "W")
            self.assertEqual(info["team_id"], "61")
        rec, _ = settle_cbb_prop(sel("tpm", 0.5, "5287474", team="DUKE"), EVENT, SUMMARY)
        self.assertEqual(rec.result, "L")           # real 0-5 threes is a real zero
        rec, _ = settle_cbb_prop(sel("pra", 21.5, "5287474", team="Duke"), EVENT, SUMMARY)
        self.assertEqual(rec.result, "W")

    def test_dnp_with_label_still_voids(self):
        rec, _ = settle_cbb_prop(sel("pts", 0.5, "5351304", team="UGA"), EVENT, SUMMARY)
        self.assertEqual((rec.result, rec.reason), ("VOID", "PLAYER_DID_NOT_PARTICIPATE"))

    def test_record_keeps_the_original_selection_and_hash(self):
        s = sel("pts", 14.5, "5243212", team="UGA")
        before = copy.deepcopy(s)
        rec, info = settle_cbb_prop(s, EVENT, SUMMARY)
        self.assertEqual(s, before)                                   # input not mutated
        self.assertEqual(rec.selection["team"], "UGA")                # as submitted
        self.assertEqual(info, {"input": "UGA", "team_id": "61", "matched": ["abbreviation"]})
        again, _ = settle_cbb_prop(s, EVENT, SUMMARY)
        self.assertEqual(rec.selection_sha256, again.selection_sha256)
        self.assertEqual(rec.official_counted, 0)
        self.assertEqual(rec.state, "PAPER_0U_NON_COUNTED")

    def test_direct_settle_contract_unchanged(self):
        with self.assertRaises(SettlementInputError):
            settle(sel("pts", 14.5, "5243212", team="UGA"), EVENT, espn_cbb_players(SUMMARY))

    def test_no_team_field_passes_through_as_before(self):
        rec, info = settle_cbb_prop(sel("pts", 14.5, "5243212"), EVENT, SUMMARY)
        self.assertEqual(rec.result, "W")
        self.assertIsNone(info["team_id"])


class NeverGuess(unittest.TestCase):
    def assertUngraded(self, label, code, summary=SUMMARY):
        # player would WIN if graded: 15 pts vs line 14.5
        rec, info = settle_cbb_prop(sel("pts", 14.5, "5243212", team=label), EVENT, summary)
        self.assertEqual(rec.result, "UNGRADED", label)
        self.assertEqual(rec.reason, "TEAM_UNRESOLVED:" + code, label)
        self.assertEqual(rec.profit_units, 0.0)
        self.assertIsNone(rec.graded_value)
        self.assertEqual(info["reason"], code)
        self.assertIn(code, TEAM_UNRESOLVED_CODES)
        return rec, info

    def test_no_match_cases(self):
        for label in ("Georgia Tech", "Bulldogs", "UG", "Georgi", "Duke Blue", "Georgia Bulldog",
                      "G-eorgia", "GEO", "Blue Devils", "Dukes"):
            self.assertUngraded(label, "TEAM_LABEL_NO_MATCH")

    def test_missing_label(self):
        for label in ("", "   ", 61, ["UGA"]):
            self.assertUngraded(label, "TEAM_LABEL_MISSING")

    def test_numeric_id_not_in_this_game(self):
        self.assertUngraded("99", "TEAM_ID_NOT_IN_GAME")
        self.assertUngraded("2250", "TEAM_ID_NOT_IN_GAME")

    def test_label_of_a_team_from_another_game_does_not_resolve(self):
        # SYNTHETIC other-game summary: the label "UGA" is not in it, so it must not resolve
        other = make_summary(dict(id="2", location="Auburn", abbreviation="AUB",
                                  displayName="Auburn Tigers", shortDisplayName="Auburn"),
                             dict(id="333", location="Alabama", abbreviation="ALA",
                                  displayName="Alabama Crimson Tide", shortDisplayName="Alabama"),
                             dict(id="2", location="Auburn", abbreviation="AUB", displayName="Auburn Tigers",
                                  shortDisplayName=None),
                             dict(id="333", location="Alabama", abbreviation="ALA",
                                  displayName="Alabama Crimson Tide", shortDisplayName=None))
        self.assertEqual(resolve_espn_team(other, "AUB")[0], "2")
        got, info = resolve_espn_team(other, "UGA")
        self.assertIsNone(got)
        self.assertEqual(info["reason"], "TEAM_LABEL_NO_MATCH")

    def test_same_label_on_both_teams_is_ambiguous(self):
        # SYNTHETIC: both teams carry location "Miami"
        a = dict(id="2390", location="Miami", abbreviation="MIA", displayName="Miami Hurricanes",
                 shortDisplayName="Miami")
        b = dict(id="193", location="Miami", abbreviation="M-OH", displayName="Miami (OH) RedHawks",
                 shortDisplayName="Miami (OH)")
        s = make_summary(a, b, dict(a, shortDisplayName=None), dict(b, shortDisplayName=None))
        rec, info = self.assertUngraded("Miami", "TEAM_LABEL_AMBIGUOUS", s)
        self.assertEqual(sorted(info["candidates"]), ["193", "2390"])
        self.assertEqual(resolve_espn_team(s, "MIA")[0], "2390")      # unambiguous label still resolves
        self.assertEqual(resolve_espn_team(s, "Miami (OH)")[0], "193")

    def test_cross_field_collision_is_ambiguous(self):
        # SYNTHETIC: team A abbreviation equals team B shortDisplayName
        a = dict(id="1", location="Southern Cal", abbreviation="SC", displayName="Southern Cal Foo",
                 shortDisplayName="USC")
        b = dict(id="2", location="Carolina", abbreviation="CAR", displayName="Carolina Bar",
                 shortDisplayName="SC")
        s = make_summary(a, b, dict(a), dict(b))
        self.assertUngraded("SC", "TEAM_LABEL_AMBIGUOUS", s)
        self.assertEqual(resolve_espn_team(s, "USC")[0], "1")

    def test_inconsistent_team_objects_in_one_summary(self):
        bad = make_summary(h1=dict(UGA_H, abbreviation="GA"))     # same id 61, different abbreviation
        self.assertUngraded("UGA", "TEAM_SUMMARY_INCONSISTENT", bad)

    def test_unusable_team_sets(self):
        one = make_summary()
        one["boxscore"]["players"] = one["boxscore"]["players"][:1]
        one["boxscore"]["teams"] = one["boxscore"]["teams"][:1]
        one["header"]["competitions"][0]["competitors"] = one["header"]["competitions"][0]["competitors"][1:]
        self.assertEqual(resolve_espn_team(one, "UGA")[1]["reason"], "TEAM_SUMMARY_UNUSABLE")
        three = make_summary()
        three["boxscore"]["teams"].append({"team": {"id": "9", "abbreviation": "XYZ"}})
        self.assertEqual(resolve_espn_team(three, "UGA")[1]["reason"], "TEAM_SUMMARY_UNUSABLE")
        noid = make_summary()
        noid["boxscore"]["teams"][0]["team"]["id"] = ""
        self.assertEqual(resolve_espn_team(noid, "UGA")[1]["reason"], "TEAM_SUMMARY_UNUSABLE")
        for bad in (None, {}, {"boxscore": []}):
            self.assertEqual(resolve_espn_team(bad, "UGA")[1]["reason"], "TEAM_SUMMARY_UNUSABLE")

    def test_resolved_team_must_still_be_the_players_team(self):
        # DUKE resolves fine, but player 5243212 is a UGA player -> existing hard failure, not a grade
        with self.assertRaises(SettlementInputError) as cm:
            settle_cbb_prop(sel("pts", 14.5, "5243212", team="DUKE"), EVENT, SUMMARY)
        self.assertEqual(str(cm.exception), "PLAYER_TEAM_MISMATCH")

    def test_summary_for_a_different_event_is_refused(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle_cbb_prop(sel("pts", 14.5, "5243212", team="UGA"),
                            dict(EVENT, event_id="401906787"), make_summary())
        self.assertIn("MISMATCH", str(cm.exception))

    def test_unresolved_still_validates_selection_and_event(self):
        with self.assertRaises(SettlementInputError):
            settle_cbb_prop(sel("pts", 14.5, "5243212", team="Nope", sport="NFL"), EVENT, SUMMARY)
        with self.assertRaises(SettlementInputError):
            settle_cbb_prop(sel("pts", 14.5, "5243212", team="Nope", price="x"), EVENT, SUMMARY)
        with self.assertRaises(SettlementInputError):
            settle_cbb_prop("not a dict", EVENT, SUMMARY)

    def test_digit_label_is_never_matched_as_a_name(self):
        # SYNTHETIC: a team whose displayName is all digits must not be reachable by name
        a = dict(UGA, displayName="76", id="61")
        s = make_summary(a, DUKE, dict(a, shortDisplayName=None), DUKE_H)
        self.assertEqual(resolve_espn_team(s, "76")[1]["reason"], "TEAM_ID_NOT_IN_GAME")


if __name__ == "__main__":
    unittest.main()
