"""NFL bridge engine adapter: pinned inputs, replayable result, refusals, never another engine. PAPER/0u.

Synthetic only: a two-row schedule capture and fake simulations stand in for the nflverse warehouse
and the fitted drive simulator. The prices are made-up test odds, not DraftKings captures.
"""
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge_engine as E  # noqa: E402

GAMES = ("home,away,market,period,side,line,price_a,price_b\n"
         "PHI,SEA,spread,FG,home,-3.5,-110,-110\n"
         "PHI,SEA,total,FG,home,44.5,-105,-115\n"
         "PHI,SEA,moneyline,FG,home,,-160,135\n"
         "BUF,CHI,spread,FG,home,-6.5,-110,-110\n")
SCHED = ("game_id,season,week,gameday,gametime,home_team,away_team,location\n"
         "2026_15_SEA_PHI,2026,15,2026-12-20,13:00,PHI,SEA,Home\n"
         "2026_15_CHI_BUF,2026,15,2026-12-20,16:25,BUF,CHI,Home\n")
FREEZE = "2026-12-19T12:00:00Z"


def _wh(td, observed="2026-12-19T11:00:00Z"):
    wh = Path(td) / "wh"
    (wh / "schedules").mkdir(parents=True)
    raw = SCHED.encode()
    (wh / "schedules" / "s.csv").write_bytes(raw)
    rec = {"table": "schedules", "file": "schedules/s.csv", "sha256": hashlib.sha256(raw).hexdigest(),
           "observed_utc": observed}
    (wh / "receipts.jsonl").write_text(json.dumps(rec) + "\n")
    return wh


def _fake_engine_sims(*_a, **_k):
    D = E._load("d2_board", "research/nfl_drive_sim/d2_board.py").D

    def f(home, away):
        out = []
        for i in range(200):   # home scores 24 or 17, away 20 or 21: fixed, so the test is exact
            o = D.blank_outcome()
            o["pts"] = [[7, 7, 3, 7 if i % 2 else 0, 0], [7, 7, 0, 6 if i % 2 else 7, 0]]
            out.append(o)
        return out
    return f


def _doc(**kw):
    d = {"games_csv": GAMES, "season": 2026, "week": 15, "freeze_utc": FREEZE}
    d.update(kw)
    return d


