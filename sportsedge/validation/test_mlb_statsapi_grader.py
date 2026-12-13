"""Offline synthetic MLB StatsAPI + ESPN two-source grading regressions (PAPER only).

Fixtures are synthetic JSON shaped like documented StatsAPI feed/live and ESPN
summary responses; they prove parser/grader logic, never genuine results.
"""
import copy
import json
import unittest
from unittest.mock import patch

from sportsedge.validation import espn_final_evidence as espn
from sportsedge.validation import mlb_statsapi_grader as g

PK = 777001
EV, H, A = "401777001", "10", "20"
MH, MA = 147, 111
START, OBS = "2026-07-04T17:05:00Z", "2026-07-04T21:00:00Z"
AWAY = [1, 0, 0, 2, 0, 0, 0, 1, 0]
HOME = [0, 0, 3, 0, 1, 0, 0, 0, 1]
XWALK = {"espn_event_id": EV, "game_pk": PK, "espn_home_id": H, "espn_away_id": A,
         "mlb_home_id": MH, "mlb_away_id": MA}


def feed(away=AWAY, home=HOME, detailed="Final", coded="F", abstract="Final", scheduled=9):
    inns = []
    for i, a in enumerate(away, 1):
        h = home[i - 1] if i <= len(home) else None
        inns.append({"num": i, "away": {"runs": a}, "home": {} if h is None else {"runs": h}})
    pitcher = {"person": {"id": 500, "fullName": "José Ramírez-Ortiz Jr."},
               "stats": {"pitching": {"strikeOuts": 8, "outs": 19, "hits": 5, "earnedRuns": 2,
                                      "baseOnBalls": 1, "homeRuns": 1, "numberOfPitches": 101},
                         "batting": {}}}
    reliever = {"person": {"id": 501, "fullName": "Al Pen"},
                "stats": {"pitching": {"strikeOuts": 2, "outs": 6}, "batting": {}}}
    batter = {"person": {"id": 600, "fullName": "Bo Hitter"},
              "stats": {"batting": {"hits": 3, "doubles": 1, "triples": 0, "homeRuns": 1,
                                    "totalBases": 7, "runs": 2, "rbi": 3, "baseOnBalls": 1,
                                    "stolenBases": 1}, "pitching": {}}}
    bench = {"person": {"id": 601, "fullName": "Ben Ch"}, "stats": {"batting": {}, "pitching": {}}}
    return {"gamePk": PK, "gameData": {
        "game": {"pk": PK}, "datetime": {"dateTime": START},
        "status": {"abstractGameState": abstract, "detailedState": detailed, "codedGameState": coded},
        "teams": {"away": {"id": MA}, "home": {"id": MH}}},
        "liveData": {"linescore": {"scheduledInnings": scheduled, "innings": inns,
                                   "teams": {"away": {"runs": sum(away)},
                                             "home": {"runs": sum(x for x in home)}}},
                     "boxscore": {"teams": {
                         "home": {"pitchers": [500, 501], "batters": [600],
                                  "players": {"ID500": pitcher, "ID501": reliever,
                                              "ID600": batter, "ID601": bench}},
                         "away": {"pitchers": [], "batters": [], "players": {}}}}}}


def espn_doc(away=AWAY, home=HOME, ip="6.1", k="8", name="Jose Ramirez Ortiz"):
    def side(tid, where, seq):
        return {"homeAway": where, "team": {"id": tid}, "score": str(sum(seq)),
                "linescores": [{"value": x, "period": i} for i, x in enumerate(seq, 1)]}
    return {"header": {"id": EV, "competitions": [{
        "id": EV, "date": START, "status": {"type": {"completed": True, "name": "STATUS_FINAL"}},
        "competitors": [side(H, "home", home), side(A, "away", away)]}]},
        "boxscore": {"players": [{"team": {"id": H}, "statistics": [
            {"type": "pitching", "labels": ["IP", "H", "R", "ER", "BB", "K", "HR", "PC"],
             "athletes": [{"athlete": {"id": "9500", "displayName": name},
                           "stats": [ip, "5", "2", "2", "1", k, "1", "101"]}]},
            {"type": "batting", "labels": ["AB", "R", "H", "RBI", "HR", "BB", "K"],
             "athletes": [{"athlete": {"id": "9600", "displayName": "Bo Hitter"},
                           "stats": ["4", "2", "3", "3", "1", "1", "0"]}]}]}]}}


