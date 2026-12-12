"""NFL board guard: same quote rules as the CFB runner fix (PAPER / 0u).

|price| >= 100 was already enforced. Added: for a two-sided quote, a no-vig sum inside -0.005..0.25
(the CBB/CFB OVERROUND_RANGE). No magnitude cap: real DK blowout lines exceed 5000. A failing row is excluded with a named reason,
and the guarded runner then refuses the slate before frozen v5 sees it.
"""
import csv, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_board_guard_r1 as G  # noqa: E402

BASE = dict(sport='NFL', home='Bears', away='Packers', home_proj='', away_proj='', player='', team='',
            proj='', market='SPREAD', line='-3.5', price_a='-110', price_b='-110', sgp='', side='',
            home_score='', away_score='', remaining='')


class PairSanity(unittest.TestCase):
    def reasons(self, **kw):
        return G.validate_row(dict(BASE, **kw))

    def test_normal_pairs_pass(self):
        self.assertEqual(self.reasons(), [])
        self.assertEqual(self.reasons(market='ML', line='', price_a='-150', price_b='+130'), [])
        self.assertEqual(self.reasons(market='TOTAL', line='44.5', price_a='+100', price_b='-120'), [])

    def test_impossible_pair_named(self):
        self.assertIn('NOVIG_SUM_OUT_OF_RANGE', self.reasons(price_a='+300', price_b='+300'))
        self.assertIn('NOVIG_SUM_OUT_OF_RANGE', self.reasons(price_a='-1000', price_b='-1000'))

    def test_real_blowout_moneyline_not_refused(self):
        # real DK CBB boards carry -100000/+5000; one exclusion blocks the slate, so no magnitude cap here
        self.assertEqual(self.reasons(market='ML', line='', price_a='-100000', price_b='+5000'), [])

    def test_one_sided_ladder_unaffected_by_pair_rule(self):
        self.assertEqual(self.reasons(market='HOME_TT', line='27.5', price_a='+450', price_b=''), [])

    def test_one_sided_longshot_not_capped(self):
        # PGA outrights are one-sided and legitimately longer than +5000
        self.assertEqual(self.reasons(sport='PGA', home='Scheffler', away='', market='WIN', line='',
                                      price_a='+15000', price_b=''), [])

    def test_non_complementary_two_price_rows_unaffected(self):
        # BOTH_TEAM_TOTAL carries two separate yes-prices, not two sides of one market
        self.assertEqual(self.reasons(sport='CBB', market='BOTH_TEAM_TOTAL', line='70.5', price_a='-1000', price_b='+5500'), [])

    def test_period_markets_checked(self):
        self.assertIn('NOVIG_SUM_OUT_OF_RANGE', self.reasons(market='1H_TOTAL', line='21.5', price_a='+300', price_b='+300'))

    def test_existing_rule_kept(self):
        self.assertIn('PRICE_A_INVALID', self.reasons(price_a='-50'))

    def test_guard_excludes_with_reason(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, 'b.csv')
            with src.open('w', newline='') as f:
                w = csv.DictWriter(f, fieldnames=G.COLUMNS); w.writeheader()
                w.writerow(BASE); w.writerow(dict(BASE, market='TOTAL', line='44.5', price_a='+300', price_b='+300'))
            r = G.guard(src, Path(d, 'ok.csv'), Path(d, 'ex.csv'))
            self.assertEqual((r['accepted_rows'], r['excluded_rows']), (1, 1))
            ex = list(csv.DictReader(Path(d, 'ex.csv').open()))
            self.assertIn('NOVIG_SUM_OUT_OF_RANGE', ex[0]['reasons'])


if __name__ == '__main__':
    unittest.main()
