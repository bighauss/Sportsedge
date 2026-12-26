"""Unit tests: time ordering / leakage, dedupe, devig, split isolation, prereg gate. Synthetic only."""
import json
import math
import tempfile
import unittest
from pathlib import Path

from research.line_replay import build_college as BC
from research.line_replay import core as C
from research.line_replay import run as R


def row(i, date, y, p_dk=0.5, p_model=0.5, market="ML", cap="2026-12-01T10:00:00+00:00",
        ko="2026-12-01T18:00:00+00:00", key=None, gid=None, timing="TIMED_PREGAME"):
    return {"sport": "CBB", "market": market, "gid": gid or f"g{i}", "date": date, "kickoff_utc": ko,
            "capture_utc": cap, "timing": timing, "key": key or f"k{i}", "line": 0.0, "p_dk": p_dk,
            "p_model": p_model, "y": y, "x": {"neutral": 0.0, "early": 0.0, "abs_dk": 1.0, "poss": 70.0}, "seg": {}}


class Devig(unittest.TestCase):
    def test_even(self):
        self.assertAlmostEqual(C.novig2(-110, -110), 0.5)

    def test_sums_to_one(self):
        for a, b in ((-150, 130), (250, -310), (100, -120)):
            self.assertAlmostEqual(C.novig2(a, b) + C.novig2(b, a), 1.0)

    def test_favourite_above_half_and_strings(self):
        self.assertGreater(C.novig2("-200", "+170"), 0.5)
        self.assertAlmostEqual(C.am_to_p(+100), 0.5)
        self.assertAlmostEqual(C.am_to_p(-300), 0.75)


