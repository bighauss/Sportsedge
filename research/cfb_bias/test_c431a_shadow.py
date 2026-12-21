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
from unittest import mock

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
    start = dt.datetime(2026, 10, 1, 18, tzinfo=dt.timezone.utc)
    fx["games"] += [{"id": 9000 + i, "season": 2026, "week": 5, "completed": True, "homeTeam": f"X{i}",
                     "awayTeam": f"Y{i}", "homeClassification": "fbs", "awayClassification": "fbs",
                     "startDate": (start + dt.timedelta(hours=i)).isoformat(), "homePoints": 31, "awayPoints": 21}
                    for i in range(150)]
    fx["games"][0]["startDate"] = "2026-12-19T20:30:00Z"
    fx["games"][1]["startDate"] = "2026-12-19T16:00:00Z"
    return fx


INTAKE = {"captured": "fixture", "injuries": [], "lines": [
    dict(TR.INTAKE["lines"][0]),
    {"awayTeam": "LSU", "homeTeam": "Tennessee", "spread": 1.5, "spreadHomeOdds": -115,
     "spreadAwayOdds": -105, "homeMoneyline": -105, "awayMoneyline": -115}], "props": []}


def history(bias=4.0, drop=0):
    done = [g for g in fixture()["games"] if g.get("completed")]
    return {"rows": [{"game_id": g["id"], "c1_total": 52.0 + bias} for g in done[:len(done) - drop]], "games": []}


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
        expected = C.apply(frozen, C.c1_project(game, ctx, ppg), C.recentre_offset(history()["rows"], fx["games"], now, 2026))
        row = next(r for r in log["rows"] if r["game_id"] == 1)
        self.assertAlmostEqual(row["frozen"]["total"], frozen["total"])
        self.assertAlmostEqual(row["c431a"]["total"], expected["total"])
        self.assertAlmostEqual(row["c431a"]["b"], 4.0)
        self.assertEqual(row["c431a"]["b_n"], 150)
        self.assertEqual(row["dk"], {"overUnder": 36.5, "overOdds": -110, "underOdds": -110})
        self.assertAlmostEqual(row["p_over"]["frozen"], R.M.pgt(frozen["total"], 36.5, R.M.SD_TOTAL))
        self.assertAlmostEqual(row["p_over"]["c431a"], R.M.pgt(expected["total"], 36.5, R.M.SD_TOTAL))
        self.assertAlmostEqual(row["p_over"]["dk_novig"], 0.5)
        self.assertEqual(row["frozen"]["input_sha256"], frozen["input_sha256"])
        self.assertEqual(log["pit_ppg"], 26.0)

    def test_fixture_runs_never_count_and_missing_prices_are_logged(self):
        _, (log,) = self.shadow()
        self.assertFalse(log["live_run"])
        by_id = {r["game_id"]: r for r in log["rows"]}
        self.assertEqual(by_id[1]["status"], "NOT_COUNTED")
        self.assertEqual(by_id[1]["not_counted_reasons"], ["NOT_LIVE_RUN"])
        self.assertIn("NO_PRICE", by_id[2]["not_counted_reasons"])
        self.assertIsNone(by_id[2]["dk"])

    def test_card_is_unchanged_by_any_challenger_failure(self):
        with contextlib.redirect_stdout(io.StringIO()):
            R.main(self.runner_args("plain"))
        want = (self.d / "plain" / "cfb_card.md").read_bytes()
        for i, (bad, code) in enumerate((
                (history(drop=1), "C431A_HISTORY_MISSING_GAMES"),
                ({"rows": [None], "games": []}, "C431A_HISTORY_ROW_INVALID"),
                ({"rows": history()["rows"], "games": [None]}, "C431A_ERROR: AttributeError"))):
            with self.subTest(code=code):
                (self.d / "bad.json").write_text(json.dumps(bad))
                rc, logs = self.shadow(out=f"o{i}", hist="bad.json", shadow_dir=f"s{i}")
                self.assertEqual((rc, (self.d / f"o{i}" / "cfb_card.md").read_bytes()), (0, want))
                row = next(r for r in logs[0]["rows"] if r["game_id"] == 1)
                self.assertIsNone(row["c431a"])
                self.assertTrue(any(x.startswith(code) for x in row["not_counted_reasons"]), row)
        with mock.patch.object(C, "pit_ppg", side_effect=ZeroDivisionError):
            rc, _ = self.shadow(out="oz", shadow_dir="sz")
        self.assertEqual((rc, (self.d / "oz" / "cfb_card.md").read_bytes()), (0, want))

    def test_every_upcoming_fbs_game_of_the_capture_has_one_row(self):
        fx = fixture()
        extra = dict(fx["games"][0], id=77, homeTeam="Nowhere", awayTeam="Elsewhere")
        fcs = dict(extra, id=78, homeClassification="fcs")
        tbd = dict(extra, id=79, homeTeam="Later", startTimeTBD=True)
        fx["games"] += [extra, fcs, tbd]
        (self.d / "fx.json").write_text(json.dumps(fx))
        _, (log,) = self.shadow()
        rows = {r["game_id"]: r for r in log["rows"]}
        self.assertEqual(set(rows), {1, 2, 77, 79})
        self.assertEqual(rows[77]["not_counted_reasons"], ["NOT_LIVE_RUN", "NO_PRICE", "NOT_PROJECTED"])
        self.assertIn("KICKOFF_TIME_TBD", rows[79]["not_counted_reasons"])

    def test_duplicate_game_id_still_writes_a_log_that_says_why(self):
        fx = fixture()
        fx["games"].append(dict(fx["games"][0], homeTeam="Nowhere", awayTeam="Elsewhere"))
        (self.d / "fx.json").write_text(json.dumps(fx))
        _, (log,) = self.shadow()
        self.assertEqual((log["rows"], log["capture_error"]), ([], "C431A_GAME_ID_MISSING_OR_DUPLICATE"))

    def test_owner_excluded_team_keeps_its_dk_total(self):
        doc = copy.deepcopy(INTAKE)
        doc["lines"][1].update(overUnder=48.5, overOdds=-110, underOdds=-110)
        (self.d / "i.json").write_text(json.dumps(doc))
        _, (log,) = self.shadow()
        row = next(r for r in log["rows"] if r["game_id"] == 2)     # LSU @ Tennessee: never a play
        self.assertEqual((row["dk"]["overUnder"], row["not_counted_reasons"]), (48.5, ["NOT_LIVE_RUN"]))

    def test_abbreviated_or_unknown_runner_flags_are_refused(self):
        for flag in ("--fixt", "--no", "--fixt=x", "--no-quarantine-unsupported"):
            with self.subTest(flag=flag), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(S.main(["--history", str(self.d / "h.json"), "--shadow-dir", str(self.d / "s"),
                                         "--", str(self.d / "i.json"), flag, "x"]), 2)

    def test_log_hash_seals_the_body_and_a_log_is_never_overwritten(self):
        rc, (log,) = self.shadow()
        body = {k: v for k, v in log.items() if k != "log_sha256"}
        self.assertEqual(log["log_sha256"], S._sha(S._canon(body)))
        rc2, logs = self.shadow(out="o2")
        self.assertEqual(rc2, 2)
        self.assertEqual(len(logs), 1)

    def test_observers_are_removed_after_the_run(self):
        before = (R.run, R.M.run_game)
        self.shadow()
        self.assertEqual((R.run, R.M.run_game), before)
        obs = S.Observer([])
        with self.assertRaises(RuntimeError):
            with obs.active():
                raise RuntimeError("boom")
        self.assertEqual((R.run, R.M.run_game), before)

    def test_recheck_and_ledger_modes_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            rc = S.main(["--history", str(self.d / "h.json"), "--shadow-dir", str(self.d / "s"), "--",
                         "--recheck", "--out", str(self.d / "o")])
        self.assertEqual(rc, 2)
        self.assertFalse((self.d / "s").exists())


