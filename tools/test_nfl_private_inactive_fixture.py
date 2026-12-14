import hashlib
import json
import unittest
from nfl_private_inactive_fixture import normalize_verified_fixture

S = (b'game_id,season,game_type,week,gameday,gametime,away_team,home_team\n'
     b'2026_14_LAC_LV,2026,REG,14,2026-12-13,16:05,LAC,LV\n')
O = b'<h3>RAIDERS</h3><ul><li>WR Absent Test</li></ul><h3>CHARGERS</h3><ul><li>CB Opponent Test</li></ul>'
G = 'home,away,market,period,side,line,price_a,price_b\nLV,LAC,spread,FG,home,2.5,-110,-110\n'
P = ('player,team,market,line,price_over,price_under\nPlayer Test,LV,rec yds,1.5,-110,-110\n'
     'Run Test,LV,rush yds,1.5,-110,-110\nOther Test,LAC,rec yds,1.5,-110,-110\n')
A = '2026-12-13T20:59:59Z'
C = '2026-12-13T20:56:00Z'
U = 'https://amp.nfl.com/news/nfl-week-14-inactives-players-ruled-out-sunday-2026-season'


def r(raw, time='2026-12-13T20:00:00Z', url=U):
    return {'observed_utc':time, 'sha256':hashlib.sha256(raw).hexdigest(), 'url':url}


def run(g=G,p=P,cap=C,asof=A,**extra):
    opts=dict(game_id='2026_14_LAC_LV',schedule_raw=S,schedule_receipt=r(S),official_raw=O,official_receipt=r(O))
    return normalize_verified_fixture(g,p,cap,asof,**(opts|extra))


class VerifiedFixture(unittest.TestCase):
    def test_wr_without_quote_holds_exact_team(self):
        text,excl,counts=run()
        self.assertEqual(counts, {'games_kept':1,'props_kept':2,'excluded':1})
        self.assertNotIn('Player Test',json.loads(text)['props_csv'])
        self.assertEqual(excl[0]['reason'],'PROP_TEAMMATE_OF_INACTIVE_HELD')

    def test_amp_adjacent_body_parts(self):
        body = O.replace(b"</h3><ul>", b'</h3></div><div class="nfl-c-body-part nfl-c-body-part--text"><ul>')
        _, excl, _ = run(official_raw=body, official_receipt=r(body))
        self.assertEqual(excl[0]['reason'], 'PROP_TEAMMATE_OF_INACTIVE_HELD')

    def test_digest_tamper(self):
        for kwargs in ({'schedule_raw':S+b' '},{'official_raw':O+b' '}):
            with self.assertRaisesRegex(ValueError,'DIGEST_MISMATCH'):
                run(**kwargs)

    def test_timing_and_source(self):
        for kwargs,code in (
            ({'asof':'2026-12-13T21:05:00Z'},'INACTIVE_OR_FIXTURE_CLOCK'),
            ({'official_receipt':r(O,'2026-12-13T21:00:00Z')},'INACTIVE_OR_FIXTURE_CLOCK'),
            ({'schedule_receipt':r(S,'2026-12-13T21:00:00Z')},'INACTIVE_OR_FIXTURE_CLOCK'),
            ({'official_receipt':r(O,'2026-12-12T20:00:00Z')},'INACTIVE_OR_FIXTURE_CLOCK'),
            ({'cap':'2026-12-13T21:00:00Z'},'CAPTURE_OR_FIXTURE_CLOCK'),
            ({'official_receipt':r(O,url=U.replace('nfl.com','nfl.com.example.org'))},'OFFICIAL_SOURCE_NOT_ADMITTED'),
            ({'official_receipt':r(O,url=U.replace('week-14','week-13'))},'OFFICIAL_SOURCE_NOT_ADMITTED')):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError,code): run(**kwargs)

    def test_mismatched_fixture_and_ambiguous_section(self):
        for kwargs,code in (
            ({'g':G.replace('LV,LAC','LAC,LV')},'BOARD_FIXTURE_MISMATCH'),
            ({'p':P.replace('Other Test,LAC','Other Test,SEA')},'BOARD_FIXTURE_MISMATCH'),
            ({'game_id':'2026_14_LV_LAC'},'SCHEDULE_GAME_NOT_UNIQUE'),
            ({'official_raw':O+O,'official_receipt':r(O+O)},'OFFICIAL_TEAM_SECTION_NOT_UNIQUE')):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError,code): run(**kwargs)

    def test_defensive_absence_preserves_legacy(self):
        body=O.replace(b'WR Absent Test',b'CB Absent Test')
        _,excl,counts=run(official_raw=body,official_receipt=r(body))
        self.assertEqual(counts['props_kept'],3)
        self.assertEqual(excl,[])


if __name__=='__main__': unittest.main()
