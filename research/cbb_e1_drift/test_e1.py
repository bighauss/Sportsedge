"""CBB-E1 challenger (prereg section 2). PAPER / 0u.

Synthetic fixtures only: they test arithmetic, time ordering, hostile inputs and the verdict
rule, never an edge.
"""
import copy, hashlib, json, math, os, random, sys, tempfile, unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e1 as E  # noqa: E402
import e1_screen as S  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FREEZE = "2026-12-21T00:00:00Z"


def z(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def prior(n, start, poss=70.0, pts=(75, 65), step_h=6, lag_h=3):
    t0 = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    return [{"possessions": poss, "home_points": pts[0], "away_points": pts[1],
             "tipoff_utc": z(t0 + timedelta(hours=step_h * i)),
             "final_captured_utc": z(t0 + timedelta(hours=step_h * i + lag_h))} for i in range(n)]


class Prereg(unittest.TestCase):
    def test_prereg_hash_and_fixed_params(self):
        with open(os.path.join(ROOT, E.PREREG), "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), E.PREREG_SHA256)
        self.assertEqual((E.RECENT_EFF_DAYS, E.MIN_RECENT_EFF_GAMES, E.P1.RECENT_DAYS), (21, 30, 14))
        self.assertEqual(S.BIAS_LIMIT, 0.75)


class RecentEfficiency(unittest.TestCase):
    def test_pooled_ppp_window_and_threshold(self):
        old = prior(40, "2026-11-01T00:00:00", pts=(80, 80))       # outside 21 days, PPP 80/70
        new = prior(30, "2026-12-05T00:00:00", pts=(70, 70))       # inside, PPP 1.0
        self.assertAlmostEqual(E.recent_league_ppp(old + new, FREEZE), 1.0)
        self.assertIsNone(E.recent_league_ppp(old + new[:29], FREEZE))
        self.assertAlmostEqual(E.season_league_ppp(old + new, FREEZE), (40 * 160 + 30 * 140) / (70 * 140.0))

    def test_window_boundary_is_inclusive_lower_exclusive_upper(self):
        lo = datetime(2026, 11, 30, tzinfo=timezone.utc)            # exactly freeze - 21d
        g = prior(30, "2026-12-01T00:00:00", pts=(70, 70))
        edge = [{"possessions": 70.0, "home_points": 140, "away_points": 140,
                 "tipoff_utc": z(lo), "final_captured_utc": z(lo + timedelta(hours=2))}]
        at_freeze = [{"possessions": 70.0, "home_points": 999, "away_points": 999,
                      "tipoff_utc": FREEZE, "final_captured_utc": FREEZE}]
        self.assertAlmostEqual(E.recent_league_ppp(g + edge + at_freeze, FREEZE), (30 * 140 + 280) / (31 * 140.0))

    def test_leakage_future_and_late_captured_finals_excluded(self):
        new = prior(30, "2026-12-10T00:00:00", pts=(70, 70))
        future = prior(30, "2026-12-21T01:00:00", pts=(120, 120))
        late = prior(30, "2026-12-20T00:00:00", pts=(120, 120), step_h=0, lag_h=48)  # tipped before, final after
        for extra in (future, late):
            self.assertAlmostEqual(E.recent_league_ppp(new + extra, FREEZE), 1.0)
            self.assertAlmostEqual(E.season_league_ppp(new + extra, FREEZE), 1.0)
        self.assertIsNone(E.season_league_ppp(future + late, FREEZE))

    def test_hostile_rows_fail_closed(self):
        base = prior(30, "2026-12-10T00:00:00")
        for bad in ({"possessions": 0}, {"possessions": -5}, {"possessions": float("nan")},
                    {"home_points": float("inf")}, {"away_points": -1}, {"possessions": "abc"}):
            rows = copy.deepcopy(base); rows[0].update(bad)
            with self.assertRaises(ValueError):
                E.recent_league_ppp(rows, FREEZE)
        rows = copy.deepcopy(base); rows[0]["tipoff_utc"] = "not-a-time"
        with self.assertRaises(ValueError):
            E.recent_league_ppp(rows, FREEZE)
        rows = copy.deepcopy(base); del rows[0]["home_points"]
        with self.assertRaises(KeyError):
            E.recent_league_ppp(rows, FREEZE)


class Rescale(unittest.TestCase):
    PROJ = {"home_points": 76.0, "away_points": 68.0, "possessions": 70.0, "hca_applied": 3.0}

    def test_identity_when_no_drift(self):
        r = E.rescale(self.PROJ, 70.0, 70.0, 1.05, 1.05)
        self.assertAlmostEqual(r["total"], 144.0); self.assertAlmostEqual(r["margin"], 8.0)

    def test_efficiency_scale_and_hca_kept(self):
        r = E.rescale(self.PROJ, 70.0, 70.0, 1.0, 1.1)
        self.assertAlmostEqual(r["eff_scale"], 1.1)
        self.assertAlmostEqual(r["home_points"] - 1.5, (76.0 - 1.5) * 1.1)
        self.assertAlmostEqual(r["away_points"] + 1.5, (68.0 + 1.5) * 1.1)
        self.assertEqual(r["hca_applied"], 3.0)

    def test_pace_and_efficiency_compose(self):
        r = E.rescale(self.PROJ, 70.0, 63.0, 1.0, 1.1)       # pace 0.9, eff 1.1
        p1 = E.P1.rescale(self.PROJ, 70.0, 63.0)
        self.assertAlmostEqual(r["pace_scale"], 0.9)
        self.assertAlmostEqual(r["total"], (p1["total"]) * 1.1)  # HCA cancels in the total
        self.assertAlmostEqual(r["possessions"], 63.0)

    def test_invalid_scales_raise(self):
        for args in ((70, 70, 0, 1), (70, 70, 1, None), (70, 70, float("nan"), 1),
                     (70, 70, 1, float("inf")), (70, 70, -1, 1), (0, 70, 1, 1), (70, float("inf"), 1, 1)):
            with self.assertRaises(ValueError):
                E.rescale(self.PROJ, *args)

    def test_project_status_codes(self):
        thin = prior(29, "2026-12-15T00:00:00")
        with self.assertRaisesRegex(ValueError, "NO_MODEL:RECENT_PACE_THIN"):
            E.project(self.PROJ, thin, FREEZE, 70.0)
        ok = prior(30, "2026-12-15T00:00:00", step_h=3)
        self.assertIn("eff_scale", E.project(self.PROJ, ok, FREEZE, 70.0))


def synth_season(seed=7, start=date(2025, 11, 3), days=110, teams=24, per_day=12):
    """Box-score + lines rows in CBBD shape; late-season efficiency rises while pace falls."""
    rng = random.Random(seed)
    strength = {t: rng.gauss(0, 6) for t in range(1, teams + 1)}
    boxes, lines, gid = [], [], 1000
    for k in range(days):
        d = start + timedelta(days=k)
        drift = k / days
        ts = list(strength); rng.shuffle(ts)
        for j in range(min(per_day, teams // 2)):
            h, a = ts[2 * j], ts[2 * j + 1]
            poss = 72 - 4 * drift + rng.gauss(0, 4)
            ppp = 1.0 + 0.06 * drift
            hp = max(30, int(round(poss * ppp + strength[h] / 2 + 1.5 + rng.gauss(0, 9))))
            ap = max(30, int(round(poss * ppp + strength[a] / 2 - 1.5 + rng.gauss(0, 9))))
            tip = "%sT%02d:00:00.000Z" % (d.isoformat(), 16 + j % 8)
            for t, o, pts, home in ((h, a, hp, True), (a, h, ap, False)):
                boxes.append({"gameId": gid, "teamId": t, "opponentId": o, "isHome": home,
                              "neutralSite": False, "startDate": tip,
                              "teamStats": {"possessions": poss, "points": {"total": pts}}})
            lines.append({"gameId": gid, "homeTeamId": h, "awayTeamId": a,
                          "lines": [{"provider": "Draft Kings", "spread": -(strength[h] - strength[a]) / 2,
                                     "overUnder": round(2 * poss * ppp) + 0.5}]})
            gid += 1
    return boxes, lines


class Screen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boxes, cls.lines = synth_season()
        cls.games = S.PS.load_games(cls.boxes, cls.lines)

    def _run(self, games):
        last = date.fromisoformat(max(g["day"] for g in games))
        return S.run(games, date(2025, 11, 24), date(2026, 1, 15), last)

    def test_full_denominator_and_statuses(self):
        fit, hold = self._run(self.games)
        n_test = sum(1 for g in self.games if g["day"] >= "2025-11-24")
        self.assertEqual(len(fit) + len(hold), n_test)          # every attempted game keeps a row
        self.assertTrue(all("status" in r for r in fit + hold))
        self.assertTrue(any(r["status"] == "PROJECTED" for r in hold))

    def test_leakage_future_results_do_not_change_earlier_projections(self):
        cut = "2026-01-20"
        tampered = copy.deepcopy(self.games)
        for g in tampered:
            if g["day"] >= cut:
                g["hp"], g["ap"], g["poss"] = g["hp"] + 40, g["ap"] + 40, g["poss"] + 15
        a = [r for r in sum(self._run(self.games), []) if r["g"]["day"] < cut and r["status"] == "PROJECTED"]
        b = [r for r in sum(self._run(tampered), []) if r["g"]["day"] < cut and r["status"] == "PROJECTED"]
        self.assertEqual(len(a), len(b))
        for x, y in zip(a, b):
            self.assertEqual(x["g"]["id"], y["g"]["id"])
            self.assertAlmostEqual(x["e1"]["total"], y["e1"]["total"], places=9)

    def test_project_window_rejects_misordered_inputs(self):
        g = sorted(self.games, key=lambda r: r["tip"])
        train, test = g[:300], g[300:320]
        freeze = test[0]["day"] + "T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "E1_LEAK:TRAIN"):
            S.project_window(train + test[:1], test, freeze)
        with self.assertRaisesRegex(ValueError, "E1_LEAK:TEST"):
            S.project_window([r for r in train if r["day"] < g[200]["day"]], train[250:260], test[0]["day"] + "T00:00:00Z")

    def test_hostile_boxes_dropped_and_counted(self):
        boxes = copy.deepcopy(self.boxes)
        boxes.append(copy.deepcopy(boxes[0]))                     # duplicate team row -> game dropped
        boxes[2]["teamStats"]["possessions"] = None               # missing possessions -> dropped
        boxes[4]["teamStats"]["possessions"] = 500                # implausible -> dropped
        games = S.PS.load_games(boxes, self.lines)
        self.assertEqual(len(games), len(self.games) - 3)
        self.assertEqual(len({b["gameId"] for b in boxes}), len(self.games))

    def test_reads_and_verdict_shape(self):
        fit, hold = self._run(self.games)
        fitp = [r for r in fit if r["status"] == "PROJECTED"]
        sd = {a: S.total_sd(fitp, a) for a in S.ARMS}
        r = S.reads(hold, sd)
        self.assertEqual(r["ou"]["dk_novig_benchmark"], "NO_DATA:CBBD_LINES_HAVE_NO_DK_OVER_UNDER_PRICES")
        lo, hi = r["e1_total_bias_ci"]["ci95"]
        self.assertLessEqual(lo, r["e1_total_bias_ci"]["point"]); self.assertLessEqual(r["e1_total_bias_ci"]["point"], hi)
        v, crit = S.verdict(r)
        self.assertIn(v, ("KILLED", "NOT_KILLED_INCOMPLETE:C3_DK_NOVIG_NO_DATA"))
        self.assertNotIn("PASS", v)                               # never a plain pass without DK prices


class VerdictRule(unittest.TestCase):
    def r(self, bias=0.1, mae=(14.0, 13.9, 13.8), ll=(0.70, 0.69), br=(0.25, 0.24)):
        return {"n_projected": 500, "base": {"total_mae": mae[0], "total_bias": -1.4},
                "p1": {"total_mae": mae[1], "total_bias": 2.6}, "e1": {"total_mae": mae[2], "total_bias": bias},
                "ou": {"base": {"log_loss": ll[0], "brier": br[0]}, "e1": {"log_loss": ll[1], "brier": br[1]}}}

    def test_rule(self):
        self.assertEqual(S.verdict(self.r())[0], "NOT_KILLED_INCOMPLETE:C3_DK_NOVIG_NO_DATA")
        self.assertEqual(S.verdict(self.r(bias=0.75))[0], "NOT_KILLED_INCOMPLETE:C3_DK_NOVIG_NO_DATA")
        self.assertEqual(S.verdict(self.r(bias=-0.7501))[0], "KILLED")
        self.assertEqual(S.verdict(self.r(mae=(14.0, 13.8, 13.8)))[0], "KILLED")   # tie with P1 is not strict
        self.assertEqual(S.verdict(self.r(mae=(13.8, 13.9, 13.8)))[0], "KILLED")   # tie with baseline
        self.assertEqual(S.verdict(self.r(ll=(0.69, 0.69)))[0], "KILLED")
        self.assertEqual(S.verdict(self.r(br=(0.24, 0.25)))[0], "KILLED")
        nodk = self.r(); nodk["ou"] = {}
        self.assertEqual(S.verdict(nodk)[0], "NOT_KILLED_INCOMPLETE:C3_NO_DATA")
        self.assertEqual(S.verdict({"n_projected": 0})[0], "NO_DATA")

    def test_ou_prob_push_conditioning(self):
        self.assertAlmostEqual(S.ou_prob(140.0, 18.0, 140.0), 0.5)
        self.assertAlmostEqual(S.ou_prob(140.0, 18.0, 140.5), 1 - 0.5 * (1 + math.erf(0.5 / 18 / math.sqrt(2))))


class Cli(unittest.TestCase):
    def test_refuses_non_local_output_and_writes_0600(self):
        boxes, lines = synth_season(days=80)
        with tempfile.TemporaryDirectory() as d:
            bp, lp = os.path.join(d, "b.json"), os.path.join(d, "l.json")
            json.dump(boxes, open(bp, "w")); json.dump(lines, open(lp, "w"))
            args = ["--boxes", bp, "--lines", lp, "--first-window", "2025-11-24", "--holdout-start", "2026-01-10"]
            with self.assertRaises(SystemExit):
                S.main(args + ["--out", os.path.join(d, "report.json")])
            out = os.path.join(d, "report_LOCAL.json")
            S.main(args + ["--out", out])
            self.assertEqual(os.stat(out).st_mode & 0o777, 0o600)
            rep = json.load(open(out))
            self.assertEqual(rep["prereg_sha256"], E.PREREG_SHA256)
            text = json.dumps(rep)
            for leak in ("overUnder", "spread", "gameId", "Draft Kings"):  # aggregates only
                self.assertNotIn(leak, text)


if __name__ == "__main__":
    unittest.main()
