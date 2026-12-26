import json
import unittest
from test_score_walkforward_pit import fixtures
from test_epa_ridge_pit import model,fixture
from test_runit_nfl import game
from epa_shadow import project


def inputs(n=36):
    rows, results = fixtures(n+1)
    e = {k:rows[-1][k] for k in ('game_id','away_team','home_team','kickoff_utc','forecast_asof_utc')}
    g = game(e['away_team'],e['home_team'],-3,43)
    g.update(game_id=e['game_id'],kickoff_utc=e['kickoff_utc'],captured_utc=e['forecast_asof_utc'])
    return dict(asof_utc=e['forecast_asof_utc'], events=[e],history=rows[:-1],
                results=results[:-1],board={'games':[g]})


class Shadow(unittest.TestCase):
    def test_real_epa_to_runner(self):
        a = project(inputs(),json.dumps(model()).encode())
        rows = fixture()
        rows[0]['epa'] = -2
        b = project(inputs(),json.dumps(model(rows)).encode())
        self.assertNotEqual(a['forecasts'],b['forecasts'])
        self.assertNotEqual([r['model_p'] for r in a['ledger']],[r['model_p'] for r in b['ledger']])
        self.assertNotIn('card',a)
        self.assertEqual(a['approved_stake_u'],0)

    def test_no_history_fallback(self):
        a = project(inputs(31),json.dumps(model()).encode())
        self.assertFalse(a['forecasts'])
        self.assertTrue(all(r['model_p'] is None for r in a['ledger']))

    def test_identity_and_timing(self):
        for key,value in [('game_id','other'),('captured_utc','2030-01-01T00:00:00Z'),('book','FD')]:
            x=inputs()
            x['board']['games'][0][key]=value
            with self.assertRaises(ValueError):
                project(x,json.dumps(model()).encode())
        x=inputs()
        x['results'][-1]['result_available_utc']=x['asof_utc']
        with self.assertRaises(ValueError):
            project(x,json.dumps(model()).encode())

    def test_archive_to_pricing(self):
        from test_epa_from_public_archive import build_zip, digest, ASOF, GAME1, GAME2
        from epa_from_public_archive import build_from_archive
        raw,_,_=build_zip()
        games={'g1':GAME1,'g2':GAME2}
        ratings=build_from_archive(raw,expected_archive_sha256=digest(raw),
            game_manifest=games,game_manifest_sha256=digest(json.dumps(games).encode()),asof_utc=ASOF)
        result=project(inputs(),json.dumps(ratings).encode())
        self.assertTrue(result['forecasts'])
        self.assertTrue(any(row['model_p'] is not None for row in result['ledger']))
