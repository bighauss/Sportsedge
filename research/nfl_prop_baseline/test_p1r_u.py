"""Synthetic tests for P1R-U (no real data, no market prices)."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p1r_u as U


def g(pid, season, week, team, targets, carries):
    return dict(player_id=pid, season=season, week=week, team=team, targets=targets, carries=carries)


class StubQ:
    """Minimal pricer: P(over) = fraction of stored ratios above line/f; bins by edges."""
    MIN_BIN = 1

    @staticmethod
    def _deser(e):
        return [x if x != "inf" else 1e9 for x in e]

    @staticmethod
    def _bin_index(f, edges):
        for i, (lo, hi) in enumerate(zip(edges, edges[1:])):
            if lo <= f < hi:
                return i
        return None

    @classmethod
    def price(cls, table, stat, f, line):
        e = cls._deser(table["edges_by_stat"][stat])
        i = cls._bin_index(f, e)
        q = table["stats"][stat][str(i)]["q"]
        return {"p_over": sum(r > line / f for r in q) / len(q), "flag": "OK"}


def table(base_q, tier_q):
    base = {"edges_by_stat": {"receiving_yards": [0, 100, "inf"]},
            "stats": {"receiving_yards": {"0": {"q": base_q}}}}
    tiers = {t: {s: {"edges": [0, 100, "inf"], "bins": {}} for s in U.TIERS} for t in U.TIER_NAMES}
    tiers["HIGH"]["receiving_yards"]["bins"]["0"] = {"q": tier_q, "n": 500}
    return {"base_table": base, "tiers": tiers}


class Tiers(unittest.TestCase):
    def test_point_in_time_last_four_games_only(self):
        rows = [g("a", 2025, w, "X", 1, 0) for w in range(1, 6)] + [g("b", 2025, w, "X", 9, 0) for w in range(1, 6)]
        rows += [g("a", 2025, 6, "X", 50, 0), g("b", 2025, 6, "X", 0, 0)]       # week-6 spike must not count
        u = U.Usage(rows)
        self.assertEqual(u.tier("a", 202506, "receiving_yards"), "LOW")      # 1/10 = 10%
        self.assertEqual(u.tier("b", 202506, "receiving_yards"), "HIGH")     # 90%
        self.assertIsNone(u.tier("a", 202501, "receiving_yards"))            # no prior games
        self.assertIsNone(u.tier("a", 202506, "passing_yards"))              # passing has no tier

    def test_carry_share_cuts(self):
        rows = [g("r", 2025, w, "X", 0, 6) for w in range(1, 5)] + [g("o", 2025, w, "X", 0, 14) for w in range(1, 5)]
        u = U.Usage(rows)
        self.assertEqual(u.tier("r", 202505, "rushing_yards"), "MID")        # 30%
        self.assertEqual(u.tier("o", 202505, "rushing_yards"), "HIGH")       # 70%


class Pricing(unittest.TestCase):
    def test_tier_cell_used_and_fallback_flagged(self):
        T = table(base_q=[0.0, 0.2, 0.5, 1.5], tier_q=[0.8, 0.9, 1.1, 1.2])
        pu, pb, flag = U.price_u(StubQ, T, "receiving_yards", 50.0, 49.5, "HIGH")
        self.assertEqual(flag, "TIER_HIGH")
        self.assertGreater(pu, pb)                       # starters' cell has no zero mass
        pu2, pb2, flag2 = U.price_u(StubQ, T, "receiving_yards", 50.0, 49.5, "MID")   # MID cell not stored
        self.assertEqual((flag2, pu2), ("TIER_FALLBACK", pb2))
        pu3, pb3, flag3 = U.price_u(StubQ, T, "receiving_yards", 50.0, 49.5, None)
        self.assertEqual(flag3, "TIER_FALLBACK")

    def test_frozen_constants(self):
        self.assertEqual(U.TIERS["receptions"], ("targets", (0.12, 0.20)))
        self.assertEqual(U.TIERS["rushing_yards"], ("carries", (0.25, 0.50)))
        self.assertEqual(U.ALPHA, 0.025)
        self.assertEqual(U.P1R_B_TABLE_SHA256[:12], "7633266a4538")


class Score(unittest.TestCase):
    def test_boot_negative_when_u_better(self):
        rows = []
        for k in range(30):
            for j in range(10):
                y = float((k + j) % 2)
                rows.append(dict(game=f"g{k}", p_u=0.6 if y else 0.4, p_b=0.5, y=y))
        lo, hi = U.boot(rows, "p_u", "p_b", reps=200)
        self.assertLess(hi, 0)


if __name__ == "__main__":
    unittest.main()
