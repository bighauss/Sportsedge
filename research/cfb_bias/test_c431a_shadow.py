"""C431-A shadow log: the runner's outputs stay identical, and the logged challenger equals c431a."""
import contextlib
import copy
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "models" / "cfb"))
sys.path.insert(0, str(HERE))
import cfb_run_it as R  # noqa: E402
import c431a as C  # noqa: E402
import c431a_shadow as S  # noqa: E402
import test_cfb_run_it as TR  # noqa: E402

NOW = "2026-12-18T15:00:00+00:00"


def fixture():
    fx = TR.fixture()
    for g in fx["games"]:
        g["homeClassification"] = g["awayClassification"] = "fbs"
        g.setdefault("season", 2026)
        if g.get("completed"):
            g["homePoints"], g["awayPoints"] = 31, 21   # filler games: 26 points per team
    fx["games"][0]["startDate"] = "2026-12-19T20:30:00Z"
    fx["games"][1]["startDate"] = "2026-12-19T16:00:00Z"
    return fx


INTAKE = {"captured": "fixture", "injuries": [], "lines": [
    dict(TR.INTAKE["lines"][0]),
    {"awayTeam": "LSU", "homeTeam": "Tennessee", "spread": 1.5, "spreadHomeOdds": -115,
     "spreadAwayOdds": -105, "homeMoneyline": -105, "awayMoneyline": -115}], "props": []}


def history(n=150, bias=4.0, season=2026):
    start = dt.datetime(2026, 9, 1, 18, tzinfo=dt.timezone.utc)
    return [{"season": season, "kickoff_utc": (start + dt.timedelta(hours=i)).isoformat(),
             "home_classification": "fbs", "away_classification": "fbs",
             "c1_total": 50.0 + bias + (i % 3), "final_total": 50.0 + (i % 3)} for i in range(n)]


