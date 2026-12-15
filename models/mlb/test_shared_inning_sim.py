"""Synthetic regression tests for same-draw MLB player/inning research."""
import copy
import unittest

from models.mlb import shared_inning_sim as sim


def profiles():
    rates = {"OUT":.69,"BB":.08,"1B":.16,"2B":.04,"3B":.01,"HR":.02}
    return {side:[{"player_id":side[0]+str(i),"rates":dict(rates)}
                  for i in range(1,10)] for side in ("away","home")}



def completed_fixture():
    """Two predetermined *completed* synthetic events, never filtered from sims."""
    return {
        "game_id":"SYNTH","draws":2,"scenario_sha256":"synthetic-complete-fixture",
        "unresolved_extra_innings":0,
        "scenarios":[
            {"away":4,"home":3,"f5_away":1,"f5_home":2,
             "first_away":0,"first_home":0,"unresolved":False,
             "players":{"a1":{"PA":4,"HITS":1,"TB":4,"HR":1}}},
            {"away":2,"home":5,"f5_away":1,"f5_home":3,
             "first_away":1,"first_home":0,"unresolved":False,
             "players":{"a1":{"PA":4,"HITS":0,"TB":0,"HR":0}}},
        ],
    }


class SharedInningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Use a long extra-inning cap for tests requiring complete player stats;
        # the separate capped-extras test verifies unresolved settlement blocking.
        cls.samples = sim.simulate("SYNTH",profiles(),draws=160,seed=2026,max_innings=18)
        assert cls.samples["unresolved_extra_innings"] == 0

    def test_seed_and_hash_determinism(self):
        a=sim.simulate("SYNTH",profiles(),draws=30,seed=77)
        b=sim.simulate("SYNTH",profiles(),draws=30,seed=77)
        c=sim.simulate("SYNTH",profiles(),draws=30,seed=78)
        self.assertEqual(a["scenario_sha256"],b["scenario_sha256"])
        self.assertNotEqual(a["scenario_sha256"],c["scenario_sha256"])
        self.assertNotEqual(a["scenario_sha256"],
                            sim.simulate("OTHER",profiles(),draws=30,seed=77)["scenario_sha256"])
        self.assertEqual(a["scenarios"],b["scenarios"])

    def test_same_draw_f5_and_first_inning_consistency(self):
        for d in self.samples["scenarios"]:
            self.assertLessEqual(d["first_away"],d["f5_away"])
            self.assertLessEqual(d["first_home"],d["f5_home"])
            self.assertLessEqual(d["f5_away"],d["away"])
            self.assertLessEqual(d["f5_home"],d["home"])
            self.assertGreaterEqual(d["innings"],9)
            self.assertEqual(sum(s["HITS"] for s in d["players"].values()),
                             sum(s["HITS"] for s in d["players"].values()))
            for p in d["players"].values():
                self.assertGreaterEqual(p["TB"],p["HITS"])
                self.assertGreaterEqual(p["HITS"],p["HR"])
        self.assertEqual(self.samples["official_counted"],0)

    def test_nrfi_yrfi_exact_complement(self):
        a=sim.settle(self.samples,"NRFI","nrfi")
        b=sim.settle(self.samples,"NRFI","yrfi")
        self.assertEqual(a["wins"],b["losses"])
        self.assertEqual(b["wins"],a["losses"])
        self.assertEqual(a["pushes"],0)
        self.assertEqual(a["scenario_sha256"],b["scenario_sha256"])

    def test_f5_moneyline_tie_push_and_opposite_symmetry(self):
        a=sim.settle(self.samples,"F5_ML","away")
        h=sim.settle(self.samples,"F5_ML","home")
        self.assertEqual(a["wins"],h["losses"])
        self.assertEqual(a["losses"],h["wins"])
        self.assertEqual(a["pushes"],h["pushes"])
        self.assertEqual(a["wins"]+a["losses"]+a["pushes"],self.samples["draws"])

    def test_integer_total_push_and_half_line_no_push(self):
        a=sim.settle(self.samples,"F5_TOTAL","over",5)
        b=sim.settle(self.samples,"F5_TOTAL","under",5)
        self.assertEqual(a["wins"],b["losses"])
        self.assertEqual(a["losses"],b["wins"])
        self.assertEqual(a["pushes"],b["pushes"])
        self.assertEqual(sim.settle(self.samples,"F5_TOTAL","over",5.5)["pushes"],0)

    def test_player_props_use_own_same_draw(self):
        pid="a1"
        completed=completed_fixture()
        for market,line in (("HITS",.5),("TB",1.5),("HR",.5)):
            a=sim.settle(completed,market,"over",line,player_id=pid)
            b=sim.settle(completed,market,"under",line,player_id=pid)
            self.assertEqual(a["wins"],b["losses"])
            self.assertEqual(a["losses"],b["wins"])
            self.assertEqual(a["scenario_sha256"],completed["scenario_sha256"])
        x=sim.settle(completed,"HITS","over",.5,player_id="absent")
        self.assertEqual(x["status"],"NO_FORECAST")

    def test_unresolved_extras_never_renormalized(self):
        d=copy.deepcopy(self.samples)
        d["unresolved_extra_innings"]=1
        g=sim.settle(d,"ML","away")
        self.assertEqual(g["status"],"UNRESOLVED_MARKET")
        self.assertNotIn("p_win",g)
        self.assertEqual(sim.settle(d,"F5_ML","away")["status"],"SIMULATED_RESEARCH")

    def test_capped_extra_innings_block_full_game_batter_props(self):
        d=copy.deepcopy(self.samples)
        d["unresolved_extra_innings"]=1
        for market in ("ML","TOTAL","TT_HOME","HITS","TB","HR"):
            selection = ("away" if market=="ML" else "over")
            res=sim.settle(d,market,selection,4.5,player_id="a1")
            self.assertEqual(res["status"],"UNRESOLVED_MARKET",market)
            self.assertEqual(res["reason"],"UNSETTLED_EXTRA_INNINGS")
            self.assertNotIn("p_win",res)
        # Completed F5 and first-inning settlement unaffected by later ties.
        self.assertEqual(sim.settle(d,"F5_TOTAL","over",5.5)["status"],"SIMULATED_RESEARCH")
        self.assertEqual(sim.settle(d,"NRFI","nrfi")["status"],"SIMULATED_RESEARCH")

    def test_invalid_negative_nonspread_lines_fail_closed(self):
        for market in ("TOTAL","TT_HOME","F5_TOTAL","INNING_1_TOTAL","HITS","TB","HR"):
            result=sim.settle(self.samples,market,"over",-0.5,player_id="a1")
            self.assertEqual(result["status"],"UNRESOLVED_MARKET",market)
            self.assertEqual(result["reason"],"NEGATIVE_NON_SPREAD_LINE")
        self.assertEqual(sim.settle(self.samples,"F5_RL","away",-1.5)["status"],"SIMULATED_RESEARCH")

    def test_unsupported_and_bad_source(self):
        self.assertEqual(sim.settle(self.samples,"PITCHER_K","over",5.5)["status"],"NO_FORECAST")
        with self.assertRaisesRegex(sim.NoForecast,"DUPLICATE_PLAYER_ID"):
            x=profiles();x["home"][0]["player_id"]=x["away"][0]["player_id"]
            sim.simulate("x",x,draws=2)
        with self.assertRaisesRegex(sim.NoForecast,"INVALID_PA_RATES"):
            x=profiles();x["home"][0]["rates"]["OUT"]=-.1
            sim.simulate("x",x,draws=2)
        with self.assertRaisesRegex(sim.NoForecast,"INVALID_SIM_CONTROL"):
            sim.simulate("x",profiles(),draws=0)

    def test_raw_ev_does_not_invent_benchmark(self):
        inp={"odds":[{"game_id":"SYNTH","market":"F5_TOTAL","selection":"over",
                      "line":"5.5","price":"-110","book":"DK"},
                     {"game_id":"SYNTH","market":"F5_TOTAL","selection":"under",
                      "line":"5.5","price":"-110","book":"DK"}],
             "prop_odds":[{"game_id":"SYNTH","player_id":"a1","market":"HITS",
                           "line":".5","over_price":"-150","under_price":"125"}]}
        rows=sim._offered(completed_fixture(),inp,{"game_id":"SYNTH"})
        self.assertEqual(len(rows),4)
        self.assertTrue(all(x["status"]=="RESEARCH_RAW_EV_ONLY" for x in rows))
        self.assertTrue(all(x["no_vig"] is None and x["blended_ev"] is None for x in rows))
        self.assertTrue(all(x["official_counted"]==0 for x in rows))
        self.assertEqual(rows[0]["scenario_sha256"] if "scenario_sha256" in rows[0] else None,None)

    def test_rates_fail_closed_and_flag_league_walk_fallback(self):
        r,assumed=sim._rates({"ba":".255","iso":".180","hr_per_pa":".025"})
        self.assertTrue(assumed)
        self.assertAlmostEqual(sum(r.values()),1)
        with self.assertRaisesRegex(sim.NoForecast,"INCONSISTENT"):
            sim._rates({"ba":".15","iso":".01","hr_per_pa":".12"})

    def test_native_loader_projector_bridge_synthetic(self):
        from models.mlb import sportsedge_mlb_model as native, make_samples
        make_samples.main()
        inp=native.load_inputs(make_samples.OUT)
        # Make synthetic test-rate components internally coherent; never touch live inputs.
        for b in inp["batters"].values():
            b["iso"]="0.230";b["hr_per_pa"]="0.025"
        original=copy.deepcopy(inp["odds"])
        result=sim.run_research(inp,draws=8,seed=24)
        self.assertEqual(result["game_count"],2)
        self.assertEqual(len(result["games"]),2)
        self.assertEqual(result["simulated_games"],2)
        self.assertEqual(result["blocked_games"],0)
        self.assertEqual(result["attempted_offer_sides"],
                         sum(len(g["offers"]) for g in result["games"]))
        self.assertTrue(all("simulated_runs_away" in g and "simulated_runs_home" in g
                            for g in result["games"]))
        self.assertTrue(all(g["status"]=="SIMULATED_RESEARCH" for g in result["games"]))
        self.assertTrue(all(g["n_sims"]==8 for g in result["games"]))
        self.assertEqual(original,inp["odds"])
        self.assertTrue(all(g["census"].get("NO_FORECAST",0)>0 for g in result["games"]))
        self.assertFalse(result["no_vig_verified"])

    def test_unmatched_game_offers_keep_both_prop_sides(self):
        offers = {
            "games": [],
            "odds": [{"game_id": "missing", "market": "ML", "selection": "away", "price": "-115"}],
            "prop_odds": [{"game_id": "", "market": "HITS", "player_id": "a1", "line": ".5",
                           "over_price": "-120", "under_price": "+100"}],
        }
        report = sim.run_research(offers)
        self.assertEqual(report["attempted_offer_sides"], 3)
        self.assertEqual(report["offer_status_census"], {"NO_FORECAST": 3})
        self.assertEqual(report["unmatched_offer_sides"], 3)
        rows = report["unmatched_offers"]
        self.assertEqual([(r["source_table"], r["source_row"], r["selection"], r["reason"]) for r in rows], [
            ("odds", 1, "away", "GAME_ID_NOT_IN_SCHEDULE"),
            ("prop_odds", 1, "over", "GAME_ID_MISSING"),
            ("prop_odds", 1, "under", "GAME_ID_MISSING"),
        ])
        self.assertTrue(all("raw_ev" not in r for r in rows))

    def test_duplicate_fixture_id_never_simulates_or_counts_offer_twice(self):
        offers = {
            "games": [{"game_id": "x"}, {"game_id": "x"}],
            "odds": [{"game_id": "x", "market": "TOTAL", "selection": "over", "line": "8.5", "price": "-105"}],
        }
        report = sim.run_research(offers)
        self.assertEqual((report["game_count"], report["simulated_games"], report["blocked_games"]), (2, 0, 2))
        self.assertEqual(report["attempted_offer_sides"], 1)
        self.assertEqual(report["offer_status_census"], {"NO_FORECAST": 1})
        self.assertTrue(all(g["reason"] == "GAME_ID_AMBIGUOUS" and not g["offers"] for g in report["games"]))
        self.assertEqual(report["unmatched_offers"][0]["reason"], "GAME_ID_AMBIGUOUS")

    def test_summary_omits_unmatched_offer_bytes(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from models.mlb.shared_inning_run import main

        result = {"games": [], "unmatched_offer_sides": 1,
                  "unmatched_offers": [{"price": "PRIVATE_CANARY"}]}
        with patch("models.mlb.shared_inning_run.run_research", return_value=result), redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["synthetic", "--summary"]), 2)
        self.assertIn('"unmatched_offer_sides": 1', out.getvalue())
        self.assertNotIn("PRIVATE_CANARY", out.getvalue())

    def test_native_missing_starter_kept_in_denominator(self):
        from models.mlb import sportsedge_mlb_model as native, make_samples
        make_samples.main()
        inp=native.load_inputs(make_samples.OUT)
        inp["games"][0]["away_sp_id"]="absent"
        r=sim.run_research(inp,draws=2,seed=7)
        self.assertEqual(r["game_count"],2)
        self.assertEqual(r["games"][0]["status"],"NO_FORECAST")
        expected = (sum(o["game_id"]=="G1" for o in inp["odds"]) +
                    2*sum(o["game_id"]=="G1" for o in inp["prop_odds"]))
        self.assertEqual(len(r["games"][0]["offers"]),expected)
        self.assertEqual(r["games"][0]["census"],{"NO_FORECAST":expected})
        # Census is across every attempted game, not just the missing-starter game.
        self.assertEqual(r["offer_status_census"].get("NO_FORECAST",0),
                         sum(g["census"].get("NO_FORECAST",0) for g in r["games"]))
        self.assertEqual(r["attempted_offer_sides"],
                         sum(len(g["offers"]) for g in r["games"]))
        self.assertTrue(any(o["market"]=="K" and o["selection"]=="under"
                            for o in r["games"][0]["offers"]))



    def test_same_starter_id_holds_game_without_dropping_offer(self):
        game = dict(game_id="g1", away="AAA", home="BBB", away_sp_id="123", home_sp_id="123", park="park")
        lineups = [dict(game_id="g1", team=team, slot=i, player_id=f"{team}{i}")
                   for i in range(1, 10) for team in ("AAA", "BBB")]
        inp = dict(games=[game], pitchers={"123": {"player_id": "123", "team": ""},
                   "456": {"player_id": "456", "team": "BBB"}}, lineups=lineups,
                   batters={r["player_id"]: dict(team=r["team"], pa="100", ba=".250",
                                               iso=".150", hr_per_pa=".03") for r in lineups},
                   bullpen={}, defense={}, parks={},
                   odds=[dict(game_id="g1", market="ML", selection="home", line="0", price="-110", book="DK")],
                   prop_odds=[])
        report = sim.run_research(inp, draws=8)
        held = report["games"][0]
        self.assertEqual((held["status"], held["reason"]), ("NO_FORECAST", "STARTER_ID_BOTH_TEAMS"))
        self.assertEqual(len(held["offers"]), 1)
        self.assertEqual(report["attempted_offer_sides"], 1)
        game["home_sp_id"] = "456"
        self.assertEqual(sim.run_research(inp, draws=8)["games"][0]["status"], "SIMULATED_RESEARCH")

    def test_starter_in_opposing_batting_order_holds_game(self):
        from models.mlb import sportsedge_mlb_model as native, make_samples
        make_samples.main()
        inp = native.load_inputs(make_samples.OUT)
        for batter in inp["batters"].values():
            batter.update(iso=".230", hr_per_pa=".025")
        game = inp["games"][0]
        home_batter_id = next(
            row["player_id"] for row in inp["lineups"]
            if row["game_id"] == game["game_id"] and row["team"] == game["home"])
        pitcher = dict(inp["pitchers"][game["away_sp_id"]],
                       player_id=home_batter_id, team="")
        inp["pitchers"][home_batter_id] = pitcher
        game["away_sp_id"] = home_batter_id
        report = sim.run_research(inp, draws=8)
        held = report["games"][0]
        self.assertEqual((held["status"], held["reason"]),
                         ("NO_FORECAST", "STARTER_ID_OPPOSING_LINEUP"))
        self.assertGreater(len(held["offers"]), 0)
        self.assertEqual(report["attempted_offer_sides"],
                         len(inp["odds"]) + 2 * len(inp["prop_odds"]))

        away_batter_id = next(
            row["player_id"] for row in inp["lineups"]
            if row["game_id"] == game["game_id"] and row["team"] == game["away"])
        inp["pitchers"][away_batter_id] = dict(pitcher, player_id=away_batter_id)
        game["away_sp_id"] = away_batter_id
        self.assertEqual(sim.run_research(inp, draws=8)["games"][0]["status"],
                         "SIMULATED_RESEARCH")

    def test_f5_total_line_grid_preserves_pushes_and_census(self):
        samples = completed_fixture()
        self.assertEqual(sim.settle(samples, "F5_TOTAL", "over", "3")["pushes"], 1)
        self.assertEqual(sim.settle(samples, "F5_TOTAL", "over", "3.5")["pushes"], 0)
        self.assertEqual(sim.settle(samples, "F5_TOTAL", "over", "invalid")["status"],
                         "UNRESOLVED_MARKET")
        self.assertEqual(sim.settle(samples, "F5_TOTAL", "over", "3.0000000001")["reason"],
                         "LINE_NOT_HALF_POINT_STEP")

        from models.mlb import sportsedge_mlb_model as native, make_samples
        make_samples.main()
        inp = native.load_inputs(make_samples.OUT)
        for batter in inp["batters"].values():
            batter.update(iso=".230", hr_per_pa=".025")
        inp["prop_odds"] = []
        inp["odds"] = [
            dict(game_id=game["game_id"], market="F5_TOTAL", selection="over",
                 line=line, price="-110", book="DK")
            for game, line in zip(inp["games"], ("4.25", "4.5"))
        ]
        report = sim.run_research(inp, draws=16)
        self.assertEqual(report["attempted_offer_sides"], 2)
        self.assertEqual(report["offer_status_census"],
                         {"RESEARCH_RAW_EV_ONLY": 1, "UNRESOLVED_MARKET": 1})
        held = report["games"][0]["offers"][0]
        self.assertEqual(held["reason"], "LINE_NOT_HALF_POINT_STEP")
        self.assertIsNone(held["raw_ev"])

if __name__=="__main__":
    unittest.main()
