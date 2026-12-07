import sys, unittest, math
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import challenger_v2 as c


def g(i, d, h, a, hs, as_, neutral=False, season=2025, h1=None):
    return dict(id=str(i), utc=f"{d}T18:00Z", day=str(d), d=d, season=season, neutral=neutral, home=h, away=a,
                hs=hs, as_=as_, h1_home=h1[0] if h1 else None, h1_away=h1[1] if h1 else None)


class T(unittest.TestCase):
    def test_t_cdf_matches_normal_for_large_df(self):
        for x in (-2, -0.5, 0, 0.7, 2.5):
            self.assertAlmostEqual(c.t_cdf(x, 400), c.phi(x), places=3)
        self.assertAlmostEqual(c.t_cdf(1.0, 1), 0.75, places=4)  # Cauchy

    def test_novig(self):
        self.assertAlmostEqual(c.novig(-110, -110), 0.5)
        self.assertAlmostEqual(c.novig(-200, 170) + c.novig(170, -200), 1.0)

    def test_prior_only_used_from_previous_season(self):
        rows = []
        i = 0
        for k in range(40):
            d = date(2024, 12, 1 + k % 28)
            rows.append(g(i, d, "A", "B", 90, 60, season=2025) if k % 2 else g(i, d, "B", "A", 60, 90, season=2025)); i += 1
        rows.append(g(i, date(2025, 11, 5), "A", "B", 70, 70, season=2026)); i += 1
        cfg = c.Cfg(lam=1.0, rho=1.0, refit_days=1)
        out = c.walk_forward(rows, cfg, {2026: date(2025, 11, 5)})
        self.assertEqual(len(out), 1)
        gm, hp, ap, _ = out[0]
        self.assertGreater(hp - ap, 10)       # prior from 2025 carries A>B
        cfg0 = c.Cfg(lam=1.0, rho=0.0, refit_days=1)
        self.assertEqual(c.walk_forward(rows, cfg0, {2026: date(2025, 11, 5)}, min_train=1), [])

    def test_no_future_leakage(self):
        rows = [g(k, date(2025, 1, 1 + k // 4), f"T{k%5}", f"T{(k+2)%5}", 70 + k % 7, 65 + k % 3) for k in range(100)]
        a = c.walk_forward(rows, c.Cfg(lam=1.0), {2025: date(2025, 1, 10)}, min_train=10)
        mod = [dict(r) for r in rows]
        for r in mod:
            if r["d"] >= date(2025, 1, 15):
                r["hs"] += 50
        b = c.walk_forward(mod, c.Cfg(lam=1.0), {2025: date(2025, 1, 10)}, min_train=10)
        ea = [(x[0]["id"], x[1], x[2]) for x in a if x[0]["d"] < date(2025, 1, 15) and x[3] < date(2025, 1, 15)]
        eb = [(x[0]["id"], x[1], x[2]) for x in b if x[0]["d"] < date(2025, 1, 15) and x[3] < date(2025, 1, 15)]
        self.assertTrue(ea); self.assertEqual(ea, eb)


if __name__ == "__main__":
    unittest.main()


import evaluate_v2 as ev
import random as _r


def _synth_out(n_days=60, per_day=40, slope=1.6, neutral_bias=6.0, seed=3):
    """Predictions whose deviations from the mean are 1.6x too wide (over-dispersed) and whose neutral-site
    totals are 6 points too high: the D2/D3 failure shape."""
    r = _r.Random(seed); out = []; i = 0
    for d in range(n_days):
        day = date(2025, 1, 1).fromordinal(date(2025, 1, 1).toordinal() + d)
        for _ in range(per_day):
            true_t = 140 + r.gauss(0, 8); true_m = r.gauss(0, 10)
            neutral = r.random() < 0.2
            pt = 140 + slope * (true_t - 140) + (neutral_bias if neutral else 0.0)
            pm = slope * true_m
            at = true_t + r.gauss(0, 12); am = true_m + r.gauss(0, 10)
            gm = g(i, day, "H", "A", (at + am) / 2, (at - am) / 2, neutral=neutral); i += 1
            out.append((gm, (pt + pm) / 2, (pt - pm) / 2, day))
    return out


class D2D3(unittest.TestCase):
    def test_d3_linear_recal_removes_overdispersion(self):
        out = _synth_out()
        tm = ev.linear_recal(out, kind="total")
        late = [x for x in out if x[0]["d"] >= date(2025, 1, 21)]
        hi_raw = [(x[1] + x[2]) - (x[0]["hs"] + x[0]["as_"]) for x in late if (x[1] + x[2]) > 155]
        hi_fix = [tm[x[0]["id"]] - (x[0]["hs"] + x[0]["as_"]) for x in late if (x[1] + x[2]) > 155]
        self.assertGreater(sum(hi_raw) / len(hi_raw), 5)          # defect reproduced: high totals too high
        self.assertLess(abs(sum(hi_fix) / len(hi_fix)), 2.0)

    def test_d2_neutral_total_bias_removed(self):
        out = _synth_out()
        tm = ev.linear_recal(out, kind="total")
        late = [x for x in out if x[0]["d"] >= date(2025, 1, 21) and x[0]["neutral"]]
        raw = sum((x[1] + x[2]) - (x[0]["hs"] + x[0]["as_"]) for x in late) / len(late)
        fix = sum(tm[x[0]["id"]] - (x[0]["hs"] + x[0]["as_"]) for x in late) / len(late)
        self.assertGreater(raw, 4)
        self.assertLess(abs(fix), 1.5)

    def test_recal_uses_only_prior_days(self):
        out = _synth_out(n_days=20)
        a = ev.linear_recal(out, kind="total")
        mod = [(dict(x[0], hs=x[0]["hs"] + (60 if x[0]["d"] >= date(2025, 1, 15) else 0)), x[1], x[2], x[3]) for x in out]
        b = ev.linear_recal(mod, kind="total")
        for x in out:
            if x[0]["d"] <= date(2025, 1, 15):
                self.assertEqual(a[x[0]["id"]], b[x[0]["id"]])

    def test_d4_lambda_switches_without_prior(self):
        rows = [g(k, date(2025, 1, 1 + k // 4), f"T{k%5}", f"T{(k+2)%5}", 70 + 3 * (k % 5), 65) for k in range(100)]
        lo = c.fit(rows, c.Cfg(lam=50.0, rho=0.8, lam_no_prior=0.01), date(2025, 3, 1), prior=None)
        hi = c.fit(rows, c.Cfg(lam=50.0, rho=0.8), date(2025, 3, 1), prior=None)
        spread = lambda m: max(m["off"].values()) - min(m["off"].values())
        self.assertGreater(spread(lo), 2 * spread(hi))