def _pop_run_id(doc):
    """Remove the runner's per-run random id (one per run) and return it."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            if "run_id" in o:
                found.append(o.pop("run_id"))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(doc)
    return found


class Shadow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "i.json").write_text(json.dumps(INTAKE))
        (self.d / "fx.json").write_text(json.dumps(fixture()))
        (self.d / "h.json").write_text(json.dumps(history()))

    def tearDown(self):
        self.tmp.cleanup()

    def runner_args(self, out):
        return [str(self.d / "i.json"), "--season", "2026", "--out", str(self.d / out),
                "--fixture", str(self.d / "fx.json"), "--now", NOW]

    def shadow(self, out="o", hist="h.json", shadow_dir="s"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = S.main(["--history", str(self.d / hist), "--shadow-dir", str(self.d / shadow_dir), "--"]
                        + self.runner_args(out))
        logs = sorted((self.d / shadow_dir).glob("*.json")) if (self.d / shadow_dir).exists() else []
        return rc, [json.loads(p.read_text()) for p in logs]

    def test_runner_outputs_are_identical_with_and_without_the_shadow(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(R.main(self.runner_args("plain")), 0)
        rc, logs = self.shadow(out="shadowed")
        self.assertEqual(rc, 0)
        self.assertEqual(len(logs), 1)
        for name in ("cfb_card.md", "receipts.json"):
            self.assertEqual((self.d / "plain" / name).read_bytes(), (self.d / "shadowed" / name).read_bytes(), name)
        # The runner stamps a fresh random run_id on every run; everything else must match byte for byte.
        plain, shadowed = (json.loads((self.d / o / "cfb_run_it.json").read_text()) for o in ("plain", "shadowed"))
        self.assertNotEqual(_pop_run_id(plain), _pop_run_id(shadowed))
        self.assertEqual(plain, shadowed)

    def test_logged_challenger_equals_c431a_on_the_runners_own_game_and_context(self):
        rc, (log,) = self.shadow()
        fx = fixture()
        now = dt.datetime.fromisoformat(NOW)
        card, projs, _, ctx = R.run(INTAKE, copy.deepcopy(fx), now, lambda *_: fx["_weather"])
        game = next(g for g in fx["games"] if g["id"] == 1)
        frozen = next(p for p in projs if p["game"]["id"] == 1)
        ppg = C.pit_ppg(fx["games"], now)
        self.assertEqual(ppg, 26.0)
        expected = C.apply(frozen, C.c1_project(game, ctx, ppg), C.recentre_offset(history(), now, 2026))
        row = next(r for r in log["rows"] if r["game_id"] == 1)
        self.assertAlmostEqual(row["frozen"]["total"], frozen["total"])
        self.assertAlmostEqual(row["c431a"]["total"], expected["total"])
        self.assertAlmostEqual(row["c431a"]["b"], 4.0)
        self.assertEqual(row["c431a"]["b_n"], 150)
        self.assertEqual(row["dk"], {"overUnder": 36.5, "overOdds": -110, "underOdds": -110})
        self.assertAlmostEqual(row["p_over"]["frozen"], R.M.pgt(frozen["total"], 36.5, R.M.SD_TOTAL))
        self.assertAlmostEqual(row["p_over"]["c431a"], R.M.pgt(expected["total"], 36.5, R.M.SD_TOTAL))
        self.assertAlmostEqual(row["p_over"]["dk_novig"], 0.5)
        self.assertEqual(row["input_sha256"], frozen["input_sha256"])
        self.assertEqual(log["pit_ppg"], 26.0)

    def test_fixture_runs_never_count_and_missing_prices_are_logged(self):
        _, (log,) = self.shadow()
        self.assertFalse(log["live_run"])
        by_id = {r["game_id"]: r for r in log["rows"]}
        self.assertEqual(by_id[1]["status"], "NOT_COUNTED")
        self.assertEqual(by_id[1]["not_counted_reasons"], ["NOT_LIVE_RUN"])
        self.assertIn("NO_PRICE", by_id[2]["not_counted_reasons"])
        self.assertIsNone(by_id[2]["dk"])

    def test_short_history_is_a_logged_refusal_not_a_guess(self):
        (self.d / "short.json").write_text(json.dumps(history(n=149)))
        rc, (log,) = self.shadow(hist="short.json")
        self.assertEqual(rc, 0)
        row = next(r for r in log["rows"] if r["game_id"] == 1)
        self.assertIsNone(row["c431a"])
        self.assertTrue(any(x.startswith("C431A_HISTORY_SHORT") for x in row["not_counted_reasons"]))

    def test_log_hash_seals_the_body_and_a_log_is_never_overwritten(self):
        rc, (log,) = self.shadow()
        body = {k: v for k, v in log.items() if k != "log_sha256"}
        self.assertEqual(log["log_sha256"], S._sha(S._canon(body)))
        rc2, logs = self.shadow(out="o2")
        self.assertEqual(rc2, 2)
        self.assertEqual(len(logs), 1)

    def test_observers_are_removed_after_the_run(self):
        before = (R.run, R.M.run_game, R.M.price_game)
        self.shadow()
        self.assertEqual((R.run, R.M.run_game, R.M.price_game), before)
        obs = S.Observer([])
        with self.assertRaises(RuntimeError):
            with obs.active():
                raise RuntimeError("boom")
        self.assertEqual((R.run, R.M.run_game, R.M.price_game), before)

    def test_recheck_and_ledger_modes_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            rc = S.main(["--history", str(self.d / "h.json"), "--shadow-dir", str(self.d / "s"), "--",
                         "--recheck", "--out", str(self.d / "o")])
        self.assertEqual(rc, 2)
        self.assertFalse((self.d / "s").exists())


class Eligibility(unittest.TestCase):
    def rec(self, start, home_cls="fbs"):
        g = {"id": 9, "season": 2026, "startDate": start, "homeClassification": home_cls,
             "awayClassification": "fbs"}
        pj = {"home": "H", "away": "A", "total": 60.0, "pts_home": 31.0, "pts_away": 29.0, "margin": 2.0}
        ch = {"total": 55.0}
        return {"game": g, "proj": pj, "challenger": ch, "refused": None,
                "line": {"overUnder": 57.5, "overOdds": -110, "underOdds": -110}}

    def test_live_future_fbs_priced_row_is_pending_external_freeze(self):
        pred = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
        row = S.shadow_row(self.rec("2026-12-19T20:00:00Z"), pred, live=True)
        self.assertEqual(row["status"], "PENDING_EXTERNAL_FREEZE")
        self.assertEqual(row["not_counted_reasons"], [])

    def test_backfill_and_pre_registration_rows_never_count(self):
        pred = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
        late = S.shadow_row(self.rec("2026-12-18T15:00:00Z"), pred, live=True)
        self.assertIn("KICKOFF_NOT_AFTER_PREDICTION", late["not_counted_reasons"])
        old = S.shadow_row(self.rec("2026-12-12T20:00:00Z"), dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc), True)
        self.assertIn("KICKOFF_BEFORE_REGISTRATION", old["not_counted_reasons"])
        fcs = S.shadow_row(self.rec("2026-12-19T20:00:00Z", home_cls="fcs"), pred, live=True)
        self.assertIn("NOT_FBS_VS_FBS", fcs["not_counted_reasons"])

    def test_a_blocked_runner_never_counts(self):
        pred = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
        row = S.shadow_row(self.rec("2026-12-19T20:00:00Z"), pred, live=True, runner_ok=False)
        self.assertEqual(row["status"], "NOT_COUNTED")
        self.assertEqual(row["not_counted_reasons"], ["RUNNER_DID_NOT_COMPLETE"])
        obs = S.Observer([])
        obs.prediction_utc = pred
        obs.games = {9: self.rec("2026-12-19T20:00:00Z")}
        with tempfile.TemporaryDirectory() as d:
            log = S.build_log(obs, "h", ["x"], 2, d, live=True)
        self.assertEqual(log["rows"][0]["not_counted_reasons"], ["RUNNER_DID_NOT_COMPLETE"])

    def test_kickoff_without_offset_is_logged_not_raised(self):
        pred = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
        row = S.shadow_row(self.rec("2026-12-19T20:00:00"), pred, live=True)
        self.assertEqual(row["not_counted_reasons"], ["KICKOFF_TIME_INVALID"])
        self.assertEqual(row["kickoff_utc"], "2026-12-19T20:00:00")


if __name__ == "__main__":
    unittest.main()
