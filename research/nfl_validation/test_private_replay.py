import hashlib
import unittest
from research.nfl_validation.private_replay import replay

BOARD = b"""Game,Market,A or displayed player,Line A,DK A,B,DK B,Hold reason (0u)
AA @ BB,FG spread,BB,+3,-110,AA,-110,DK only
AA @ BB,Receptions,B Smith,5+,-110,,,One-sided
"""
E = dict(board_sha256=hashlib.sha256(BOARD).hexdigest(), row=1, game_id="2025_01_AA_BB",
         market="FG spread", game="AA @ BB", p_a=.54, p_push=.1,
         trained_until="2025-09-01T00:00:00Z", captured="2025-09-02T00:00:00Z",
         predicted="2025-09-02T00:02:00Z", kickoff="2025-09-02T01:00:00Z",
         settled="2025-09-02T04:00:00Z", result="A", selected="B")


class ReplayTest(unittest.TestCase):
    def test_denominator(self):
        r = replay(BOARD)
        self.assertEqual(r['attempted'], 2)
        self.assertEqual(r['coverage']['Receptions']['NO_PRICE'], 1)
        self.assertEqual(r['coverage']['FG spread']['NO_LINKED_EVIDENCE'], 1)
        self.assertEqual(r['coverage']['SGP']['NO_DATA'], 1)
        self.assertEqual(r['validations'], 0)

    def test_score(self):
        m = replay(BOARD, [E])['metrics']['FG spread']
        self.assertAlmostEqual(m['brier'], .16)
        self.assertAlmostEqual(m['dk_brier'], .25)
        self.assertEqual(m['roi'], -1)
        self.assertEqual(m['max_drawdown'], 1)

    def test_push(self):
        m = replay(BOARD, [dict(E, result='PUSH')])['metrics']['FG spread']
        self.assertIsNone(m['brier'])
        self.assertEqual(m['roi'], 0)

    def test_reject(self):
        for change in [dict(captured=E['kickoff']), dict(trained_until=E['predicted']),
                       dict(board_sha256='bad'), dict(row=2), dict(p_push=.8),
                       dict(game="BB @ AA"), dict(p_a=float('nan')), dict(row=0),
                       dict(settled=E['predicted']), dict(predicted="2025-09-02")]:
            with self.assertRaises(ValueError):
                replay(BOARD, [dict(E, **change)])
        with self.assertRaises(ValueError):
            replay(BOARD, [E, E])

    def test_bad_odds(self):
        r = replay(BOARD.replace(b'-110', b'-110.5'))
        self.assertEqual(r['coverage']['FG spread']['NO_PRICE'], 1)