def stage(fd=None, ed=None):
    s_raw = json.dumps(fd or feed()).encode()
    e_raw = json.dumps(ed or espn_doc()).encode()
    s = g.inspect_statsapi(s_raw, game_pk=PK, observed_utc=OBS)
    e = espn.inspect(e_raw, event_id=EV, sport="MLB", home_espn_id=H, away_espn_id=A,
                     captured_utc=OBS, kickoff_utc=START)
    return e, e_raw, s


class StatsApiAdapter(unittest.TestCase):
    def test_stages_hash_innings_and_status(self):
        raw = json.dumps(feed()).encode()
        r = g.inspect_statsapi(raw, game_pk=PK, observed_utc=OBS)
        self.assertEqual(r["status"], "FINAL")
        self.assertEqual(r["final"], [4, 5])
        self.assertEqual(len(r["source_original_sha256"]), 64)
        self.assertFalse(r["provider_publication_authenticated"])

    def test_rejects_tampered_and_pre_game(self):
        bad = feed(); bad["liveData"]["linescore"]["teams"]["home"]["runs"] = 9
        for doc, kw, reason in (
                (bad, {}, "STATSAPI_INNING_SUM_NOT_FINAL"),
                (feed(), {"observed_utc": START}, "OBSERVATION_NOT_POSTGAME"),
                (feed(), {"game_pk": PK + 1}, "STATSAPI_GAME_PK_MISMATCH")):
            with self.assertRaisesRegex(espn.Reject, reason):
                g.inspect_statsapi(json.dumps(doc).encode(), **({"game_pk": PK, "observed_utc": OBS} | kw))
        with self.assertRaisesRegex(espn.Reject, "DUPLICATE"):
            g.inspect_statsapi(b'{"gamePk":1,"gamePk":2}', game_pk=PK, observed_utc=OBS)

    def test_status_holds(self):
        for kw, want in (({"detailed": "Suspended", "coded": "T", "abstract": "Live"}, "HOLD:NOT_FINAL"),
                         ({"detailed": "Completed Early: Rain"}, "SHORTENED"),
                         ({"scheduled": 7}, "HOLD:SCHEDULED_INNINGS_NOT_9")):
            r = g.inspect_statsapi(json.dumps(feed(**kw)).encode(), game_pk=PK, observed_utc=OBS)
            self.assertEqual(r["status"], want)


