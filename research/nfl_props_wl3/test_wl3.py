"""WL3 unit tests (synthetic box scores; no real prices)."""
import json
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from research.nfl_props_wl3 import evaluate as E
from research.nfl_props_wl3 import model as M
from research.nfl_usage_props.opportunity_pool import PoolError

QB1, QB2, WR1, WR2, WR3, RB1, RB2, TE1 = (f"00-00000{i:02}" for i in range(1, 9))
ROLE = {QB1: "QB", QB2: "QB", WR1: "WR", WR2: "WR", WR3: "WR", RB1: "RB", RB2: "RB", TE1: "TE"}
IDENT = dict(a=0.0, b=1.0, floor=1.0)
PARAMS = dict(
    team={k: dict(decay=0.8, m=4, beta=0.5, lo=10.0, hi=60.0, league_fallback=30.0) for k in M.TEAM_FIELDS},
    share={k: dict(decay=0.8, m=0.5, gamma=0.5, C=0.95, prior={"WR": .12, "RB": .3, "TE": .09})
           for k in M.SHARE_FIELDS},
    K={k: 20 for k in M.RATE}, qb_rush=dict(decay=1.0, m=2, league_fallback=15.0),
    calibration={**{k: dict(IDENT) for k in list(M.PRIMARY) + list(M.QB_MARKETS)}, M.QB_RUSH: dict(a=0.0, b=1.0, floor=None)},
    dispersion={"Receptions": dict(dist="negbin", r=8.0), "Pass Attempts": dict(dist="negbin", r=18.0),
                "Completions": dict(dist="negbin", r=18.0), "Passing TDs": dict(dist="poisson", r=None),
                **{k: dict(dist="empirical_ratio", edges=[20.0], q=[[0, .5, 1, 1.5, 3], [0, .6, 1, 1.4, 2.5]])
                   for k in ("Receiving Yards", "Rushing Yards", "Rush + Rec Yards", "Passing Yards")},
                M.QB_RUSH: dict(dist="empirical_additive", edges=[10.0], q=[[-6, -3, 0, 4, 20], [-15, -6, 0, 6, 30]])})


def row(pid, week, *, team="AAA", opp="BBB", att=0, tgt=0, car=0, rec=0, recyd=0, rushyd=0, comp=0, passyd=0):
    return dict(team=team, opp=opp, season=2026, week=week, game_id=f"g{week}-{team}", pid=pid, name=pid,
                role=ROLE.get(pid, "WR"), snap=.5, att=att, tgt=tgt, car=car, rec=rec, recyd=recyd, rushyd=rushyd,
                comp=comp, passyd=passyd, passtd=0)


def season(weeks=8, qb_car=3, qb_rushyd=12, rb2_until=99, att=34):
    rows = []
    for w in range(1, weeks + 1):
        g = [row(QB1, w, att=att, car=qb_car, rushyd=qb_rushyd, comp=22, passyd=240),
             row(WR1, w, tgt=9, rec=6, recyd=80), row(WR2, w, tgt=7, rec=4, recyd=50),
             row(RB1, w, tgt=4, car=16, rec=3, recyd=20, rushyd=70), row(TE1, w, tgt=6, rec=4, recyd=40)]
        if w <= rb2_until:
            g.append(row(RB2, w, tgt=2, car=8, rec=1, recyd=8, rushyd=32))
        rows += g
        # the opponent's box score (gives BBB's allowed volume)
        rows.append(dict(row("00-0009999", w, team="BBB", opp="AAA", att=30, car=25), role="QB"))
    return rows


def run(rows, starter=QB1, target=(2026, 9), outs=(), params=PARAMS):
    return M.project(M.Data(rows), "AAA", target, starter, outs=outs, params=params, opp="BBB")


class Conservation(unittest.TestCase):
    def test_players_plus_residual_equal_team_totals(self):
        for outs in ((), {RB1}, {WR1, TE1}):
            rows = season()
            proj, left = run(rows, outs=outs)
            tv = M.team_volume(M.Data(rows), "AAA", (2026, 9), PARAMS, opp="BBB")
            for k, tot in (("att", tv["att"]), ("tgt", tv["tgt"]), ("car", tv["rcar"])):
                self.assertGreaterEqual(left[k], -1e-12)
                self.assertAlmostEqual(sum(v["opp"][k] for v in proj.values()) + left[k], tot, places=9)

    def test_partial_redistribution_of_an_out(self):
        base, _ = run(season())
        proj, left = run(season(), outs={RB1})
        gain = proj[RB2]["opp"]["car"] - base[RB2]["opp"]["car"]
        self.assertGreater(gain, 0)
        self.assertLess(gain, base[RB1]["opp"]["car"])  # gamma < 1: not the whole share
        self.assertGreater(left["car"], 0)


