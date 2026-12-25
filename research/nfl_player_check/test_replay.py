from datetime import datetime, timezone, timedelta
from unittest import TestCase

from research.nfl_player_check.replay import forecast, PoolError


class PlayerTest(TestCase):
    def setUp(self):
        self.a, self.b = '00-0000001','00-0000002'
        self.roles = {self.a:'RB',self.b:'RB'}
        self.rows = [dict(team='CHI',season=2026,week=w,game_id=str(w),pid=p,
                          snap=(w if p == self.a else 5-w)/5,t_att=10,t_car=10,
                          att=0,tgt=4,car=5) for w in range(1,5) for p in self.roles]
        self.totals = dict(tgt=8,att=10,car=10)
        self.time = datetime(2026,10,12,18,tzinfo=timezone.utc)
        self.snap = dict(team='CHI',target=[2026,5],observed=self.time.isoformat(),out=[self.a])

    def project(self, **kw):
        return forecast(self.rows,'CHI',(2026,5),self.roles,self.totals,**kw)

    def test_trend_and_future_leakage(self):
        before = self.project()
        self.assertGreater(before['players'][self.a]['car'],5)
        self.assertEqual(self.project(challenger=False)['players'][self.a]['car'],5)
        self.rows.extend(dict(self.rows[0],week=w,car=999) for w in [5,6])
        self.assertEqual(self.project(),before)

    def test_inactive_conserves_budget(self):
        r = self.project(snapshot=self.snap,asof=self.time,kickoff=self.time+timedelta(hours=1))
        self.assertEqual(r['players'][self.a]['car'],0)
        self.assertEqual(r['players'][self.b]['car'],10)
        self.assertAlmostEqual(r['players'][self.b]['tgt']+r['residual']['tgt'],8)

    def test_stale_late_wrong_club(self):
        for d in [-1,0,4]:
            with self.assertRaises(PoolError):
                self.project(snapshot=self.snap,asof=self.time,kickoff=self.time+timedelta(hours=d))
        for s in [dict(self.snap,team='GB'),dict(self.snap,observed=(self.time+timedelta(minutes=1)).isoformat())]:
            with self.assertRaises(PoolError):
                self.project(snapshot=s,asof=self.time,kickoff=self.time+timedelta(hours=1))

    def test_duplicate_fails(self):
        self.rows.append(self.rows[0])
        with self.assertRaises(PoolError):
            self.project()