class Eligibility(unittest.TestCase):
    PRED = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
    LINE = {"awayTeam": "A", "homeTeam": "H", "overUnder": 57.5, "overOdds": -110, "underOdds": -110}

    def reasons(self, start="2026-12-19T20:00:00Z", pred=PRED, lines=None, rec=True, withheld=(), **kw):
        g = {"id": 9, "season": 2026, "startDate": start, "homeTeam": "H", "awayTeam": "A"}
        r = {"proj": {"total": 60.0, "pts_home": 31.0, "pts_away": 29.0, "margin": 2.0},
             "challenger": {"total": 55.0}, "refused": None} if rec else None
        row = S.shadow_row(g, r, [self.LINE] if lines is None else lines, withheld, pred, True, **kw)
        self.assertEqual(row["status"], "NOT_COUNTED" if row["not_counted_reasons"] else "PENDING_EXTERNAL_FREEZE")
        return row["not_counted_reasons"]

    def test_live_future_priced_row_is_pending(self):
        self.assertEqual(self.reasons(), [])

    def test_each_disqualifier_is_named(self):
        early = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
        for kw, want in (
                ({"start": "2026-12-18T15:00:00Z"}, ["KICKOFF_NOT_AFTER_PREDICTION"]),
                ({"start": "2026-12-12T20:00:00Z", "pred": early}, ["KICKOFF_BEFORE_REGISTRATION"]),
                ({"start": "2026-12-19T20:00:00"}, ["KICKOFF_TIME_INVALID"]),
                ({"runner_ok": False}, ["RUNNER_DID_NOT_COMPLETE"]),
                ({"lines": []}, ["NO_PRICE"]),
                ({"lines": [self.LINE] * 2}, ["DUPLICATE_INTAKE_GAME"]),
                ({"lines": [dict(self.LINE, overOdds="x")]}, ["INVALID_PRICE"]),
                ({"rec": False, "withheld": [("A @ H", "weather forecast unavailable")]},
                 ["NOT_PROJECTED: weather forecast unavailable"])):
            with self.subTest(want=want):
                self.assertEqual(self.reasons(**kw), want)

    def test_line_matching_uses_id_then_names_and_reports_the_rest(self):
        gs = [{"id": 1, "awayTeam": "Miami", "homeTeam": "Utah"}, {"id": 2, "awayTeam": "Ohio", "homeTeam": "LSU"}]
        lines = [{"awayTeam": "?", "homeTeam": "?", "cfbd_game_id": 2}, {"awayTeam": "Miami FL", "homeTeam": "Utah"},
                 {"awayTeam": "Utah", "homeTeam": "Miami"}]
        got, unmatched = S.match_lines(lines, gs)
        self.assertEqual((got, unmatched), ({2: [lines[0]], 1: [lines[1]]}, ["Utah @ Miami"]))


if __name__ == "__main__":
    unittest.main()
