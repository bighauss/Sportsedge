import sys, os, unittest, random
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import challenger_v22 as v, evaluate_v22 as e


def g(i, d, neutral=False, gp=20, hs=75, as_=70, season=2026, **kw):
    r = dict(id=str(i), day=str(d), d=d, utc=f"{d}T18:00Z", season=season, neutral=neutral, home="H%d" % (i % 7), away="A%d" % (i % 5),
             hs=hs, as_=as_, periods=2, gp_home=gp, gp_away=gp)
    r.update(kw); return r


class T(unittest.TestCase):
    def test_d5_spread_ml_conflict_dropped(self):
        self.assertFalse(e.consistent(dict(spread_home=-5.5, ml_home=180, ml_away=-220)))
        self.assertTrue(e.consistent(dict(spread_home=-5.5, ml_home=-220, ml_away=180)))
        self.assertFalse(e.consistent(dict(spread_home=None, ml_home=-220, ml_away=180)))

    def _out(self, neutral_infl=6.0, n_days=40):
        rnd = random.Random(1); out = []; i = 0
        for k in range(n_days):
            d = date(2026, 1, 1) + timedelta(days=k)
            for _ in range(30):
                neutral = rnd.random() < 0.25
                true_m = rnd.gauss(0, 10); am = true_m + rnd.gauss(0, 8); at = 140 + rnd.gauss(0, 14)
                pm = true_m * (1.6 if neutral else 1.0)      # neutral favourite inflation
                pt = 140 + (neutral_infl if neutral else 0.0)
                gm = g(i, d, neutral=neutral, hs=(at + am) / 2, as_=(at - am) / 2); i += 1
                out.append((gm, (pt + pm) / 2, (pt - pm) / 2, d))
        return out

    def test_d6_neutral_favourite_inflation_reduced(self):
        out = self._out()
        mm = v.group_recal(out, "margin", v.margin_group)
        late = [x for x in out if x[0]["d"] >= date(2026, 1, 25) and x[0]["neutral"]]
        fav_raw = sum(abs(x[1] - x[2]) - (x[0]["hs"] - x[0]["as_"]) * (1 if x[1] >= x[2] else -1) for x in late) / len(late)
        fav_fix = sum(abs(mm[x[0]["id"]]) - (x[0]["hs"] - x[0]["as_"]) * (1 if mm[x[0]["id"]] >= 0 else -1) for x in late) / len(late)
        self.assertGreater(fav_raw, 3.0)
        self.assertLess(fav_fix, fav_raw / 2)

    def test_d8_neutral_total_offset_kept_when_group_unpopulated(self):
        """Before the D8 fix, neutral games whose labelled group had too few games lost the neutral offset."""
        out = self._out(n_days=25)
        labelled = v.group_recal(out, "total", lambda gm: "x_neutral" if gm["neutral"] else "site", min_group=10 ** 9)
        pooled = v.group_recal(out, "total", lambda gm: None, min_group=10 ** 9)
        late = [x for x in out if x[0]["d"] >= date(2026, 1, 20) and x[0]["neutral"]]
        for x in late:
            self.assertAlmostEqual(labelled[x[0]["id"]], pooled[x[0]["id"]], places=9)
        raw = sum(x[1] + x[2] - (x[0]["hs"] + x[0]["as_"]) for x in late) / len(late)
        fix = sum(labelled[x[0]["id"]] - (x[0]["hs"] + x[0]["as_"]) for x in late) / len(late)
        self.assertLess(abs(fix), abs(raw) - 3.0)

    def test_d9_anchor_zero_means_market(self):
        self.assertAlmostEqual(e.anchored_prob(0.8, 0.4, 0.0), 0.4, places=6)
        self.assertAlmostEqual(e.anchored_prob(0.8, 0.4, 1.0), 0.8, places=6)

    def test_config_hash_stable(self):
        h1, _ = e.config_hash(); h2, _ = e.config_hash()
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
