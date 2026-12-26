"""Synthetic shared draw count/pricing tests; no provider or release evidence."""
import unittest
from research.nfl_usage_props import usage_props as u
from research.nfl_usage_props.test_shared_shadow import stats, A, B, Q
from research.nfl_usage_props.shared_fixture_prices import price_fixture


def case(**changes):
    history = u.attach([stats(A,1,car=20,ryd=70,tgt=8,rec=5,ycd=20),stats(Q,1,att=30),
                        stats(B,2,car=20,ryd=70,tgt=8,rec=5,ycd=20),stats(Q,2,att=30)])
    engine = u.Engine()
    for week in u.by_week(history):
        engine.update(week)
    fixtures = {"game_id":"SYNTHETIC","home":"AAA","away":"BBB"}
    rows = [dict(fixtures, market="spread", period="FG", side="home", line=-3,
                 price_a=-110, price_b=-110)]
    def prop(pid, market, line):
        return dict(fixtures, team="AAA", player_gsis_id=pid, market=market, period="FG",
                    line=line, price_over=-110, price_under=-110)
    props = [prop(A,"rushing attempts",10), prop(B,"receptions",2.5), prop(A,"rushing yards",40.5)]
    draws = [
        {"pts": [[24,0,0,0,0],[21,0,0,0,0]], "opportunities":{"att":[30,20],"tgt":[20,15],"car":[0,10]}},
        {"pts": [[30,0,0,0,0],[20,0,0,0,0]], "opportunities":{"att":[30,20],"tgt":[20,15],"car":[50,10]}}
    ]
    options = dict(draws=draws, fixture=fixtures, game_rows=rows, prop_rows=props, history=history,
                   u1=engine, target=(2025,3), bindings={"AAA":{"roster_roles":{A:"RB",B:"RB",Q:"QB"},
                   "inactive_ids":()}}, decay=1.0, seed=123)
    return price_fixture(**(options | changes))


