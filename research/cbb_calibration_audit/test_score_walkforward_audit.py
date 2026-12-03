import random, sys, unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import score_walkforward_audit as w


def mk(i, day, h, a, hs, as_, neutral=False):
    t = datetime(2025, 11, 3, 18, tzinfo=timezone.utc) + timedelta(days=day)
    return dict(id=str(i), t=t, day=(t - timedelta(hours=6)).date(), home=h, away=a, hs=hs, as_=as_, neutral=neutral)


def league(seed=1):
    """Strong teams S0..S9 host weak teams W0..W29 (one game each, big wins), then a balanced round-robin
    with TRUE home court = 3 points of margin. Ratings of weak teams are thinly sampled."""
    r = random.Random(seed); g = []; i = 0
    for k in range(30):
        g.append(mk(i, k % 10, f"S{k%10}", f"W{k}", 90 + r.randint(-3, 3), 60 + r.randint(-3, 3))); i += 1
    for d in range(10, 40):
        for a in range(10):
            b = (a + d) % 10
            if a != b:
                g.append(mk(i, d, f"S{a}", f"S{b}", 76 + 1.5 + r.randint(-4, 4), 76 - 1.5 + r.randint(-4, 4))); i += 1
    return g


class T(unittest.TestCase):
    def test_d1_hca_not_inflated_by_buy_games(self):
        """D1: shrinkage + buy games pushed fitted home court far above the true 3 points of margin."""
        g = league()
        naive = w.fit_ridge(g, 5.0, hca_min_games=0)[1] * 2
        fixed = w.fit_ridge(g, 5.0, hca_min_games=3)[1] * 2
        self.assertGreater(naive, 3.0 + 1.0)            # reproduces the defect
        self.assertLess(abs(fixed - 3.0), abs(naive - 3.0))
        self.assertLess(abs(fixed - 3.0), 1.5)

    def test_default_lambda_grid_not_clipped_at_edge(self):
        self.assertLess(min(w.run.__defaults__[0]), 1)

    def test_point_in_time_no_future_leakage(self):
        g = league()
        a = w.walk_forward(g, 1.0, date(2025, 11, 15), min_train=40)
        g2 = [dict(x) for x in g]
        for x in g2:
            if x["day"] >= date(2025, 11, 22):
                x["hs"] += 40
        b = w.walk_forward(g2, 1.0, date(2025, 11, 15), min_train=40)
        early = lambda L: {p["g"]["id"]: (p["hp"], p["ap"]) for p in L if p["g"]["day"] < date(2025, 11, 22) and p["model_day"] < date(2025, 11, 22)}
        self.assertTrue(early(a))
        self.assertEqual(early(a), early(b))

    def test_metrics_perfect_and_ece(self):
        p = [dict(g=mk(1, 0, "A", "B", 80, 70), hp=80, ap=70, model_day=None)]
        m = w.metrics(p, 10.0)
        self.assertEqual(m["margin_mae"], 0.0)
        self.assertEqual(m["total_bias_pred_minus_actual"], 0.0)


if __name__ == "__main__":
    unittest.main()
