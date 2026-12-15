import unittest

from sportsedge.validation import nflverse_second_source as SS
from sportsedge.validation import paper_ledger as ledger

HEAD = 'game_id,season,gameday,away_team,away_score,home_team,home_score,espn\n'


def table(*rows):
    return SS.games((HEAD + ''.join(r + '\n' for r in rows)).encode())


FINAL = {'event_id': '123', 'periods': {'Q1': [7, 3], 'Q2': [7, 3], 'Q3': [0, 0], 'Q4': [3, 7]}}


class NflverseSecondSourceTests(unittest.TestCase):
    def test_agreeing_scores_confirm(self):
        t = table('g,2026,2026-11-22,AA,13,HH,17,123')
        self.assertEqual(SS.confirm(FINAL, t), 'SECOND_SOURCE_AGREES')

    def test_overtime_period_counts_toward_final(self):
        t = table('g,2026,2026-11-22,AA,13,HH,20,123')
        final = dict(FINAL, periods=dict(FINAL['periods'], OT=[3, 0]))
        self.assertEqual(SS.confirm(final, t), 'SECOND_SOURCE_AGREES')

    def test_mismatch_reversed_missing_and_unscored_hold(self):
        self.assertEqual(SS.confirm(FINAL, table('g,2026,2026-11-22,AA,13,HH,16,123')),
                         'SECOND_SOURCE_SCORE_MISMATCH')
        self.assertEqual(SS.confirm(FINAL, table('g,2026,2026-11-22,AA,17,HH,13,123')),
                         'SECOND_SOURCE_HOME_AWAY_REVERSED')
        self.assertEqual(SS.confirm(FINAL, table('g,2026,2026-11-22,AA,13,HH,17,999')),
                         'SECOND_SOURCE_UNCONFIRMED')
        self.assertEqual(SS.confirm(FINAL, table('g,2026,2026-11-22,AA,,HH,,123')),
                         'SECOND_SOURCE_NOT_FINAL')

    def test_duplicate_event_id_never_confirms(self):
        t = table('g,2026,2026-11-22,AA,13,HH,17,123', 'h,2026,2026-11-22,BB,13,CC,17,123')
        self.assertEqual(SS.confirm(FINAL, t), 'SECOND_SOURCE_DUPLICATE_EVENT')

    def test_malformed_score_row_holds_and_bad_header_blocks(self):
        self.assertEqual(SS.confirm(FINAL, table('g,2026,2026-11-22,AA,13.0,HH,17,123')),
                         'SECOND_SOURCE_ROW_INVALID')
        with self.assertRaises(ledger.Blocked):
            SS.games(b'game_id,home_score\nx,1\n')


    def test_duplicate_csv_headers_cannot_overwrite_source_evidence(self):
        for data in (
            b'espn,home_score,away_score,home_score\n401,10,17,24\n',
            b'espn,espn,home_score,away_score\n402,401,24,17\n',
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ledger.Blocked, "NFLVERSE_GAMES_HEADER_INVALID"):
                    SS.games(data)


if __name__ == '__main__':
    unittest.main()