class SharedFixturePrices(unittest.TestCase):
    def test_one_draw_set_game_and_player_rows(self):
        r=case()
        self.assertEqual(r["draw_count"],2)
        self.assertEqual(r["game_projections"][0]["mean_points"],27)
        self.assertEqual(r["repriced_game_rows"][0]["p_push"],.5)
        self.assertEqual(r["repriced_game_rows"][0]["p_a"],.5)
        self.assertEqual(len(r["player_rows"]),3)
        self.assertEqual(r["player_rows"][2]["status"],"NO_SHARED_MODEL")
        self.assertEqual(r["player_rows"][0]["p_under"],.5)
        self.assertEqual(r["player_rows"][0]["p_over"],.5)
        self.assertEqual(r["player_rows"][0]["p_push"],0)
        self.assertAlmostEqual(r["player_rows"][0]["ev_over"],-.04545454545454547)
        self.assertEqual(r["stake_u"],0)
        self.assertEqual(r,case())

    def test_inactive_and_unbound_other_team_never_priced(self):
        r=case(bindings={"AAA":{"roster_roles":{A:"RB",B:"RB",Q:"QB"},"inactive_ids":[A]}})
        self.assertEqual(r["player_rows"][0]["status"],"OFFICIALLY_INACTIVE")

    def test_quote_changes_do_not_change_draws_or_probabilities(self):
        row={"game_id":"SYNTHETIC","home":"AAA","away":"BBB","team":"AAA","player_gsis_id":A,
             "market":"rushing attempts","period":"FG","line":10,"price_over":150,"price_under":-180}
        a,b=case(),case(prop_rows=[row])
        self.assertEqual(a["game_projections"],b["game_projections"])
        self.assertEqual(a["player_projections"],b["player_projections"])
        self.assertEqual(a["player_rows"][0]["p_over"],b["player_rows"][0]["p_over"])
        self.assertNotEqual(a["player_rows"][0]["ev_over"],b["player_rows"][0]["ev_over"])

    def test_bad_fixture_keeps_denominator(self):
        row={"game_id":"OTHER","home":"AAA","away":"BBB","team":"AAA","player_gsis_id":A,
             "market":"rushing attempts","period":"FG","line":10,"price_over":150,"price_under":-180}
        r=case(prop_rows=[row])
        self.assertEqual(r["player_rows"][0]["status"],"FIXTURE_MISMATCH")
        self.assertNotIn("p_over",r["player_rows"][0])

    def test_real_trace_wrapper_calls_one_d2_simulation(self):
        from unittest.mock import patch
        from research.nfl_usage_props import shared_fixture_prices as P
        # deterministic, count-bearing drive pool; same original D2 simulation
        # runs for the entire projection and price report.
        D=P.D
        rec=dict(off_pts=7,def_pts=0,pass_yds=10,rush_yds=5,first_downs=1,
                 fg_dist=30,fg_made=1,opportunity_counts=(2,1,3))
        ctx=dict(home="AAA",away="BBB",
                 table={(t,st):[(1.0,"TD")] for t in ("AAA","BBB") for st in D.STATES},
                 pools={(t,c):([],[rec],0.0) for t in ("AAA","BBB") for c in D.CATS},
                 elapsed={(c,s):[100.0] for c in D.CATS for s in D.STATES},
                 fg_make={b:1.0 for b in range(15)},rates={})
        opts={}
        with patch(__name__+".price_fixture",side_effect=lambda **kw:opts.update(kw)):
            case()
        opts.pop("draws")
        with patch.object(P.T,"simulate",wraps=P.T.simulate) as wrapped:
            result=P.price_traced_fixture(ctx=ctx,n=20,rule="both_possess",**opts)
            self.assertEqual(wrapped.call_count,1)
        self.assertEqual(result["draw_count"],20)
        self.assertEqual(len(result["repriced_game_rows"]),1)
        self.assertEqual(len(result["player_rows"]),3)
        self.assertEqual(result["game_projections"][0]["mean_opportunities"]["car"],
            sum(x["mean_carries"] or 0 for x in result["player_projections"] if x["team"]=="AAA")
            + result["residual_means"]["AAA"]["car"])
        self.assertFalse(result["joint_pricing_validated"])

    def test_archive_adapter_loads_only_prior_games_and_holds_without_inactives(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from research.nfl_usage_props import shared_fixture_prices as P
        from research.nfl_usage_props import opportunity_roster as R
        W=P.D.WH
        fixture={"game_id":"2025_03_BBB_AAA","home":"AAA","away":"BBB"}
        prior={"2025_02_BBB_AAA":{"home_team":"AAA","away_team":"BBB","week":2}}
        receipt={"fixture":fixture,"season":2025,"week":3,"schedule_sha256":"fixture"}
        raw=("player_id,player_display_name,position,season,week,season_type,game_id,team,attempts,carries,targets,receptions\n"
             f"{A},Player A,RB,2025,2,REG,2025_02_BBB_AAA,AAA,0,12,4,3\n"
             f"{Q},Player Q,QB,2025,2,REG,2025_02_BBB_AAA,AAA,30,0,0,0\n"
             f"{A},Player A,RB,2025,3,REG,2025_03_BBB_AAA,AAA,0,999,999,999\n").encode()
        with TemporaryDirectory() as wh:
            table="stats_player_week_2025"
            W.capture(table,raw,"2025-09-20T12:00:00Z",W.catalog([2025])[table],wh)
            with patch.object(P.T,"prepare_fixture",return_value=({},receipt,prior)), \
                 patch.object(R,"for_fixture",return_value=({},{"schedule_sha256":"fixture","roster_sha256":"roster"})), \
                 patch.object(P,"price_traced_fixture",side_effect=lambda **kw: {"history":kw["history"],"bindings":kw["bindings"]}):
                r=P.price_archived_fixture(wh=wh,freeze_utc="2025-09-21T12:00:00Z",
                     game_id=fixture["game_id"],game_rows=[],prop_rows=[],verified_positions=None)
        self.assertEqual(len(r["history"]),2)
        self.assertEqual(r["history"][0]["car"],12)
        self.assertEqual(r["bindings"],{})
        self.assertEqual(r["receipt"]["binding_error"],"NO_VERIFIED_OFFICIAL_INACTIVES")

    def test_run_yard_proxy_never_prices(self):
        from research.nfl_usage_props.shared_fixture_prices import _prop_price
        row=dict(market="rushing yards",player_gsis_id=A)
        team=dict(roles={A:"RB"},inactive=set(),yard_rates={A:4},counts={A:{"ryd":[40,50]}})
        result=_prop_price(row,team)
        self.assertEqual(result["status"],"RUSH_YARDS_SETTLEMENT_UNVERIFIED")
        self.assertNotIn("ev_over",result)
        self.assertEqual(result["proxy_mean"],45)

    def test_signed_rush_yard_conservation(self):
        from research.nfl_usage_props.shared_fixture_prices import _allocate_signed_yards
        for total in (101,0,-7):
            y=_allocate_signed_yards(total, {"a":12,"b":8,None:3,"inactive":0},{"a":4.5,"b":3.2})
            self.assertEqual(sum(y.values()),total)
            self.assertEqual(y["inactive"],0)
            self.assertTrue(all(type(v) is int for v in y.values()))
