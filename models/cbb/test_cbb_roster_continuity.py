import copy
import unittest
from cbb_roster_continuity import continuity


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        base = dict(team_id='t', id_namespace='provider', source='public fixture', complete=True,
                    published_at='2026-11-01T00:00:00Z', captured_at='2026-11-01T01:00:00Z')
        self.old = dict(base, season=2026, players=[dict(player_id='a', minutes=60, points=80),
                        dict(player_id='b', minutes=30, points=10), dict(player_id='c', minutes=10, points=10)])
        self.new = dict(base, season=2027, players=[dict(player_id='a', status='available'),
                        dict(player_id='b', status='unknown'), dict(player_id='d', status='out')])
        self.cutoff = '2026-11-02T00:00:00Z'

    def run_feature(self):
        return continuity(self.old, self.new, self.cutoff)

    def test_shares_and_new_players(self):
        r = self.run_feature()
        self.assertEqual(r['returning_minutes_share'], .9)
        self.assertEqual(r['available_returning_minutes_share'], .6)
        self.assertEqual(r['unknown_returning_minutes_share'], .3)
        self.assertEqual(r['returning_points_share'], .9)
        self.assertEqual((r['new_players'], r['departed_players']), (1, 1))
        self.assertFalse(r['wager_eligible'])
        self.assertFalse(r['source_authenticated'])

    def test_future_capture(self):
        self.new['captured_at'] = self.cutoff
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_incomplete(self):
        self.new['complete'] = False
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_duplicate(self):
        self.new['players'].append(copy.copy(self.new['players'][0]))
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_identity_mismatch(self):
        self.new['id_namespace'] = 'other'
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_wrong_season(self):
        self.new['season'] = 2028
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_invalid_stats(self):
        self.old['players'][0]['minutes'] = float('nan')
        with self.assertRaises(ValueError):
            self.run_feature()

    def test_zero_denominator(self):
        for row in self.old['players']:
            row['points'] = 0
        self.assertIsNone(self.run_feature()['returning_points_share'])

    def test_out_separate_from_unknown(self):
        self.new['players'][0]['status'] = 'out'
        r = self.run_feature()
        self.assertEqual(r['out_returning_minutes_share'], .6)
        self.assertEqual(r['unknown_returning_minutes_share'], .3)
        self.assertEqual(r['available_returning_minutes_share'], 0)


if __name__ == '__main__':
    unittest.main()