class QBSplit(unittest.TestCase):
    def test_qb_carries_stay_out_of_the_rb_pool(self):
        a, _ = run(season(qb_car=0, qb_rushyd=0))
        b, _ = run(season(qb_car=9, qb_rushyd=45))  # scrambles/kneels/designed runs all on the QB
        self.assertAlmostEqual(a[RB1]["opp"]["car"], b[RB1]["opp"]["car"], places=9)
        self.assertEqual(b[QB1]["opp"]["car"], 0.0)
        self.assertGreater(b[QB1]["means"][M.QB_RUSH], a[QB1]["means"][M.QB_RUSH])
        self.assertNotIn("Rushing Yards", b[QB1]["means"])

    def test_kneel_heavy_qb_mean_can_be_negative_and_distribution_handles_it(self):
        rows = season(qb_car=4, qb_rushyd=-4)
        for r in rows:  # league of kneel-heavy QBs only
            if r["team"] == "BBB":
                r["rushyd"] = -4
        proj, _ = run(rows)
        mu = proj[QB1]["means"][M.QB_RUSH]
        self.assertLess(mu, 0)
        p = M.p_over(M.QB_RUSH, mu, 0.5, PARAMS)
        self.assertTrue(.01 <= p < .5)

    def test_starter_gets_whole_attempt_pool_backup_nothing(self):
        rows = season()
        proj, _ = run(rows, starter=QB2)
        tv = M.team_volume(M.Data(rows), "AAA", (2026, 9), PARAMS, opp="BBB")
        self.assertAlmostEqual(proj[QB2]["opp"]["att"], tv["att"])
        self.assertNotIn(QB1, proj)
        self.assertAlmostEqual(proj[QB2]["means"][M.QB_RUSH], M.Data(rows).league((2026, 9))[2])  # no starts: league

    def test_bad_starter_id_refused(self):
        with self.assertRaises(PoolError):
            run(season(), starter="Sam Darnold")


class TeamVolume(unittest.TestCase):
    def test_one_low_game_is_winsorized(self):
        rows = season(att=34)
        for r in rows:
            if r["pid"] == QB1 and r["week"] == 8:
                r["att"] = 14  # e.g. a blowout or weather game
        d = M.Data(rows)
        team = lambda lo: {k: dict(v, beta=0, lo=lo) for k, v in PARAMS["team"].items()}
        clipped = M.team_volume(d, "AAA", (2026, 9), dict(PARAMS, team=team(19.0)))["att"]
        raw = M.team_volume(d, "AAA", (2026, 9), dict(PARAMS, team=team(0.0)))["att"]
        self.assertGreater(clipped, raw)
        self.assertAlmostEqual(clipped - raw, 5 / (sum(.8 ** i for i in range(8)) + 4))  # 19 - 14 at weight 1


    def test_opponent_factor(self):
        rows = season()
        for w in range(1, 9):  # CCC allowed 45 attempts a game to DDD
            rows.append(dict(row("00-0008888", w, team="DDD", opp="CCC", att=45, car=25), role="QB"))
        d = M.Data(rows)
        self.assertEqual(d.allowed[2026, "CCC", 3]["att"], 45)
        self.assertEqual(d.allowed[2026, "BBB", 3]["att"], 34)  # BBB allowed AAA's 34
        base = M.team_volume(d, "AAA", (2026, 9), PARAMS)
        vs = M.team_volume(d, "AAA", (2026, 9), PARAMS, opp="CCC")
        off = M.team_volume(d, "AAA", (2026, 9), dict(PARAMS, team={k: dict(v, beta=0) for k, v in
                                                                      PARAMS["team"].items()}), opp="CCC")
        self.assertGreater(vs["att"], base["att"])
        self.assertEqual(off["att"], base["att"])


class Leakage(unittest.TestCase):
    def test_target_week_and_later_rows_change_nothing(self):
        a, _ = run(season(weeks=8))
        later = season(weeks=11)
        for r in later:
            if r["week"] >= 9:
                r["tgt"] *= 5; r["recyd"] *= 5; r["att"] *= 2; r["car"] *= 3; r["rushyd"] *= 4
        b, _ = run(later)
        self.assertEqual({p: v["means"] for p, v in a.items()}, {p: v["means"] for p, v in b.items()})

    def test_fewer_than_four_games_refused(self):
        with self.assertRaises(PoolError):
            run(season(weeks=3), target=(2026, 4))


