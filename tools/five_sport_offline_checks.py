"""Standalone synthetic regression checks. Run from repo root with python tools/five_sport_offline_checks.py."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)] + [str(ROOT / "models" / s) for s in ("common","cbb","cfb","nfl","mlb","pga")]


class Contracts(unittest.TestCase):
    def test_nfl_team_ladders(self):
        import extra_markets as m
        for mean in (7, 14, 21, 28, 42):
            pmf = m.team_pmf(mean, 10)
            self.assertAlmostEqual(sum(pmf), 1)
            prev = 1
            for i in range(121):
                over, under, push = m.over_under(pmf, i/2)
                self.assertGreaterEqual(min(over, under, push), -1e-12)
                self.assertLessEqual(over, prev+1e-12)
                self.assertAlmostEqual(over+under+push, 1)
                if i % 2:
                    self.assertEqual(push, 0)
                prev = over

    def test_nfl_r2(self):
        import runit_nfl as r
        d = r.R2_DIST
        weights = {int(k): v for k,v in d["key_weights"].items()}
        for m in range(-30,31):
            p = r._keyweighted_pmf(m,d["sd_margin_fit_2016_2020"],weights)
            q = r._keyweighted_pmf(-m,d["sd_margin_fit_2016_2020"],weights)
            self.assertAlmostEqual(sum(p.values()),1)
            for k,v in p.items():
                self.assertAlmostEqual(v,q[-k])

    def test_cbb_card(self):
        import cbb_run_it as c
        self.assertEqual(c.CARD_EV_WEIGHT_MODEL,0)
        for i in range(1,100):
            for push in (0,.01,.05,.1):
                a = c.PR.blend(.1,i/100,c.CARD_EV_WEIGHT_MODEL,push=push)
                b = c.PR.blend(.9-push,1-i/100,c.CARD_EV_WEIGHT_MODEL,push=push)
                self.assertAlmostEqual(a+b+push,1)
                self.assertAlmostEqual(a,(1-push)*i/100)

    def test_cfb_ladders(self):
        import cfb_alt_lines as a
        for mean, sd in ((-15,a.M.SD_MARGIN),(0,a.M.SD_MARGIN),(51,a.M.SD_TOTAL)):
            prev = 1
            for i in range(-80,201):
                win,push,loss = a.ALP.line_probs(mean,sd,i/2)
                self.assertAlmostEqual(win+push+loss,1)
                self.assertLessEqual(win,prev+1e-12)
                self.assertGreaterEqual(min(win,push,loss),0)
                if i % 2:
                    self.assertEqual(push,0)
                prev = win

    def test_mlb_pairing(self):
        import mlb_odds_guard as g
        for market, sides in g.MARKET_SELECTIONS.items():
            rows = [dict(book="DK",game_id="test",market=market,selection=s,
                         line=(1.5 if s=="home" else -1.5) if market=="RL" else
                         (4.5 if market in g.LINE_REQUIRED_MARKETS else None),price=-110)
                    for s in sorted(sides)]
            audit = lambda x: g.audit_pair_game_odds(x,"test")["pairs"]
            self.assertEqual(len(audit(rows)),1,market)
            self.assertEqual(audit(rows),audit(rows[::-1]))
            self.assertFalse(audit(rows+rows[:1]))
            self.assertFalse(audit([rows[0],dict(rows[1],book="OTHER")]))

    def test_pga_hold(self):
        import tournament_sim as p
        field = [dict(player_id=str(i),source_status="PREGAME_VERIFIED",round_sd=2.,
                      **dict.fromkeys(p.SG_KEYS,0.)) for i in range(32)]
        for cut in (10,22,32):
            r = p.simulate(field,n=250,seed=77,cut_size=cut)
            self.assertEqual(r["status"],"UNCALIBRATED_PAPER_0U")
            for key, expected in (("win_tie_fraction",1),("top5",5),("top10",10),
                                  ("top20",min(cut,20)),("make_cut",cut)):
                self.assertAlmostEqual(sum(v[key] for v in r["players"].values()),expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
