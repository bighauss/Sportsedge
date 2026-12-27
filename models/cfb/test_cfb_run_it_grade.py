"""Offline tests: grading frozen CFB RUN IT rows into the hash-chained ledger."""
import datetime as dt, json, os, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from models.cfb import cfb_ledger as ledger
from models.cfb import cfb_run_it_grade as G

NOW = dt.datetime(2026, 11, 22, 12, tzinfo=dt.timezone.utc)
ROWS = [
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "Spread", "pick": "UCLA -3.5", "line": -3.5, "odds": -110, "p_model": .63, "p_market": .5, "p_blend": .54},
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "Total", "pick": "Under 36.5", "line": 36.5, "odds": -110, "p_model": .65, "p_market": .5, "p_blend": .55},
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "ML", "pick": "UCLA", "line": None, "odds": -180, "p_model": .72, "p_market": .62, "p_blend": .65},
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "Michigan TT", "pick": "Under 14.5", "line": 14.5, "odds": 105, "p_model": .63, "p_market": .45, "p_blend": .51},
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "Prop rush_yds", "pick": "Anthony Woods Over 29.5", "line": 29.5, "odds": 118, "p_model": .6, "p_market": .46, "p_blend": .5, "player_id": "77"},
    {"game": "UCLA @ Michigan", "cfbd_game_id": "1", "market": "1H Total", "pick": "Under 17.5", "line": 17.5, "odds": -108, "p_model": .58, "p_market": .5, "p_blend": .52},
    {"game": "LSU @ Tennessee", "cfbd_game_id": "2", "market": "Total", "pick": "Over 45.5", "line": 45.5, "odds": -108, "p_model": .6, "p_market": .5, "p_blend": .53}]
FINALS = [{"id": 1, "homeTeam": "Michigan", "awayTeam": "UCLA", "completed": True, "homePoints": 10, "awayPoints": 24,
           "homeLineScores": [0, 3, 7, 0], "awayLineScores": [7, 7, 3, 7]},
          {"id": 2, "homeTeam": "Tennessee", "awayTeam": "LSU", "completed": False, "homePoints": None, "awayPoints": None}]
PLAYERS = [{"id": 1, "teams": [{"categories": [{"name": "rushing", "types": [{"name": "YDS", "athletes": [{"id": 77, "stat": "41"}]}]}]}]}]

def seed(d, rows=ROWS):
    p = os.path.join(d, "priv", "ledger.jsonl")
    ledger.append(p, {"type": "CARD_FROZEN", "source": "cfb_run_it", "card_sha256": "c" * 64, "game_ids": ["1", "2"], "rows": rows}, now=NOW - dt.timedelta(hours=30))
    return p

class Grade(unittest.TestCase):
    def test_incomplete_final_identity_leaves_rows_pending_and_retryable(self):
        for field in ("homeTeam", "awayTeam"):
            for value in (None, "", "   ", 42):
                with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as d:
                    path = seed(d)
                    incomplete = dict(FINALS[0])
                    if value is None:
                        del incomplete[field]
                    else:
                        incomplete[field] = value
                    other = dict(FINALS[1], completed=True, homePoints=30, awayPoints=20)
                    counts = G.grade(path, [incomplete, other], PLAYERS, [], now=NOW)
                    self.assertEqual(counts.get("pending_final_identity"), 6)
                    grades = [e for e in ledger.verify(path) if e["type"] == "GAME_GRADED"]
                    self.assertEqual([(e["game_id"], e["result"]) for e in grades], [("2", "W")])
                    retry = G.grade(path, [FINALS[0], other], PLAYERS, [], now=NOW)
                    self.assertEqual(retry["graded"], 6)
                    self.assertEqual(retry["already_graded"], 1)

    def test_ml_pick_matching_neither_team_is_not_graded(self):
        row = dict(ROWS[2], pick="Ucla")  # not the exact CFBD home or away name
        self.assertEqual(G.result(row, FINALS[0], {}), (None, "PICK_TEAM_UNMATCHED"))
        for pick, want in (("UCLA", "W"), ("Michigan", "L")):
            with self.subTest(pick=pick):
                self.assertEqual(G.result(dict(ROWS[2], pick=pick), FINALS[0], {}), (want, None))

    def test_results_and_pending(self):
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            c = G.grade(p, FINALS, PLAYERS, [{"source": "cfbd_games", "sha256": "x"}], now=NOW)
            self.assertEqual(c["graded"], 6); self.assertEqual(c["pending_no_final"], 1)
            g = {e["market"]: e["result"] for e in ledger.verify(p) if e["type"] == "GAME_GRADED"}
            self.assertEqual(g, {"Spread": "W", "Total": "W", "ML": "W", "Michigan TT": "W", "Prop rush_yds": "W", "1H Total": "W"})
            again = G.grade(p, FINALS, PLAYERS, [], now=NOW + dt.timedelta(minutes=1))
            self.assertEqual(again["already_graded"], 6)                          # never re-graded
            rep = G.evaluate(p)
            self.assertEqual(rep["all_decided"]["n"], 6); self.assertEqual(rep["all_decided"]["wins"], 6)
            self.assertIn("p_market", rep["all_decided"]["brier"])

    def test_rows_registered_at_or_after_kickoff_are_never_graded(self):
        # seed() registers the card at NOW - 30 h
        late = (NOW - dt.timedelta(hours=31)).isoformat(); ok = (NOW - dt.timedelta(hours=20)).isoformat()
        rows = [dict(ROWS[0], kickoff_utc=late), dict(ROWS[1], kickoff_utc=ok), dict(ROWS[2])]
        with tempfile.TemporaryDirectory() as d:
            p = seed(d, rows)
            c = G.grade(p, FINALS, PLAYERS, [], now=NOW)
            self.assertEqual((c["graded"], c["not_registered_before_kickoff"]), (2, 1))
            self.assertEqual([e["row_index"] for e in ledger.verify(p) if e["type"] == "GAME_GRADED"], [1, 2])

    def test_a_tied_final_is_not_a_final(self):
        # college football has no ties since 1996: a tied "completed" row is unfinished data, never a push
        tied = dict(FINALS[0], homePoints=21, awayPoints=21)
        for row in ROWS[:4]:
            self.assertEqual(G.result(row, tied, {}), (None, "NO_FINAL"), row["market"])
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            self.assertEqual(G.grade(p, [tied, FINALS[1]], PLAYERS, [], now=NOW), {"pending_no_final": 7})
            self.assertEqual(G.grade(p, FINALS, PLAYERS, [], now=NOW)["graded"], 6)      # grades once the score is final

    def test_forward_mid_favourite_ml_tag_survives_grading(self):
        rows = [dict(r) for r in ROWS]
        rows[2].update(market_home_ml_p=0.65, mid_favourite_ml_band=True)
        with tempfile.TemporaryDirectory() as d:
            p = seed(d, rows)
            G.grade(p, FINALS, PLAYERS, [], now=NOW)
            grades = [e for e in ledger.verify(p) if e["type"] == "GAME_GRADED"]
            ml = next(e for e in grades if e["market"] == "ML")
            self.assertEqual((ml["market_home_ml_p"], ml["mid_favourite_ml_band"]), (0.65, True))
            self.assertEqual(G.evaluate(p)["forward_mid_favourite_ml"]["n"], 1)
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            G.grade(p, FINALS, PLAYERS, [], now=NOW)
            self.assertEqual(G.evaluate(p)["forward_mid_favourite_ml"]["n"], 0)

    def test_losses_kept_and_tamper_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            f = [dict(FINALS[0], homePoints=30, awayPoints=10, homeLineScores=[14, 7, 3, 6], awayLineScores=[3, 0, 7, 0])]
            G.grade(p, f, [], [], now=NOW)
            res = [e["result"] for e in ledger.verify(p) if e["type"] == "GAME_GRADED"]
            self.assertIn("L", res)
            un = [e["ungraded_reason"] for e in ledger.verify(p) if e["type"] == "GAME_GRADED" and e["result"] is None]
            self.assertIn("PROP_PLAYER_NO_GAME_STATS", un)
            raw = Path(p).read_text().replace('"result":"L"', '"result":"W"', 1); Path(p).write_text(raw)
            with self.assertRaises(ledger.LedgerRefused):
                G.evaluate(p)

