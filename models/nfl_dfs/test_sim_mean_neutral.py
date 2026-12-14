"""Nov 29 2026 audit: simulated yardage means must match their inputs (no hidden bias)."""
import math, random, statistics, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import showdown_mc as mc

def team():
    return {"qb": "QB", "pass_att": 34.0, "rush_att": 26.0, "pass_td": 0.0, "rush_td": 0.0,
            "int_rate": 0.0, "fum_lost": 0.0, "fga": 0.0, "fg50": .6, "fg40": .8, "fg_short": .95,
            "targets": {"WR": 1.0}, "pass_td_w": {"WR": 1.0}, "recv": {"_default": [1.0, 11.0]},
            "rush": {"RB": 1.0}, "rush_td_w": {"RB": 1.0}, "ypc": {"RB": 4.4}}

class MeanNeutral(unittest.TestCase):
    def sims(self, n=20000):
        rng = random.Random(11); t = team(); out = []
        for _ in range(n):
            st = mc.sim_team(rng, t, rng.gauss(0, 1), rng.gauss(0, 1), {})[0]
            out.append(st)
        return out
    def test_rush_yards_per_carry_matches_input(self):
        rng = random.Random(3); t = team(); y = c = 0.0
        for _ in range(4000):
            zg = rng.gauss(0, 1); s = mc.sim_team(rng, t, zg, rng.gauss(0, 1), {})[0]
            y += s["RB"]["ry"]; c += max(10, int(round(26.0 * math.exp(0.08 * zg))))
        self.assertAlmostEqual(y / c, 4.4, delta=0.08)   # old code: ~4.16
    def test_yards_per_catch_matches_input(self):
        rows = self.sims()
        self.assertAlmostEqual(sum(r["WR"]["rcy"] for r in rows) / sum(r["WR"]["rec"] for r in rows), 11.0, delta=0.08)

if __name__ == "__main__":
    unittest.main()
