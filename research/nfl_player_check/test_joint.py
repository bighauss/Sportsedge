from datetime import datetime, timedelta, timezone
import unittest
import numpy as np
from .joint import workload_draws
from research.nfl_usage_props.test_joint_audit import scenario


class Shared(unittest.TestCase):
    def test_actual_d2_workload(self):
        _, f, cfg, draws = scenario(100,17)
        now = datetime(2026,10,1,tzinfo=timezone.utc)
        ko = now + timedelta(hours=1)
        hist, snaps = [], {}
        for t in cfg:
            snaps[t] = dict(team=t,game_id='audit',target=[2026,5],out=[],
                            observed=now.isoformat(),kickoff=ko.isoformat())
            for w in range(1,5):
                for j,p in enumerate(cfg[t]['yards_per_reception']):
                    if p:
                        hist.append(dict(team=t,game_id=t+str(w),season=2026,week=w,pid=p,
                                         snap=(w if j else 5-w)/5,t_att=10,t_car=10,att=0,tgt=4,car=5))
        def run():
            return workload_draws(draws,f,cfg,hist,(2026,5),snaps,ko,now,19)
        c=run()
        for i,t in enumerate(cfg):
            for stat,k in [('targets','tgt'),('carries','car')]:
                total = sum(v for (team,_,s),v in c.items() if t==team and s in (stat,'unassigned_'+stat))
                np.testing.assert_array_equal(total,[d['opportunities'][k][i] for d in draws])
            for pid in cfg[t]['yards_per_reception']:
                if pid:
                    self.assertTrue(np.all(c[t,pid,'receptions'] <= c[t,pid,'targets']))
        draws[0]['gross_pass']['attempts']=(0,0)
        with self.assertRaisesRegex(ValueError,'PASS_OPPORTUNITY'):
            run()
