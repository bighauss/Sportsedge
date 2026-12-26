"""WL2 unit tests (synthetic box scores; no real prices)."""
import math
import unittest
from datetime import date, datetime, timezone

from research.nfl_props_wl2 import evaluate as E
from research.nfl_props_wl2 import model as M

QB1, QB2, WR1, WR2, WR3, RB1, TE1 = (f"00-00000{i:02}" for i in range(1, 8))
ROLE = {QB1: "QB", QB2: "QB", WR1: "WR", WR2: "WR", WR3: "WR", RB1: "RB", TE1: "TE"}


def row(pid, week, *, att=0, tgt=0, car=0, rec=0, recyd=0, rushyd=0, comp=0, passyd=0, team="AAA"):
    return dict(team=team, season=2026, week=week, game_id=f"g{week}-{team}", pid=pid, name=pid, role=ROLE[pid],
                snap=.5, att=att, tgt=tgt, car=car, rec=rec, recyd=recyd, rushyd=rushyd, comp=comp,
                passyd=passyd, passtd=0)


def season(weeks=8, wr3_until=2, qb=QB1):
    """WR3 plays only weeks 1..wr3_until (a season-long out); QB1 throws every pass."""
    rows = []
    for w in range(1, weeks + 1):
        g = [row(qb, w, att=34, car=3, comp=22, passyd=240), row(WR1, w, tgt=9, rec=6, recyd=80),
             row(WR2, w, tgt=7, rec=4, recyd=50), row(RB1, w, tgt=4, car=20, rec=3, recyd=20, rushyd=90),
             row(TE1, w, tgt=6, rec=4, recyd=40)]
        if w <= wr3_until:
            g.append(row(WR3, w, tgt=6, rec=4, recyd=55))
        rows += g
    tot = {}
    for r in rows:
        t = tot.setdefault(r["game_id"], [0, 0]); t[0] += r["att"]; t[1] += r["car"]
    for r in rows:
        r["t_att"], r["t_car"] = tot[r["game_id"]]
    return rows


def run(rows, starter=QB1, target=(2026, 9), outs=()):
    bt, bs = M.index(rows)
    return M.project(bt, bs, "AAA", target, starter, outs=outs)


def totals(rows, target=(2026, 9)):
    bt, _ = M.index(rows)
    return M.team_volume(bt, "AAA", target)[2]


class Conservation(unittest.TestCase):
    def test_players_plus_left_equals_team_totals(self):
        rows = season()
        proj, left = run(rows)
        tot = totals(rows)
        for k in ("att", "tgt", "car"):
            self.assertAlmostEqual(sum(v["opp"][k] for v in proj.values()) + left[k], tot[k], places=9)
            self.assertAlmostEqual(left[k], 0.0, places=9)


class Starter(unittest.TestCase):
    def test_new_starter_gets_whole_qb_pool(self):
        rows = season()  # QB2 never threw a pass
        proj, _ = run(rows, starter=QB2)
        tot = totals(rows)
        self.assertAlmostEqual(proj[QB2]["opp"]["att"], tot["att"])
        self.assertAlmostEqual(proj[QB2]["means"]["Pass Attempts"], tot["att"])
        self.assertNotIn("Pass Attempts", proj.get(QB1, {"means": {}})["means"])
        self.assertGreater(proj[QB2]["means"]["Passing Yards"], 100)  # league-mean rates, not zero

    def test_starter_split_history(self):
        rows = season(qb=QB1)
        for r in rows:  # QB2 took the last two games
            if r["pid"] == QB1 and r["week"] >= 7:
                r["pid"], r["name"] = QB2, QB2
        proj, _ = run(rows, starter=QB1)  # QB1 returns
        self.assertAlmostEqual(proj[QB1]["opp"]["att"], totals(rows)["att"])
        self.assertEqual(proj.get(QB2, {"opp": {"att": 0.0}})["opp"]["att"], 0.0)


class Redistribution(unittest.TestCase):
    def test_season_long_out_volume_goes_to_role_peers(self):
        rows = season(wr3_until=2)
        bt, _ = M.index(rows)
        past, hist, tot = M.team_volume(bt, "AAA", (2026, 9))
        roles = {r["pid"]: r["role"] for g in past[-3:] for r in g}
        self.assertNotIn(WR3, roles)
        from research.nfl_usage_props.opportunity_pool import allocate
        raw = allocate(hist, team="AAA", target=(2026, 9), roster_roles=roles, inactive_ids=(), totals=tot,
                       decay=M.DECAY)
        proj, left = run(rows)
        gain = {p: proj[p]["opp"]["tgt"] - raw["players"][p]["tgt"] for p in (WR1, WR2, RB1, TE1)}
        self.assertGreater(raw["residual"]["tgt"], 0)
        self.assertAlmostEqual(sum(gain.values()), raw["residual"]["tgt"])
        self.assertGreater(gain[WR1] + gain[WR2], gain[RB1] + gain[TE1])  # WR3's volume went to WRs
        self.assertAlmostEqual(left["tgt"], 0.0)

    def test_known_out_moves_to_same_role(self):
        rows = season()
        base, _ = run(rows)
        proj, left = run(rows, outs={WR1})
        self.assertNotIn(WR1, proj)
        self.assertGreater(proj[WR2]["opp"]["tgt"] - base[WR2]["opp"]["tgt"],
                           proj[TE1]["opp"]["tgt"] - base[TE1]["opp"]["tgt"])
        self.assertAlmostEqual(sum(v["opp"]["tgt"] for v in proj.values()) + left["tgt"], totals(rows)["tgt"])

    def test_qb_out_is_ignored_for_starter(self):
        proj, _ = run(season(), outs={QB1})
        self.assertIn(QB1, proj)