if __name__ == "__main__":
    unittest.main()


class SecondSourceAndSeasonType(unittest.TestCase):
    """Model standard item 5: a CFBD final grades only when ESPN independently confirms it."""
    def espn(self, hs, as_, start="2026-11-21T20:30Z", home="Michigan", away="UCLA"):
        sys.path.insert(0, str(ROOT / "models" / "common")); import second_source as SS
        return SS.espn_events([json.dumps({"events": [{"id": "77", "date": start, "competitions": [
            {"status": {"type": {"completed": True}},
             "competitors": [{"homeAway": "home", "score": str(hs), "team": {"location": home}},
                             {"homeAway": "away", "score": str(as_), "team": {"location": away}}]}]}]}).encode()])

    def finals(self):
        return [dict(FINALS[0], startDate="2026-11-21T20:30:00.000Z"), FINALS[1]]

    def test_confirmed_grades(self):
        with tempfile.TemporaryDirectory() as d:
            c = G.grade(seed(d), self.finals(), PLAYERS, [], now=NOW, second_source=self.espn(10, 24))
            self.assertEqual(c["graded"], 6); self.assertEqual(c["second_source_confirmed"], 6)

    def test_disagreement_holds_every_row_of_the_game(self):
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            c = G.grade(p, self.finals(), PLAYERS, [], now=NOW, second_source=self.espn(10, 21))
            self.assertEqual(c["held:SECOND_SOURCE_UNCONFIRMED"], 6)
            self.assertFalse([e for e in ledger.verify(p) if e["type"] == "GAME_GRADED"])
            again = G.grade(p, self.finals(), PLAYERS, [], now=NOW, second_source=self.espn(10, 24))
            self.assertEqual(again["graded"], 6)                     # held rows grade on a later run

    def test_another_game_with_the_same_score_holds(self):
        with tempfile.TemporaryDirectory() as d:
            c = G.grade(seed(d), self.finals(), PLAYERS, [], now=NOW,
                        second_source=self.espn(10, 24, home="Army", away="Navy"))
            self.assertEqual(c["held:SECOND_SOURCE_DIFFERENT_GAME"], 6)

    def test_missing_start_time_holds(self):
        with tempfile.TemporaryDirectory() as d:
            c = G.grade(seed(d), FINALS, PLAYERS, [], now=NOW, second_source=self.espn(10, 24))
            self.assertEqual(c["held:SECOND_SOURCE_NO_START_TIME"], 6)

    def test_season_type_query(self):
        self.assertEqual(G.finals_query(2026, 1, "postseason"),
                         {"year": "2026", "week": "1", "seasonType": "postseason"})
        self.assertEqual(G.finals_query(2026, 14, "regular")["seasonType"], "regular")
        with self.assertRaisesRegex(ValueError, "SEASON_TYPE_INVALID"):
            G.finals_query(2026, 1, "bowl")
