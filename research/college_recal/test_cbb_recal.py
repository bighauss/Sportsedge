"""CBB recalibration (PREREG.md). PAPER / 0u.

Synthetic fixtures only: they test time ordering, leakage guards and arithmetic, never an edge.
"""
import copy, json, math, os, random, sys, tempfile, unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_recal as C  # noqa: E402


def synth_games(n_teams=24, days=36, start="2026-11-01", seed=3):
    rng = random.Random(seed)
    teams = list(range(1, n_teams + 1))
    strength = {t: rng.gauss(0, 6) for t in teams}
    pace = {t: rng.gauss(70, 3) for t in teams}
    out, gid = [], 1000
    d0 = date.fromisoformat(start)
    for k in range(days):
        day = (d0 + timedelta(days=k)).isoformat()
        rng.shuffle(teams)
        for i in range(0, n_teams - 1, 2):
            h, a = teams[i], teams[i + 1]
            neutral = rng.random() < 0.2
            poss = (pace[h] + pace[a]) / 2 + rng.gauss(0, 3)
            m = strength[h] - strength[a] + (0 if neutral else 3.5) + rng.gauss(0, 10)
            t = 2 * poss * 1.03 + rng.gauss(0, 15)
            hp, ap = int(round((t + m) / 2)), int(round((t - m) / 2))
            dk = (-(strength[h] - strength[a] + (0 if neutral else 3.5)), round(2 * poss * 1.03))
            out.append({"id": gid, "tip": day + "T23:00:00Z", "day": day, "h": h, "a": a, "hp": hp, "ap": ap,
                        "poss": poss, "neutral": neutral, "dk": dk})
            gid += 1
    return out


FIRST, HOLD = "2026-11-09", "2026-11-29"


class TimeOrdering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = synth_games()
        cls.ml = {g["id"]: (-150, 130) for g in cls.games}
        cls.rows = C.build_rows(cls.games, cls.ml, first=FIRST)

    def test_every_row_uses_only_earlier_finals(self):
        self.assertTrue(self.rows)
        for r in self.rows:
            self.assertLess(r["max_train_day"], r["freeze"])
            self.assertLessEqual(r["freeze"], r["day"])
            self.assertLess((date.fromisoformat(r["day"]) - date.fromisoformat(r["freeze"])).days, C.S.STEP_DAYS)

    def test_future_outcomes_do_not_move_past_projections(self):
        """Tampering with every final on/after a cut must leave projections before it unchanged."""
        cut = "2026-11-21"
        g2 = copy.deepcopy(self.games)
        for g in g2:
            if g["day"] >= cut:
                g["hp"] += 40; g["ap"] -= 17; g["poss"] += 9
        r2 = C.build_rows(g2, self.ml, first=FIRST)
        before = lambda rs: [(r["id"], round(r["proj_total"], 9), round(r["proj_margin"], 9)) for r in rs if r["freeze"] < cut]
        self.assertEqual(before(self.rows), before(r2))
        # and the tamper is visible after the cut (the check is not vacuous)
        after = lambda rs: [round(r["proj_total"], 6) for r in rs if r["freeze"] > cut]
        self.assertNotEqual(after(self.rows), after(r2))

    def test_fit_refuses_holdout_rows(self):
        with self.assertRaises(ValueError):
            C.fit(self.rows, holdout_start=HOLD)

    def test_fit_ignores_holdout_outcomes(self):
        fit_rows, _ = C.split(self.rows, HOLD)
        p1 = C.fit(fit_rows, holdout_start=HOLD)
        rows2 = copy.deepcopy(self.rows)
        for r in rows2:
            if r["day"] >= HOLD:
                r["act_total"] += 99; r["act_margin"] -= 50
        p2 = C.fit(C.split(rows2, HOLD)[0], holdout_start=HOLD)
        self.assertEqual(json.dumps(p1, sort_keys=True), json.dumps(p2, sort_keys=True))

    def test_score_refuses_params_fit_into_holdout(self):
        fit_rows, _ = C.split(self.rows, HOLD)
        p = C.fit(fit_rows, holdout_start=HOLD)
        bad = dict(p, fit_days=[p["fit_days"][0], HOLD])
        with self.assertRaises(ValueError):
            C.score(self.rows, bad, holdout_start=HOLD)

    def test_score_runs_and_labels(self):
        fit_rows, _ = C.split(self.rows, HOLD)
        p = C.fit(fit_rows, holdout_start=HOLD)
        out = C.score(self.rows, p, holdout_start=HOLD)
        self.assertEqual(set(out["primary"]), {f"{c}_{k}" for c in C.CANDIDATES for k in C.TARGETS})
        for v in out["primary"].values():
            self.assertIn(v["verdict"], ("PASS", "FAIL"))
            self.assertGreaterEqual(v["holm_p"], v["baseline_minus_candidate_mae"]["p_two_sided"])

    def test_duplicate_ids_not_double_projected(self):
        ids = [r["id"] for r in self.rows]
        self.assertEqual(len(ids), len(set(ids)))


class Arithmetic(unittest.TestCase):
    def test_holm(self):
        self.assertEqual(C.holm([0.01, 0.04, 0.03, 0.5]), [0.04, 0.09, 0.09, 0.5])

    def test_cluster_boot_deterministic_and_brackets_mean(self):
        b = {f"d{i}": [random.Random(i).gauss(1, 2) for _ in range(5)] for i in range(40)}
        a1, a2 = C.cluster_boot(b, reps=500), C.cluster_boot(b, reps=500)
        self.assertEqual(a1, a2)
        self.assertLessEqual(a1["ci95"][0], a1["mean"]); self.assertGreaterEqual(a1["ci95"][1], a1["mean"])
        self.assertEqual(a1["clusters"], 40); self.assertEqual(a1["n"], 200)

    def test_novig_and_logloss(self):
        self.assertAlmostEqual(C.novig_home((-110, -110)), 0.5)
        p = C.novig_home((-200, 170))
        self.assertTrue(0.6 < p < 0.66)
        self.assertAlmostEqual(C.logloss(0.5, 1), math.log(2))

    def test_mkt_requires_price(self):
        p = {"MKT": {"w_total": 0.1, "w_margin": 0.0}}
        with self.assertRaises(ValueError):
            C.apply("MKT", p, {"dk_total": None, "proj_total": 140, "proj_margin": 3})

    def test_lin_neutral_gets_no_home_term(self):
        p = {"LIN": {"total_a": 10, "total_b": 0.9, "margin_b": 1.0, "margin_home_c": -4.0}}
        self.assertEqual(C.apply("LIN", p, {"proj_total": 100, "proj_margin": 2, "neutral": True})[1], 2)
        self.assertEqual(C.apply("LIN", p, {"proj_total": 100, "proj_margin": 2, "neutral": False})[1], -2)

    def test_prereg_sha_gate(self):
        with tempfile.TemporaryDirectory() as d:
            pp = os.path.join(d, "params.json"); open(pp, "w").write("{}")
            pr = os.path.join(d, "PREREG.md")
            open(pr, "w").write("params sha256: `" + "0" * 64 + "`")
            self.assertNotEqual(C.prereg_params_sha(pr), C.params_sha(pp))
            open(pr, "w").write("params sha256: `" + C.params_sha(pp) + "`")
            self.assertEqual(C.prereg_params_sha(pr), C.params_sha(pp))


if __name__ == "__main__":
    unittest.main()