class Distributions(unittest.TestCase):
    def test_additive_cdf_monotone_bounded(self):
        d = PARAMS["dispersion"][M.QB_RUSH]
        vals = [M.additive_cdf(d, 5.0, x) for x in range(-20, 40)]
        self.assertEqual(vals, sorted(vals))
        self.assertEqual(M.additive_cdf(d, 5.0, -50), 0.0)
        self.assertEqual(M.additive_cdf(d, 5.0, 100), 1.0)
        self.assertAlmostEqual(M.additive_cdf(d, 5.0, 5.0), .5)

    def test_calibration_continuous_at_floor(self):
        p = dict(calibration={"Receptions": dict(a=0.3, b=0.9, floor=1.0)})
        self.assertAlmostEqual(M.calibrate(p, "Receptions", 1.0), M.calibrate(p, "Receptions", 1.0 - 1e-12), places=9)
        self.assertEqual(M.calibrate(p, "Receptions", 0.0), 0.0)

    def test_p_over_clipped_and_ordered(self):
        lo, hi = (M.p_over("Receptions", 4.0, line, PARAMS) for line in (2.5, 6.5))
        self.assertGreater(lo, hi)
        self.assertTrue(all(.01 <= M.p_over(m, 30.0, 30.5, PARAMS) <= .99 for m in M.YARDS))


class Scorer(unittest.TestCase):
    def sched(self):
        return {(2026, 16, "LA"): dict(starter=QB1, game="2026_16_LA_SEA", opp="SEA", margin=-3.5, total=38.5,
                                       gameday="2026-12-25", gametime="20:15")}

    def prop(self, ts, **kw):
        return dict(dict(src="x", order=("a",), day=date(2026, 12, 25), ts=ts, player="P One", team="LA",
                         game="LA @ SEA", market="Receptions", line="4.5", over="-110", under="-110", book="DK"), **kw)

    def test_freeze_rule(self):
        early = self.prop(datetime(2026, 12, 26, 0, 40, tzinfo=timezone.utc))
        c, _ = E.evaluate([early], [], self.sched(), PARAMS, outs_mode="none",
                          freeze_utc=datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(c["before_freeze"], 1)
        late = self.prop(datetime(2026, 12, 26, 1, 20, tzinfo=timezone.utc))
        c, _ = E.evaluate([late], [], self.sched(), PARAMS, outs_mode="none")
        self.assertEqual(c["captured_after_kickoff"], 1)

    def test_starter_rushing_yards_uses_qb_model(self):
        rows = []
        for w in range(1, 16):
            rows += [dict(row(QB1, w, team="LA", opp="SEA", att=30, car=3, rushyd=-3), name="P One"),
                     dict(row(RB1, w, team="LA", opp="SEA", car=20, rushyd=80, tgt=3, rec=2, recyd=10))]
        rows += [dict(row(QB1, 16, team="LA", opp="SEA", att=30, car=2, rushyd=4), name="P One")]
        p = self.prop(datetime(2026, 12, 26, 0, 40, tzinfo=timezone.utc), market="Rushing Yards", line="0.5")
        c, out = E.evaluate([p], rows, self.sched(), PARAMS, outs_mode="none")
        self.assertEqual(c["included"], 1, c)
        self.assertTrue(out[0]["qb_rush"])
        self.assertEqual(out[0]["y"], 1.0)

    def test_holm(self):
        res = E.holm({"WL2": (0.02, 400, -0.001), "WL3": (0.004, 400, -0.002)})
        self.assertEqual(res["WL3"]["verdict"], "PASS_HOLM")   # 0.004 < 0.0125
        self.assertEqual(res["WL2"]["verdict"], "PASS_HOLM")   # 0.02 < 0.025
        res = E.holm({"WL2": (0.02, 400, -0.001), "WL3": (0.015, 400, -0.001)})
        self.assertEqual({v["verdict"] for v in res.values()}, {"FAIL_HOLM"})  # 0.015 >= 0.0125 stops
        res = E.holm({"WL2": (0.5, 400, 0.01), "WL3": (0.001, 250, -0.01)})
        self.assertEqual(res["WL3"]["verdict"], "INCONCLUSIVE_N_BELOW_300")

    def test_forward_refuses_oracle_outs_and_non_local_out(self):
        with self.assertRaises(SystemExit):
            E.main(["FORWARD", "--nflverse", ".", "--freeze-utc", "2026-12-26T01:00:00Z", "--outs-mode", "oracle"])
        with self.assertRaises(SystemExit):
            E.main(["DIAGNOSTIC", "--nflverse", ".", "--out", "rows.json"])


class FrozenParams(unittest.TestCase):
    def test_params_fit_on_box_scores_only(self):
        p = json.loads((Path(__file__).parent / "params.json").read_text())
        self.assertEqual(p["meta"]["fit_seasons"], [2023, 2024, 2025])
        self.assertFalse(p["meta"]["price_data_used"])
        self.assertTrue(all("2026" not in k for k in p["meta"]["sources"] if k.startswith("stats_")))


if __name__ == "__main__":
    unittest.main()
