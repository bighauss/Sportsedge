import unittest

from nfl_private_inactive_fixture import u1_availability
from test_nfl_private_inactive_fixture import A, O, S, r

ROSTER = (b'season,week,team,gsis_id,full_name,position\n'
          b'2026,14,LV,00-0000001,Absent Test,WR\n'
          b'2026,14,LV,00-0000002,Active Test,WR\n'
          b'2026,14,LV,00-0000003,Run Test,RB\n'
          b'2026,14,LAC,00-0000004,Active Test,WR\n'
          b'2026,14,LAC,00-0000005,Opponent Test,CB\n')
PLAYERS = [dict(player_id=f'00-000000{i}', team=team, rec_yds=99)
           for i, team in [(1, 'LV'), (2, 'LV'), (3, 'LV'), (4, 'LAC'), (6, 'SEA')]]


def run(**kwargs):
    defaults = dict(game_id='2026_14_LAC_LV', asof_utc=A,
                    schedule_raw=S, schedule_receipt=r(S), official_raw=O, official_receipt=r(O),
                    roster_raw=ROSTER, roster_receipt=r(ROSTER))
    return u1_availability(PLAYERS, **(defaults | kwargs))


class U1Availability(unittest.TestCase):
    def test_exact_fixture_roster_hold_and_no_projection_leak(self):
        result = run()
        self.assertEqual(result['counts'], {
            'PLAYER_INACTIVE': 1, 'TEAM_PASS_USAGE_HELD': 2, 'UNADJUSTED_RESEARCH_ONLY': 1,
            'OUTSIDE_FIXTURE': 1})
        self.assertNotIn('rec_yds', str(result))
        self.assertEqual(PLAYERS[0]['rec_yds'], 99)

    def test_reject_mismatched_missing_and_late_roster(self):
        with self.assertRaisesRegex(ValueError, 'ROSTER_DIGEST_MISMATCH'):
            run(roster_raw=ROSTER+b'\n')
        with self.assertRaisesRegex(ValueError, 'ROSTER_CLOCK'):
            run(roster_receipt=r(ROSTER, '2026-12-13T21:00:00Z'))
        roster = ROSTER.replace(b'00-0000001,Absent Test', b'00-0000001,Different Test')
        with self.assertRaisesRegex(ValueError, 'OFFICIAL_SKILL_ID_NOT_UNIQUE'):
            run(roster_raw=roster, roster_receipt=r(roster))

    def test_stale_historical_team_does_not_clear(self):
        roster = ROSTER.replace(b'14,LAC,00-0000004', b'14,LV,00-0000004')
        self.assertEqual(run(roster_raw=roster, roster_receipt=r(roster))['counts']['ROSTER_TEAM_UNBOUND'], 1)

    def test_real_u1_cli_writes_only_audit(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from research.nfl_usage_props import cli
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, raw in [('schedule.csv', S), ('inactives.html', O), ('roster.csv', ROSTER)]:
                (root / name).write_bytes(raw)
            (root / 'receipts.json').write_text(json.dumps(dict(
                game_id='2026_14_LAC_LV', schedule_receipt=r(S), official_receipt=r(O), roster_receipt=r(ROSTER))))
            out = root / 'audit.json'
            with patch.object(cli.U, 'load_warehouse', return_value=[]), patch.object(
                    cli, 'all_players', return_value=PLAYERS), patch.object(cli.U, 'load_schedule', return_value=[]):
                self.assertEqual(cli.main(['--wh', d, '--season', '2026', '--week', '14',
                                           '--freeze-utc', A, '--availability-bundle', d,
                                           '--out', str(out)]), 0)
            result = json.loads(out.read_text())
            self.assertEqual(result['counts']['PLAYER_INACTIVE'], 1)
            self.assertNotIn('rec_yds', out.read_text())
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