class Adapter(unittest.TestCase):
    def run_once(self, wh, **kw):
        with mock.patch.object(E._load("d2_board", "research/nfl_drive_sim/d2_board.py"),
                               "engine_sims", _fake_engine_sims):
            return E.execute(_doc(**kw), wh)

    def test_identical_inputs_give_identical_result(self):
        with TemporaryDirectory() as td:
            wh = _wh(td)
            a, b = self.run_once(wh), self.run_once(wh)
        self.assertEqual(a["result_sha256"], b["result_sha256"])
        self.assertEqual(a, b)
        self.assertEqual(a["engine"], "nfl_bridge_engine.v1")
        self.assertEqual(a["hold"], "PAPER_NOT_CERTIFIED")

    def test_projections_and_probabilities(self):
        with TemporaryDirectory() as td:
            r = self.run_once(_wh(td))
        self.assertEqual(r["projections"], {"CHI@BUF": [20.5, 20.5], "SEA@PHI": [20.5, 20.5]})
        sp = [p for p in r["probabilities"] if p["market"] == "spread" and p["home"] == "PHI"][0]
        # home 17 or 24 vs away 21 or 20: home -3.5 covers only on 24-20 (half the sims)
        self.assertEqual((sp["p_a"], sp["p_b"], sp["p_push"]), (0.5, 0.5, 0.0))
        self.assertIn("card_markdown", r)

    def test_result_names_pinned_inputs(self):
        with TemporaryDirectory() as td:
            r = self.run_once(_wh(td))
        i = r["inputs"]
        self.assertEqual(i["freeze_utc"], FREEZE)
        self.assertEqual([t for t, _ in i["warehouse_captures"]], ["schedules"])
        self.assertEqual(set(i["code_sha256"]), set(E.CODE_FILES))
        self.assertIn("tools/run_it_bridge.py", i["code_sha256"])
        with TemporaryDirectory() as td:     # a run pinned to that digest gives the same result
            again = self.run_once(_wh(td), expected_code_sha256=i["code_digest"])
        self.assertTrue(again["inputs"]["code_pinned"] and not i["code_pinned"])
        self.assertEqual(again["probabilities"], r["probabilities"])
        i["code_sha256"].clear()             # a caller's edit cannot break later runs in this process
        self.assertTrue(E.LOADED_CODE)
        i = again["inputs"]
        self.assertEqual(i["games_sha256"], hashlib.sha256(GAMES.encode()).hexdigest())

    def test_board_whose_props_cannot_be_projected_keeps_its_game_prices(self):
        # U1 writes no probability columns when nothing is projected; that used to lose the whole run.
        U1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")

        def no_projection(argv):
            Path(argv[argv.index("--out") + 1]).write_text(
                "player,team,market,line,price_over,price_under,status,u1_market\n"
                "New Rookie,PHI,rec yds,20.5,-110,-110,NO_DATA,receiving_yards\n")
        head = "player,team,market,line,price_over,price_under\n"
        with TemporaryDirectory() as td, mock.patch.object(U1, "main", no_projection), \
                mock.patch.object(E._load("render", "research/nfl_experimental_card/render.py"), "main",
                                  lambda a: Path(a[a.index("--out") + 1]).write_text("card")):
            r = self.run_once(_wh(td), props_csv=head + "New Rookie,PHI,rec yds,20.5,-110,-110\n")
        self.assertEqual(sum("home" in p for p in r["probabilities"]), 4)
        self.assertIn({"player": "New Rookie", "market": "rec yds", "reason": "NO_DATA"}, r["skipped"])

    def test_changed_input_changes_result_hash(self):
        with TemporaryDirectory() as td:
            wh = _wh(td)
            a = self.run_once(wh)
            b = self.run_once(wh, hold_teams="PHI")
        self.assertNotEqual(a["result_sha256"], b["result_sha256"])

    def test_capture_after_freeze_is_invisible(self):
        with TemporaryDirectory() as td:
            wh = _wh(td, observed="2026-12-19T13:00:00Z")   # an hour after the freeze
            with self.assertRaises(E.EngineRefused) as cm:
                self.run_once(wh)
        self.assertEqual(cm.exception.code, "NFL_SCHEDULE_MISSING")

    def test_started_games_dropped_at_pinned_freeze(self):
        with TemporaryDirectory() as td:
            r = self.run_once(_wh(td), freeze_utc="2026-12-20T19:00:00Z")   # 2 PM ET: PHI started
        self.assertEqual(list(r["projections"]), ["CHI@BUF"])
        self.assertIn({"board": "games_csv", "reason": "GAME_STARTED"}, r["excluded"])

    def test_all_started_refused(self):
        with TemporaryDirectory() as td:
            with self.assertRaises(E.EngineRefused) as cm:
                self.run_once(_wh(td), freeze_utc="2026-12-20T23:00:00Z")
        self.assertEqual(cm.exception.code, "NFL_ALL_GAMES_STARTED")