class GameGrades(unittest.TestCase):
    def grade(self, m, **kw):
        e, _, s = stage(**kw)
        return g.two_source_game(m, e, s, XWALK)

    def test_full_menu(self):
        cases = [({"market": "ML", "side": "home"}, "W"),
                 ({"market": "RL", "side": "home", "line": -1.5}, "L"),
                 ({"market": "RL", "side": "away", "line": 1.5}, "W"),
                 ({"market": "TOTAL", "side": "over", "line": 8.5}, "W"),
                 ({"market": "TOTAL", "side": "under", "line": 9}, "P"),
                 ({"market": "TEAM_TOTAL", "team": "away", "side": "under", "line": 4.5}, "W"),
                 ({"market": "F5_ML", "side": "home"}, "W"),
                 ({"market": "F5_TOTAL", "side": "over", "line": 6.5}, "W"),
                 ({"market": "YRFI"}, "W"), ({"market": "NRFI"}, "L"),
                 ({"market": "INNING_TOTAL", "inning": 3, "side": "over", "line": 2.5}, "W")]
        for m, want in cases:
            r = self.grade(m)
            self.assertEqual(r["result"], want, m)
            self.assertEqual(r["rule_label"], "UNVERIFIED_DK_RULE")
            self.assertEqual(len(r["sources"]), 2)

    def test_malformed_market_selection_rejected(self):
        cases = [
            ({"market": "ML", "side": "INVALID"}, "ML_SIDE_INVALID"),
            ({"market": "F5_ML", "side": None}, "F5_ML_SIDE_INVALID"),
            ({"market": "INNING_TOTAL", "inning": True, "side": "over", "line": 0.5}, "INNING_INVALID"),
        ]
        for line in (float("nan"), float("inf"), float("-inf"), True, None, "1.5"):
            cases.append(({"market": "TOTAL", "side": "under", "line": line}, "OU_SELECTION_INVALID"))
            cases.append(({"market": "RL", "side": "home", "line": line}, "RL_LINE_INVALID"))
        for market, reason in cases:
            with self.subTest(market=market), self.assertRaisesRegex(espn.Reject, reason):
                self.grade(market)

    def test_home_lead_8_5_is_regulation(self):
        away, home = [0] * 9, [1, 0, 0, 0, 0, 0, 0, 0]
        s = g.inspect_statsapi(json.dumps(feed(away, home)).encode(), game_pk=PK, observed_utc=OBS)
        self.assertEqual(g.grade_game({"market": "TOTAL", "side": "under", "line": 1.5},
                                      s["innings"], s["status"])["result"], "W")

    def test_shortened_settles_ml_only(self):
        away, home = [0, 1, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0]
        s = g.inspect_statsapi(json.dumps(feed(away, home, detailed="Completed Early: Rain")).encode(),
                               game_pk=PK, observed_utc=OBS)
        gg = lambda m: g.grade_game(m, s["innings"], s["status"])
        self.assertEqual(gg({"market": "ML", "side": "home"})["result"], "W")
        self.assertEqual(gg({"market": "TOTAL", "side": "over", "line": 2.5})["reason"],
                         "REGULATION_NOT_COMPLETE")
        self.assertEqual(gg({"market": "F5_TOTAL", "side": "over", "line": 2.5})["result"], "W")
        four = g.inspect_statsapi(json.dumps(feed(away[:4], home[:4], detailed="Completed Early: Rain")).encode(),
                                  game_pk=PK, observed_utc=OBS)
        self.assertEqual(g.grade_game({"market": "ML", "side": "home"}, four["innings"],
                                      four["status"])["reason"], "ML_NOT_OFFICIAL")

    def test_suspended_no_grade(self):
        r = self.grade({"market": "ML", "side": "home"},
                       fd=feed(detailed="Suspended", coded="T", abstract="Live"))
        self.assertEqual((r["result"], r["reason"]), ("NO_GRADE", "HOLD:NOT_FINAL"))

    def test_disagreement_fails_closed(self):
        away2 = list(AWAY); away2[0] = 0; away2[1] = 1  # same final, different innings
        r = self.grade({"market": "NRFI"}, ed=espn_doc(away=away2))
        self.assertEqual(r["result"], "DISAGREE")
        home2 = list(HOME); home2[8] = 3
        r = self.grade({"market": "ML", "side": "home"}, ed=espn_doc(home=home2))
        self.assertEqual((r["result"], r["reason"]), ("DISAGREE", "FINAL_SCORE_DISAGREE"))

    def test_identity_crosswalk_required(self):
        e, _, s = stage()
        r = g.two_source_game({"market": "ML", "side": "home"}, e, s, XWALK | {"game_pk": 1})
        self.assertEqual(r["reason"], "IDENTITY_CROSSWALK_MISMATCH")


