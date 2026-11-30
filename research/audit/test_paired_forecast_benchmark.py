import copy
import unittest
from paired_forecast_benchmark import benchmark
from test_chronological_calibration import ChronologicalCalibrationTests


class Tests(unittest.TestCase):
    def setUp(self):
        self.row = dict(sport='CBB', event_id='g1', cutoff_utc='2026-01-01T12:00Z',
                        start_utc='2026-01-01T13:00Z', outcome_utc='2026-01-01T15:00Z', outcome=1,
                        forecasts={n: dict(p=p, observed_utc='2026-01-01T11:00Z') for n,p in [('model', .8), ('market', .6)]})
        self.names = ['model', 'market']

    def test_metrics(self):
        r = benchmark([self.row], self.names)
        self.assertAlmostEqual(r['sports']['CBB']['scores']['model']['brier'], .04)
        self.assertFalse(r['source_authenticated'])
        self.assertFalse(r['wager_eligible'])

    def test_common_sample(self):
        missing = copy.deepcopy(self.row)
        missing['event_id'] = 'g2'
        del missing['forecasts']['market']
        r = benchmark([self.row, missing], self.names)['sports']['CBB']
        self.assertEqual((r['input_events'], r['paired_events'], r['missing_by_source']['market']), (2,1,1))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            benchmark([self.row, self.row], self.names)

    def test_late(self):
        self.row['forecasts']['market']['observed_utc'] = self.row['start_utc']
        with self.assertRaises(ValueError):
            benchmark([self.row], self.names)

    def test_invalid_probability(self):
        self.row['forecasts']['market']['p'] = float('nan')
        with self.assertRaises(ValueError):
            benchmark([self.row], self.names)

    def test_empty(self):
        r = benchmark([], self.names)['sports']
        self.assertIsNone(r['NFL']['scores']['model'])
        self.assertEqual(r['CFB']['paired_events'], 0)

    def test_naive(self):
        self.row['cutoff_utc'] = '2026-01-01T12:00'
        with self.assertRaises(ValueError):
            benchmark([self.row], self.names)


if __name__ == '__main__':
    unittest.main()