class Refusals(unittest.TestCase):
    def test_bad_requests(self):
        cases = [("x", "NFL_INPUT_NOT_OBJECT"),
                 (_doc(extra=1), "NFL_INPUT_UNKNOWN_FIELD"),
                 (_doc(games_csv=" "), "NFL_GAMES_REQUIRED"),
                 (_doc(week=True), "NFL_WEEK_REQUIRED"),
                 (_doc(season="2026"), "NFL_SEASON_REQUIRED"),
                 (_doc(freeze_utc=None), "NFL_FREEZE_REQUIRED"),
                 (_doc(freeze_utc="2026-12-19 12:00"), "NFL_FREEZE_REQUIRED"),
                 (_doc(props_csv=3), "NFL_PROPS_FORMAT"),
                 (_doc(freeze_utc="2026-13-45T99:00:00Z"), "NFL_FREEZE_REQUIRED"),
                 *((_doc(games_csv=GAMES.replace("price_b\n", f"price_b,{c}\n", 1)), "NFL_GAMES_HEADER")
                   for c in ("line", ' line ', '"line"', "x\u2028,line", "x\r,line")),
                 *((_doc(props_csv=f"player,team,market,line,price_over,price_under,{c}\n"), "NFL_PROPS_HEADER")
                   for c in ("line", ' line ', '"line"')),
                 (_doc(hold_teams=["NO"]), "NFL_HOLD_TEAMS_FORMAT"),
                 # each of these used to withhold nobody without a warning
                 (_doc(hold_teams="PHI;NO"), "NFL_HOLD_TEAMS_FORMAT"),
                 (_doc(hold_teams="PHI NO"), "NFL_HOLD_TEAMS_FORMAT"),
                 (_doc(hold_teams="Philadelphia"), "NFL_HOLD_TEAMS_FORMAT"),
                 (_doc(hold_teams="PHI\n"), "NFL_HOLD_TEAMS_FORMAT"),
                 (_doc(expected_code_sha256="0" * 64), "NFL_ENGINE_PIN_MISMATCH")]
        for doc, code in cases:
            with self.assertRaises(E.EngineRefused) as cm:
                E.execute(doc, "/nonexistent")
            self.assertEqual(cm.exception.code, code, doc if isinstance(doc, str) else code)

    def refused(self, wh, **kw):
        with self.assertRaises(E.EngineRefused) as cm:
            E.execute(_doc(**kw), wh)
        return cm.exception.code

    def test_tampered_capture_refused_with_code_and_cli_exit_2(self):
        with TemporaryDirectory() as td:
            wh = _wh(td)
            (wh / "schedules" / "s.csv").write_text(SCHED + "x\n")
            self.assertEqual(self.refused(wh), "NFL_CAPTURE_REJECTED")
            (Path(td) / "doc.json").write_text(json.dumps(_doc()))
            args = ["--wh", str(wh), "--out", str(Path(td) / "o.json"), "--doc"]
            self.assertEqual(E.main(args + [str(Path(td) / "doc.json")]), 2)
            (Path(td) / "bad.json").write_text("{")
            self.assertEqual(E.main(args + [str(Path(td) / "bad.json")]), 2)
            self.assertFalse((Path(td) / "o.json").exists())

    def test_missing_history_and_malformed_board_refused(self):
        with TemporaryDirectory() as td:
            wh = _wh(td)            # schedule only: no play-by-play
            self.assertEqual(self.refused(wh), "NFL_NO_DATA")
            self.assertEqual(self.refused(wh, games_csv=GAMES + "PHI\n"), "NFL_GAMES_FORMAT")
            self.assertEqual(self.refused(wh, games_csv="a,b\n1,2\n"), "NFL_GAMES_HEADER")

    def test_swapped_prop_columns_refused(self):
        # The started-game filter reads the team by position: this header priced a started game's prop.
        with TemporaryDirectory() as td:
            self.assertEqual(self.refused(_wh(td), props_csv="team,player,market,line,price_over,price_under\n"
                                          "PHI,A B,rec yds,50.5,-110,-110\n"), "NFL_PROPS_HEADER")

    def test_warehouse_and_engine_faults_are_not_blamed_on_the_board(self):
        with TemporaryDirectory() as td:
            wh = _wh(td)
            with mock.patch.object(E, "_schedule", side_effect=KeyError("x")):
                self.assertEqual(self.refused(wh), "NFL_ENGINE_ERROR")
            with mock.patch.object(E, "code_hashes", side_effect=FileNotFoundError):
                self.assertEqual(self.refused(wh), "NFL_ENGINE_FILE_MISSING")
            (wh / "receipts.jsonl").write_text("{not json\n")
            self.assertEqual(self.refused(wh), "NFL_WAREHOUSE_RECEIPTS_INVALID")

    def test_code_changed_on_disk_after_load_is_refused(self):
        changed = dict(E.LOADED_CODE, **{"research/nfl_drive_sim/drive_sim.py": "0" * 64})
        with TemporaryDirectory() as td, mock.patch.object(E, "code_hashes", lambda: changed):
            self.assertEqual(self.refused(_wh(td)), "NFL_ENGINE_CODE_CHANGED")

    def test_missing_warehouse(self):
        with TemporaryDirectory() as td:
            with self.assertRaises(E.EngineRefused) as cm:
                E.execute(_doc(), td)
        self.assertEqual(cm.exception.code, "NFL_WAREHOUSE_MISSING")

    def test_never_uses_the_other_engine(self):
        src = Path(E.__file__).read_text()
        code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("import runit_nfl", code)
        self.assertNotIn("runit_nfl as", code)
        saved = sys.modules.pop("runit_nfl", None)   # other tests in the suite may have loaded it
        try:
            with TemporaryDirectory() as td:
                with self.assertRaises(E.EngineRefused):
                    E.execute(_doc(), td)
                with mock.patch.object(E._load("d2_board", "research/nfl_drive_sim/d2_board.py"),
                                       "engine_sims", _fake_engine_sims):
                    E.execute(_doc(), _wh(td))
            self.assertNotIn("runit_nfl", sys.modules)
        finally:
            if saved is not None:
                sys.modules["runit_nfl"] = saved


if __name__ == "__main__":
    unittest.main()
