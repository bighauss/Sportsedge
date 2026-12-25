import unittest
from research.nfl_drive_sim.drive_sim import blank_outcome
from research.nfl_usage_props import usage_props as u
from research.nfl_usage_props.shared_shadow import compare, d2_team_means, PoolError

A, B, Q = ("00-0000001", "00-0000002", "00-0000003")
DRAW = [{"opportunities": {"att": [30, 28], "tgt": [25, 23], "car": [20, 30]}},
        {"opportunities": {"att": [34, 28], "tgt": [29, 23], "car": [32, 30]}}]


def stats(pid, week, **kw):
    row = dict(pid=pid, game_id=f"SYNTHETIC_{week}", week=week, season=2025, team="AAA",
               name=pid, pos="RB" if pid!=Q else "QB", **dict.fromkeys(u.STATS,0))
    return row | kw


def run(draws=DRAW, **kw):
    h = u.attach([stats(A,1,car=20,ryd=70,tgt=8,rec=5,ycd=20),stats(Q,1,att=30),
                  stats(B,2,car=20,ryd=70,tgt=8,rec=5,ycd=20),stats(Q,2,att=30)])
    e=u.Engine()
    for rows in u.by_week(h): e.update(rows)
    offer=lambda p,m,l: dict(player_gsis_id=p,market=m,line=l)
    opts=dict(side="home",team="AAA",target=(2025,3),history=h,u1=e,
              roster_roles={A:"RB",B:"RB",Q:"QB"},inactive_ids=(),decay=1.0,
              offers=[offer(A,"rushing attempts",12.5),offer(B,"rushing attempts",12.5)])
    return compare(draws,**(opts|kw))


class SharedShadow(unittest.TestCase):
    def test_real_current_d2_shape_fails_closed_and_no_yard_proxy(self):
        with self.assertRaisesRegex(PoolError,"D2_OPPORTUNITY_INPUT_MISSING"):
            run([blank_outcome()])

    def test_conserved_output_and_frozen_vs_shared_probability(self):
        r=run();a,b=r["rows"]
        self.assertEqual((a["shared_mean"],b["shared_mean"]),(13,13))
        self.assertAlmostEqual(a["shared_mean"]+b["shared_mean"]+r["residual"]["car"],26)
        self.assertGreater(a["frozen_mean"]+b["frozen_mean"],26)
        self.assertLess(a["shared_p_over"],a["frozen_p_over"])
        self.assertAlmostEqual(sum(a["shared_"+k] for k in ("p_over","p_under","p_push")),1)
        self.assertEqual(r["enrolled"],0)

    def test_inactive_player_not_priced_and_qb_hold_not_cleared(self):
        r=run(inactive_ids=(A,))
        self.assertEqual(r["rows"][0]["status"],"OFFICIALLY_INACTIVE")
        self.assertEqual(r["rows"][1]["shared_mean"],26)
        with self.assertRaisesRegex(PoolError,"QB_HOLD"):
            run(inactive_ids=(Q,))

    def test_invalid_other_side_rejected_on_each_draw(self):
        with self.assertRaisesRegex(PoolError,"TARGETS_EXCEED_ATTEMPTS"):
            d2_team_means([{"opportunities":{"att":[10,5],"tgt":[9,6],"car":[3,5]}}],side="home")

    def test_no_touchdown_recomposition_without_red_zone_pool(self):
        r=run(offers=[dict(player_gsis_id=A,market="anytime td",line=.5)])
        self.assertEqual(r["rows"][0]["status"],"NO_SHARED_MODEL")
        self.assertNotIn("shared_p_over",r["rows"][0])