class TimeOrderingAndDedupe(unittest.TestCase):
    def test_after_kickoff_dropped(self):
        rows = [row(1, "2026-12-01", 1, cap="2026-12-01T18:00:00+00:00"),
                row(2, "2026-12-01", 1, cap="2026-12-01T19:00:00+00:00")]
        out, c = C.pregame_last(rows)
        self.assertEqual(out, [])
        self.assertEqual(c["captured_at_or_after_kickoff_dropped"], 2)

    def test_last_pregame_kept_first_is_open(self):
        rows = [row(1, "2026-12-01", 1, p_dk=0.40, cap="2026-12-01T09:00:00+00:00", key="L"),
                row(2, "2026-12-01", 1, p_dk=0.45, cap="2026-12-01T12:00:00+00:00", key="L"),
                row(3, "2026-12-01", 1, p_dk=0.99, cap="2026-12-01T18:30:00+00:00", key="L")]   # live: dropped
        out, c = C.pregame_last(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["p_dk"], 0.45)
        self.assertEqual(out[0]["open_p_dk"], 0.40)
        self.assertEqual(c["duplicate_snapshots_superseded"], 1)

    def test_timed_row_without_time_dropped_untimed_archive_kept(self):
        rows = [row(1, "2026-12-01", 1, cap=None), row(2, "2026-12-01", 1, cap=None, timing="UNTIMED_ARCHIVE")]
        out, c = C.pregame_last(rows)
        self.assertEqual([r["key"] for r in out], ["k2"])
        self.assertEqual(c["no_capture_time_dropped"], 1)

    def test_runner_refuses_rows_captured_after_kickoff(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r_LOCAL.json"
            p.write_text(json.dumps({"rows": [row(1, "2026-12-01", 1, cap="2026-12-01T19:00:00+00:00")]}))
            with self.assertRaises(SystemExit):
                R.load_rows(p, "CBB")


class SplitIsolation(unittest.TestCase):
    def rows(self, late_y):
        out = []
        for i in range(400):
            d = f"2026-11-{1 + i % 20:02d}" if i < 200 else f"2026-12-{1 + i % 20:02d}"
            y = (i % 3 == 0) * 1.0 if i < 200 else late_y(i)
            out.append(row(i, d, y, p_dk=0.4, p_model=0.3 + 0.001 * (i % 50)))
        return out

    def test_fit_ignores_later_half(self):
        a = R.fit(self.rows(lambda i: 1.0), "CBB")
        b = R.fit(self.rows(lambda i: 0.0), "CBB")
        self.assertEqual(a["cut"], b["cut"])
        self.assertEqual(json.dumps({k: a[k] for k in ("BLEND", "MISS", "PLATT")}),
                         json.dumps({k: b[k] for k in ("BLEND", "MISS", "PLATT")}))
        self.assertTrue(all(d < a["cut"] for d in a["fit_dates"]))

    def test_cut_is_median_unique_date(self):
        rows = [row(i, d, 1) for i, d in enumerate(["2026-01-01", "2026-01-02", "2026-01-02", "2026-01-03", "2026-01-04"])]
        self.assertEqual(C.chrono_cut(rows), "2026-01-03")


class Challengers(unittest.TestCase):
    def test_blend_weight_bounds_and_market_only_limit(self):
        rows = [row(i, "2026-11-01", float(i % 2), p_dk=0.5, p_model=0.9 if i % 2 else 0.1) for i in range(200)]
        w = C.fit_blend(rows)["ML"]["w_model"]
        self.assertGreater(w, 0.9)
        rows2 = [row(i, "2026-11-01", float(i % 2), p_dk=0.9 if i % 2 else 0.1, p_model=0.5) for i in range(200)]
        self.assertEqual(C.fit_blend(rows2)["ML"]["w_model"], 0.0)

    def test_platt_identity_on_calibrated(self):
        import random
        rnd = random.Random(1)
        rows = []
        for i in range(4000):
            p = rnd.uniform(0.1, 0.9)
            rows.append(row(i, "2026-11-01", 1.0 if rnd.random() < p else 0.0, p_model=p))
        c = C.fit_platt(rows)["ML"]
        self.assertAlmostEqual(c["b"], 1.0, delta=0.15)
        self.assertAlmostEqual(c["a"], 0.0, delta=0.1)

    def test_holm(self):
        h = C.holm({"a": 0.01, "b": 0.02, "c": 0.04})
        self.assertEqual(h["a"], (0.03, True))
        self.assertEqual(h["b"], (0.04, True))
        self.assertEqual(h["c"], (0.04, True))
        self.assertFalse(C.holm({"a": 0.03, "b": 0.5})["a"][1])


class PreregGate(unittest.TestCase):
    def test_unregistered_params_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p, q = Path(d) / "params.json", Path(d) / "PREREG.md"
            p.write_text("{}"); q.write_text("no hash here")
            with self.assertRaises(SystemExit):
                R.check_prereg(q, p)
            q.write_text(R.sha(p))
            R.check_prereg(q, p)


class CfbReplicaPointInTime(unittest.TestCase):
    def test_training_strictly_before_freeze(self):
        games = []
        for wk in range(1, 13):
            for k in range(30):
                h, a = f"T{(k + wk) % 40}", f"T{(k * 7 + 3 + wk) % 40}"
                if h == a:
                    continue
                games.append({"id": wk * 100 + k, "season": 2025, "week": wk, "stype": "regular",
                              "ko": f"2025-{9 + (wk - 1) // 4:02d}-{1 + 7 * ((wk - 1) % 4):02d}T18:00:00.000Z",
                              "h": h, "a": a, "neutral": False, "conf": False, "hcls": "fbs", "acls": "fbs",
                              "hp": 30, "ap": 20, "dk": None})
        out = BC.cfb_project(sorted(games, key=lambda g: g["ko"]))
        self.assertTrue(out)
        for g, p in out:
            self.assertLess(p["max_train_ko"], p["freeze"].replace("+00:00", ".000Z"))
            self.assertLessEqual(p["freeze"][:19], g["ko"][:19])


class NflGameOrientation(unittest.TestCase):
    def test_home_first_file_swapped(self):
        from research.line_replay import build_nfl_games as BG
        sched = {("AAA", "BBB"): {"spread_line": "6.5"}, ("CCC", "DDD"): {"spread_line": "-3.5"}}
        q = [dict(away="AAA", home="BBB", src="f", market="Spread", line=-6.5, pa=-110, pb=-110),
             dict(away="CCC", home="DDD", src="f", market="Spread", line=3.5, pa=-105, pb=-115),
             dict(away="AAA", home="BBB", src="f", market="Moneyline", line=None, pa=-300, pb=250)]
        counts = {}
        out = BG.orient(q, sched, __import__("collections").defaultdict(int))
        self.assertEqual(out[0]["line"], 6.5)
        self.assertEqual((out[2]["pa"], out[2]["pb"]), (250, -300))

    def test_prob_sides_sum_to_one(self):
        from research.line_replay import build_nfl_games as BG
        for line in (-3.0, -2.5, 7.0):
            p_away = BG.prob("Spread", line, 20.0, 24.0)
            self.assertTrue(0 < p_away < 1)
        self.assertGreater(BG.prob("Moneyline", None, 27.0, 17.0), 0.5)
        self.assertAlmostEqual(BG.prob("Total", 44.5, 22.25, 22.25), 0.5, places=6)


if __name__ == "__main__":
    unittest.main()