class Leakage(unittest.TestCase):
    def test_target_week_and_later_rows_change_nothing(self):
        rows = season(weeks=8)
        a, _ = run(rows)
        later = season(weeks=11)
        for r in later:
            if r["week"] >= 9:
                r["tgt"] *= 5; r["recyd"] *= 5; r["att"] *= 2; r["t_att"] *= 2
        M._CACHE.clear()
        b, _ = run(later)
        self.assertEqual({p: v["means"] for p, v in a.items()}, {p: v["means"] for p, v in b.items()})

    def test_fewer_than_four_games_refused(self):
        from research.nfl_usage_props.opportunity_pool import PoolError
        with self.assertRaises(PoolError):
            run(season(weeks=3), target=(2026, 4))


class Distributions(unittest.TestCase):
    def test_negbin_tends_to_poisson(self):
        for k in (0, 3, 7):
            self.assertAlmostEqual(M.nb_cdf(k, 4.0, 1e7), M.nb_cdf(k, 4.0, None), places=5)

    def test_negbin_wider_than_poisson(self):
        self.assertGreater(1 - M.nb_cdf(8, 5.0, 3.0), 1 - M.nb_cdf(8, 5.0, None))

    def test_gamma_shape_one_is_exponential(self):
        self.assertAlmostEqual(M.gamma_cdf(10, 20, 1.0), 1 - math.exp(-0.5), places=9)
        self.assertAlmostEqual(M.gamma_cdf(60, 20, 1.0), 1 - math.exp(-3), places=9)

    def test_ratio_cdf_monotone_and_bounded(self):
        d = dict(dist="empirical_ratio", edges=[10.0], q=[[0, 0, .5, 1, 2], [0, .5, 1, 1.5, 3]])
        vals = [M.ratio_cdf(d, 20, z / 10) for z in range(0, 40)]
        self.assertEqual(vals, sorted(vals))
        self.assertEqual(M.ratio_cdf(d, 20, 5.0), 1.0)
        self.assertAlmostEqual(M.ratio_cdf(d, 20, 1.0), .5)
        p = M.p_over("Receiving Yards", 20, 19.5, dict(dispersion={"Receiving Yards": d}))
        self.assertTrue(.01 <= p <= .99)


class Scorer(unittest.TestCase):
    def sched(self):
        return {(2026, 16, "LA"): dict(starter=QB1, game="2026_16_LA_SEA", margin=-3.5, total=38.5,
                                       gameday="2026-12-25", gametime="20:15")}

    def prop(self, ts, order, **kw):
        return dict(dict(src="x", order=order, day=date(2026, 12, 25), ts=ts, player="P One", team="LA",
                         game="LA @ SEA", market="Receptions", line="4.5", over="-110", under="-110", book="DK"), **kw)

    def test_novig(self):
        self.assertAlmostEqual(E.novig(-110, -110), .5)
        self.assertAlmostEqual(E.novig(+100, -120), (100 / 200) / (100 / 200 + 120 / 220))

    def test_kickoff_and_freeze_rules(self):
        ko = E.kickoff(self.sched()[2026, 16, "LA"])
        self.assertEqual(ko, datetime(2026, 12, 26, 1, 15, tzinfo=timezone.utc))
        late = self.prop(datetime(2026, 12, 26, 1, 20, tzinfo=timezone.utc), ("b",))
        c, out = E.evaluate([late], [], self.sched(), {}, outs_mode="none")
        self.assertEqual(c["captured_after_kickoff"], 1)
        early = self.prop(datetime(2026, 12, 26, 0, 40, tzinfo=timezone.utc), ("a",))
        c, out = E.evaluate([early], [], self.sched(), {}, outs_mode="none",
                            freeze_utc=datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(c["before_freeze"], 1)  # kickoff before the freeze: game not eligible
        c, out = E.evaluate([early], [], self.sched(), {}, outs_mode="none",
                            freeze_utc=datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc))
        self.assertNotIn("before_freeze", c)  # kickoff after the freeze: eligible
        undated = self.prop(None, ("a",))
        c, _ = E.evaluate([undated], [], self.sched(), {}, outs_mode="none",
                          freeze_utc=datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc))
        self.assertEqual(c["no_capture_time"], 1)

    def test_one_capture_per_prop_last_pregame(self):
        a = self.prop(datetime(2026, 12, 26, 0, 10, tzinfo=timezone.utc), ("2026-12-25", "00:10", 0), line="3.5")
        b = self.prop(datetime(2026, 12, 26, 0, 50, tzinfo=timezone.utc), ("2026-12-25", "00:50", 0), line="4.5")
        c, _ = E.evaluate([b, a], [], self.sched(), {}, outs_mode="none")
        self.assertEqual(c["captures_kept_or_superseded"], 2)
        self.assertEqual(c["POOL_FEWER_THAN_4_TEAM_GAMES"], 1)  # one prop survived dedupe, then held

    def test_forward_refuses_oracle_outs(self):
        with self.assertRaises(SystemExit):
            E.main(["FORWARD", "--nflverse", ".", "--params", "x", "--freeze-utc", "2026-12-26T01:00:00Z",
                    "--outs-mode", "oracle"])


if __name__ == "__main__":
    unittest.main()
