import unittest
from wl3_preflight import check,stamp,unique
A,B,C = ['00-000000'+str(i) for i in (1,2,3)]
G = dict(game_type='REG',game_id='TEST',home_team='H',away_team='A',home_qb_id=A,away_qb_id=B)
class Check(unittest.TestCase):
    def test_switch(self):
        self.assertEqual(check([G],'TEST',{'H':C},{'H':[A]})['overrides'],1)
    def test_fallback(self):
        self.assertEqual(check([G],'TEST',{}, {})['inactive_lists'],0)
    def test_refusals(self):
        for s,o in [({}, {'H':[A]}),({'H':C},{'H':[C]}),({'H':B},{}),({'X':A},{}),({}, {'A':[C,C]}),({}, {'A':C}),({'A':'bad'},{}),({}, {'A':[A]})]:
            with self.subTest(s=s,o=o), self.assertRaises(ValueError):
                check([G],'TEST',s,o)
    def test_duplicate_event(self):
        with self.assertRaises(ValueError): check([G,G],'TEST',{}, {})
    def test_duplicate_key(self):
        with self.assertRaises(ValueError): unique([('A',B),('A',C)])
    def test_naive(self):
        with self.assertRaises(ValueError): stamp('2026-12-26T12:00:00')
