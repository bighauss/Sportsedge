"""Rusty Bill run 20261225, repair R5 — push-aware EV in pregame_edge_audit.

Defect E-1 (Cluster E, Audit 4): raw_ev_per_dollar = p*decimal - 1 has no push
term and no push input, so for integer spreads/totals it charges the push mass
as a loss. Repair: an optional p_push field is honoured
(ev = p_win*decimal - (1 - p_push)); an integer-line spread/total row WITHOUT
p_push is flagged PUSH_PROBABILITY_MISSING instead of being ranked on a
push-blind EV. Half-point lines (push mass exactly 0) and moneylines are
unaffected. PAPER/0u.
"""
import unittest

from pregame_edge_audit import audit_rows
from test_pregame_edge_audit import row


def run(*rows):
    return audit_rows(list(rows), 'c' * 64)


class PushAwareEV(unittest.TestCase):
    def test_integer_line_without_p_push_is_flagged(self):
        z = run(row(market='SPREAD', side='home', line='-3', price_american='-110', p_model='0.55'))
        self.assertEqual(z['diagnostic_eligible'], 0)
        self.assertIn('PUSH_PROBABILITY_MISSING', z['flagged'][0]['flags'])

    def test_p_push_honoured_in_ev(self):
        z = run(row(market='SPREAD', side='home', line='-3', price_american='-110',
                    p_model='0.45', p_push='0.10'))
        self.assertEqual(z['diagnostic_eligible'], 1)
        # 0.45 * (1 + 100/110) - (1 - 0.10) = -0.040909...
        self.assertAlmostEqual(z['top_edges'][0]['raw_ev_per_dollar'], -0.04090909, places=7)

    def test_half_line_needs_no_p_push(self):
        z = run(row(market='SPREAD', side='home', line='-3.5', price_american='-110', p_model='0.55'))
        self.assertEqual(z['diagnostic_eligible'], 1)
        self.assertAlmostEqual(z['top_edges'][0]['raw_ev_per_dollar'],
                               0.55 * (1 + 100 / 110) - 1, places=8)

    def test_invalid_p_push_rejected(self):
        z = run(row(market='SPREAD', side='home', line='-3', price_american='-110',
                    p_model='0.95', p_push='0.10'))
        self.assertEqual(z['diagnostic_eligible'], 0)


if __name__ == '__main__':
    unittest.main()