class PlayerGrades(unittest.TestCase):
    def grade(self, prop, **kw):
        e, e_raw, s = stage(**kw)
        return g.two_source_player(prop, e, e_raw, s, XWALK)

    P = {"mlbam_id": 500, "espn_id": "9500", "name": "Jose Ramirez-Ortiz"}
    B = {"mlbam_id": 600, "espn_id": "9600", "name": "Bo Hitter"}

    def test_pitcher_and_batter_two_source(self):
        for prop, want, val in ((self.P | {"stat": "P_K", "side": "over", "line": 7.5}, "W", 8),
                                (self.P | {"stat": "P_OUTS", "side": "under", "line": 18.5}, "L", 19),
                                (self.P | {"stat": "P_PITCHES", "side": "over", "line": 101}, "P", 101),
                                (self.P | {"stat": "P_ER", "side": "under", "line": 2.5}, "W", 2),
                                (self.B | {"stat": "B_H", "side": "over", "line": 1.5}, "W", 3),
                                (self.B | {"stat": "B_RBI", "side": "over", "line": 0.5}, "W", 3)):
            r = self.grade(prop)
            self.assertEqual((r["result"], r["value"]), (want, val), prop)

    def test_single_source_stats_not_graded(self):
        for stat in ("B_TB", "B_SB", "B_1B", "B_2B", "B_3B"):
            r = self.grade(self.B | {"stat": stat, "side": "over", "line": 0.5})
            self.assertEqual(r["reason"], "ESPN_STAT_UNAVAILABLE_SINGLE_SOURCE")

    def test_void_rules(self):
        r = self.grade({"mlbam_id": 501, "espn_id": "x", "name": "Al Pen",
                        "stat": "P_K", "side": "over", "line": 0.5})
        self.assertEqual((r["result"], r["reason"]), ("VOID", "PITCHER_DID_NOT_START"))
        r = self.grade({"mlbam_id": 601, "espn_id": "x", "name": "Ben Ch",
                        "stat": "B_H", "side": "over", "line": 0.5})
        self.assertEqual((r["result"], r["reason"]), ("VOID", "PLAYER_DID_NOT_PLAY"))

    def test_identity_and_stat_disagreement(self):
        r = self.grade(self.P | {"stat": "P_K", "side": "over", "line": 7.5}, ed=espn_doc(k="7"))
        self.assertEqual(r["result"], "DISAGREE")
        r = self.grade(self.P | {"stat": "P_OUTS", "side": "over", "line": 7.5}, ed=espn_doc(ip="6.2"))
        self.assertEqual(r["result"], "DISAGREE")
        r = self.grade(self.P | {"stat": "P_K", "side": "over", "line": 7.5}, ed=espn_doc(name="Other Guy"))
        self.assertEqual(r["reason"], "PLAYER_NAME_DISAGREE")
        r = self.grade(self.P | {"mlbam_id": 999, "stat": "P_K", "side": "over", "line": 7.5})
        self.assertEqual(r["reason"], "PLAYER_NOT_IN_STATSAPI_BOXSCORE")

    def test_player_grades_require_same_final_score_and_team(self):
        prop = self.P | {"stat": "P_K", "side": "over", "line": 7.5}
        different_score = list(HOME)
        different_score[-1] += 1
        r = self.grade(prop, ed=espn_doc(home=different_score))
        self.assertEqual((r["result"], r["reason"]), ("DISAGREE", "FINAL_SCORE_DISAGREE"))

        ed = espn_doc()
        ed["boxscore"]["players"][0]["team"]["id"] = A
        r = self.grade(prop, ed=ed)
        self.assertEqual((r["result"], r["reason"]), ("DISAGREE", "PLAYER_TEAM_DISAGREE"))

        ed = espn_doc()
        del ed["boxscore"]["players"][0]["team"]
        r = self.grade(prop, ed=ed)
        self.assertEqual((r["result"], r["reason"]), ("NO_GRADE", "ESPN_PLAYER_TEAM_UNAVAILABLE"))

    def test_player_grade_requires_nonempty_name(self):
        fd = feed()
        fd["liveData"]["boxscore"]["teams"]["home"]["players"]["ID500"]["person"]["fullName"] = "Jr."
        ed = espn_doc(name="Sr.")
        prop = self.P | {"name": "III", "stat": "P_K", "side": "over", "line": 7.5}
        r = self.grade(prop, fd=fd, ed=ed)
        self.assertEqual((r["result"], r["reason"]), ("NO_GRADE", "PLAYER_NAME_UNAVAILABLE"))

    def test_duplicate_espn_stat_label_is_not_last_write_wins(self):
        ed = espn_doc()
        pitch = ed["boxscore"]["players"][0]["statistics"][0]
        pitch["labels"].insert(0, "K")
        pitch["athletes"][0]["stats"].insert(0, "0")
        prop = self.P | {"stat": "P_K", "side": "over", "line": 7.5}
        r = self.grade(prop, ed=ed)
        self.assertEqual((r["result"], r["reason"]), ("NO_GRADE", "PLAYER_STAT_MISSING"))

    def test_tampered_espn_raw(self):
        e, e_raw, s = stage()
        r = g.two_source_player(self.P | {"stat": "P_K", "side": "over", "line": 7.5}, e,
                                e_raw + b" ", s, XWALK)
        self.assertEqual(r["reason"], "ESPN_RAW_HASH_MISMATCH")

    def test_shortened_game_props_no_grade(self):
        r = self.grade(self.P | {"stat": "P_K", "side": "over", "line": 7.5},
                       fd=feed(detailed="Completed Early: Rain"))
        self.assertEqual(r["reason"], "REGULATION_NOT_COMPLETE")


class Cli(unittest.TestCase):
    def test_fetch_unavailable_fails_closed(self):
        with patch.object(g, "build_opener", side_effect=OSError):
            with self.assertRaisesRegex(espn.Reject, "STATSAPI_FETCH_UNAVAILABLE"):
                g.fetch_feed(PK)
        with patch.object(g, "build_opener", side_effect=OSError), patch("builtins.print"):
            self.assertEqual(g.main(["--game-pk", str(PK), "--fetch", "--observed-utc", OBS]), 2)


if __name__ == "__main__":
    unittest.main()
