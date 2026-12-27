"""Synthetic league only (10 made-up teams, made-up plays and prices): no provider rows and no DraftKings price."""
from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from research.cbb_possession_sim import adapter as A, cbb_refresh as F, cbb_replay as RP, cbb_results as RS  # noqa: E402
from sportsedge.sim import NoModel, engines  # noqa: E402
from sportsedge.validation import forecast_grade as G, forecast_log as L  # noqa: E402
from tools import run_sim_board as RUN  # noqa: E402

M, T = A.M, pd.Timestamp
TEAMS = ["Aberville", "Bexley Tech", "Corwin", "Dunmore", "Eastlake", "Fenwick", "Garland St", "Holloway", "Ivor", "Juniper"]
FIRST = {2026: T("2025-11-10"), 2027: T("2026-11-09")}
TODAY = 12                                              # days 0-11 are final, day 12 is the board


def schedule(season, played):
    """Double round robin, one round a day at 00:00Z of the next day (7 PM Eastern)."""
    ring, rows = list(range(10)), []
    for day in range(18):
        for i in range(5):
            h, a = ring[i], ring[9 - i]
            if (day + i) % 2:
                h, a = a, h
            date = FIRST[season] + timedelta(days=day)
            r = {"game_id": season * 1000 + day * 5 + i, "season": season, "game_date": date.date(), "home_id": h + 1, "away_id": a + 1,
                 "start_date": (date + timedelta(days=1)).strftime("%Y-%m-%dT%H:%MZ"), "neutral_site": i == 4,
                 "status_type_name": "STATUS_FINAL" if day < played else "STATUS_SCHEDULED"}
            for s, t in (("home", h), ("away", a)):
                r.update({f"{s}_location": TEAMS[t], f"{s}_display_name": TEAMS[t] + " Owls", f"{s}_short_display_name": TEAMS[t], f"{s}_abbreviation": f"T{t}X"})
            rows.append(r)
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return pd.DataFrame(rows)


def play(s, rng):
    """(play-by-play, player box, team box) of the final games; fills the scores and half scores into s."""
    pbp, box, team = [], [], []
    for g in s.itertuples():
        if g.status_type_name != "STATUS_FINAL":
            continue
        score, half = [0, 0], [[0, 0], [0, 0]]
        for n in range(130):
            side, per = n % 2, 1 + (n >= 65)
            x, sec = rng.random(), 1190 - 18 * (n % 65)
            kind, text, pts = (("Lost Ball Turnover", "bad pass turnover", 0) if x < .16 else ("LayUpShot", "makes layup", 2) if x < .40 else
                               ("LayUpShot", "misses layup", 0) if x < .48 else
                               ("JumpShot", "makes 12-foot jumper", 2) if x < .50 else ("JumpShot", "misses 12-foot jumper", 0) if x < .53 else
                               ("MadeFreeThrow", "makes free throw 1 of 1", 1) if x < .55 else ("JumpShot", "makes 24-foot three point jumper", 3) if x < .69 + .01 * (g.home_id + side) / 10
                               else ("JumpShot", "misses 24-foot three point jumper", 0))
            if n == 129 and score[0] == score[1]:
                kind, text, pts = "LayUpShot", "makes layup", 2
            score[side] += pts
            half[side][per - 1] += pts
            pbp.append((g.game_id, n, per, sec // 60, sec % 60, kind, "P " + text, (g.home_id, g.away_id)[side], pts > 0, g.home_id, g.away_id, *score, None, None, 5.))
        for side, tid in enumerate((g.home_id, g.away_id)):
            left = score[side]
            for p in range(9):
                pts = left if p == 7 else min(left, int(rng.integers(4, 12))) if p < 7 else np.nan
                left -= 0 if p == 8 else pts
                x = lambda v: v if p < 8 else np.nan
                box.append({"game_id": g.game_id, "season": g.season, "athlete_id": tid * 100 + p, "athlete_display_name": f"Pat Q{chr(97 + p)}{chr(96 + tid)}", "team_id": tid,
                            "starter": p < 5, "minutes": x(25.), "points": pts, "field_goals_made": x(pts // 2 if p < 8 else 0), "three_point_field_goals_made": x(pts // 6 if p < 8 else 0),
                            "free_throws_made": x(1.), "offensive_rebounds": x(1.), "defensive_rebounds": x(3.), "rebounds": x(4.), "assists": x(2.), "steals": x(1.), "blocks": x(0.), "turnovers": x(1.)})
            team.append({"game_id": g.game_id, "team_id": tid, "team_score": score[side]})
            for c, v in (("score", score[side]), ("linescores", str([{"value": float(q), "displayValue": str(q), "period": float(k + 1)} for k, q in enumerate(half[side])]))):
                col = ("home_", "away_")[side] + c
                if col not in s:
                    s[col] = None if c == "linescores" else 0
                s.loc[g.Index, col] = v
    return pd.DataFrame(pbp, columns=M.extract.COLUMNS), pd.DataFrame(box), pd.DataFrame(team)


def make_raw(raw):
    rng = np.random.default_rng(5)
    old = schedule(2026, 18)
    pbp, box, _ = play(old, rng)
    poss = M.extract.possessions(pbp)
    g = M.ratings.games_table(old, poss, M.extract.half_scores(pbp))
    M.ratings.design(g, M.ratings.rate_rows(poss)).to_parquet(raw / "design.parquet")
    M.players.box_rows(box, g).to_parquet(raw / "pbox.parquet")
    new = schedule(2027, TODAY + 1)                    # the file as it stands the day after the board
    pbp, box, team = play(new, rng)
    for k, t in (("mbb_schedule", new), ("play_by_play", pbp), ("player_box", box), ("team_box", team)):
        t.to_parquet(raw / f"{k}_2027.parquet")
    return new


NOW = T("2026-11-21T18:00Z")                            # noon Central on day 12
TIP = "2026-11-22T00:00:00Z"


class Board(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name).resolve()
        cls.raw, cls.inputs = cls.dir / "raw", cls.dir / "inputs"
        cls.raw.mkdir()
        cls.schedule = make_raw(cls.raw)
        cls.day = FIRST[2027] + timedelta(days=TODAY)
        F.refresh(cls.raw, cls.inputs, 2027, before=str(cls.day.date()))
        cls.today = cls.schedule[pd.to_datetime(cls.schedule.game_date) == cls.day]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def event(self, i=0, **kw):
        g = self.today.iloc[i]
        return {"sport": "CBB", "event_id": f"E{i}", "home": g.home_location, "away": g.away_location, "start_utc": TIP,
                "now_utc": NOW.isoformat(), "players": [], **kw}

    def sim(self, i=0, inputs=None, n=400, seed=7, **kw):
        return A.simulate(self.event(i, **kw), n=n, seed=seed, inputs=inputs or self.inputs)

    def refuses(self, code, *a, **kw):
        with self.assertRaises(NoModel) as e:
            self.sim(*a, **kw)
        self.assertIn(code, str(e.exception))

    def copy(self, before=None):
        d = Path(tempfile.mkdtemp(dir=self.dir))
        F.refresh(self.raw, d, 2027, before=before or str(self.day.date()))
        return d

    def test_an_unplayed_game_gets_joint_draws_that_add_up(self):
        d, again, other = self.sim(), self.sim(), self.sim(1)
        self.assertEqual((d.digest(), d.seed, d.sport, d.event_id), (again.digest(), again.seed, "CBB", "E0"))
        self.assertNotEqual(d.seed, other.seed)
        self.assertEqual(d.asof_utc, "2026-11-21T02:00:00Z")          # the last tip before today plus two hours
        h = d.col("HOME", "POINTS")
        self.assertTrue((h != d.col("AWAY", "POINTS")).all())
        tid = int(self.today.iloc[0].home_id)
        self.assertTrue((sum(d.col(str(tid * 100 + p), "POINTS") for p in range(8)) + d.col("OTHER_HOME", "POINTS") == h).all())
        self.assertTrue((d.col(A.name_id(f"Pat Qa{chr(96 + tid)}"), "3PM") == d.col(str(tid * 100), "3PM")).all())
        self.assertFalse(d.has(str(tid * 100 + 8), "POINTS"))          # listed every night, never played

    def test_ratings_are_the_backtests_for_that_date(self):
        I = A.open_inputs(self.inputs)
        whole = self.copy(before="2027-01-01")
        d = pd.concat([pd.read_parquet(self.raw / "design.parquet"), pd.read_parquet(whole / "design.parquet")], ignore_index=True)
        p = M.build.pregame(d)
        for g in self.today.itertuples():
            r = I.rates(A.find_game(I.entities, I.schedule, g.home_location, g.away_location, T(TIP)))
            z = p[p.game_id == g.game_id].set_index("is_home")
            for k in M.build.RIDGE:
                np.testing.assert_allclose(r[k][0], [z.loc[True, k], z.loc[False, k]], atol=1e-9)

    def test_later_results_change_nothing_and_no_result_is_in_the_directory(self):
        whole = self.copy(before="2027-01-01")
        after = (NOW + pd.Timedelta(days=1)).isoformat()
        a, b = self.sim(inputs=whole, now_utc=after), self.sim(now_utc=after)
        self.assertEqual(a.digest(), b.digest())
        for f in ("schedule.parquet", "games.parquet"):
            self.assertFalse([c for c in pd.read_parquet(whole / f) if "score" in c or "status" in c])

    def test_a_neutral_floor_is_neutral_and_may_be_listed_either_way(self):
        i = next(i for i in range(5) if self.today.iloc[i].neutral_site)
        I, g = A.open_inputs(self.inputs), self.today.iloc[i]
        find = lambda h, a, **kw: A.find_game(I.entities, I.schedule, h, a, T(TIP), **kw)
        r, s = I.rates(find(g.home_location, g.away_location)), I.rates(find(g.away_location, g.home_location))
        for k in r:
            np.testing.assert_allclose(r[k], s[k][:, ::-1])
        home = self.today[~self.today.neutral_site].iloc[0]
        with self.assertRaisesRegex(NoModel, "HOME_AWAY_REVERSED"):
            find(home.away_location, home.home_location)
        h, a = self.today.home_location.iloc[:2]
        with self.assertRaisesRegex(NoModel, "GAME_NOT_IN_SCHEDULE"):
            find(h, a)
        site, flat = I.rates(find(h, a, neutral=False)), I.rates(find(h, a, neutral=True))
        self.assertAlmostEqual((site["ppp"] - flat["ppp"])[0, 0], I.ratings(self.day)["ppp"]["edge"] / 2)

    def test_bad_inputs_are_refused_by_name(self):
        self.refuses("MISSING_INPUT:DIRECTORY", inputs=self.dir / "nowhere")
        d = self.copy()
        (d / "players.parquet").unlink()
        self.refuses("MISSING_INPUT:players.parquet", inputs=d)
        d = self.copy()
        (d / "games.parquet").write_bytes((self.copy(before="2026-11-15") / "games.parquet").read_bytes())
        self.refuses("CHANGED_INPUT:games.parquet", inputs=d)
        self.refuses("STALE_INPUT:games.parquet:HAS_2026-11-19_NEEDS_2026-11-20", inputs=self.copy(before="2026-11-20"))
        self.refuses("FUTURE_DATED_INPUT:games.parquet", inputs=self.copy(before="2026-11-23"))
        self.refuses("UNKNOWN_TEAM", home="Nowhere Poly")
        self.refuses("EVENT_TIME_REQUIRED", start_utc="")

    def test_a_half_filled_day_is_refused(self):
        raw = Path(tempfile.mkdtemp(dir=self.dir))
        for f in self.raw.iterdir():
            (raw / f.name).write_bytes(f.read_bytes())
        p = pd.read_parquet(raw / "play_by_play_2027.parquet")
        p[~p.game_id.isin(self.schedule.game_id[(TODAY - 1) * 5:(TODAY - 1) * 5 + 3])].to_parquet(raw / "play_by_play_2027.parquet")
        F.refresh(raw, raw / "in", 2027, before=str(self.day.date()))
        self.refuses("INCOMPLETE_INPUT:games.parquet:2026-11-20", inputs=raw / "in")

    def test_the_active_list_and_the_board_decide_who_plays(self):
        g = self.today.iloc[0]
        d, tid = self.copy(), int(g.home_id)
        star, bench = str(tid * 100), str(tid * 100 + 1)
        name = lambda pid: f"Pat Q{chr(97 + int(pid) % 100)}{chr(96 + tid)}"
        note = lambda *rows: (d / "active.csv").write_text("game_date,team,player,status,asof_utc\n" + "\n".join(rows) + "\n")
        day = str(self.day.date())
        note(f"{day},{g.home_location},{name(star)},IN,2026-11-21T15:00:00Z", f"{day},{g.home_location},{name(star)},OUT,2026-11-21T17:00:00Z")
        x = self.sim(inputs=d, players=[name(star), name(bench)])
        self.assertFalse(x.has(star, "POINTS"))
        self.assertTrue(x.has(bench, "POINTS"))
        self.assertEqual(x.asof_utc, "2026-11-21T17:00:00Z")
        note(f"{day},{g.home_location},{name(star)},OUT,2026-11-21T19:00:00Z")
        self.refuses("FUTURE_DATED_INPUT:active.csv", inputs=d)
        note(f"{day},{g.home_location},{name(star)},MAYBE,2026-11-21T17:00:00Z")
        self.refuses("INVALID_INPUT:active.csv", inputs=d)

    def test_board_to_report(self):
        rows = []
        for i in range(2):
            g, e = self.today.iloc[i], self.event(i)
            base = {"sport": "CBB", "home": e["home"], "away": e["away"], "dk_event_id": e["event_id"], "period": "FG", "tip_utc": TIP,
                    "captured_utc": "2026-11-21T17:00:00Z", "price_a": "-110", "price_b": "-110"}
            who = f"Pat Qa{chr(96 + int(g.home_id))}"
            rows += [{**base, "market": "Spread", "line": "-1.5"}, {**base, "market": "Total", "line": "140.5"}, {**base, "market": "Total", "period": "1H", "line": "70.5"},
                     {**base, "market": "Moneyline", "price_a": "-120", "price_b": "+100"}, {**base, "market": "Team Total", "team": e["away"], "line": "69.5"},
                     {**base, "market": "points_at_least", "player": who, "line": "10", "price_a": "+105", "price_b": ""},
                     {**base, "market": "Pts + Ast", "player": who, "line": "9.5"},
                     {**base, "market": "Points", "player": "Nobody Here", "line": "9.5"}]
        from unittest import mock
        log = self.dir / "log.sqlite3"
        with mock.patch.dict(engines.ENGINES, {"cbb_possession": "research.cbb_possession_sim.adapter:ENGINE"}):
            out = RUN.run(RUN.load_board("CBB", RP.as_csv(rows)), sport="CBB", engine="cbb_possession", book="DraftKings", log=log, n=500,
                          inputs=self.inputs, now=NOW.to_pydatetime())
        self.assertEqual(out["receipt"]["counts"], {"PRICED": 14, "NO_MODEL": 2, "NO_PRICE": 0, "WITHHELD": 0})
        self.assertFalse(out["receipt"]["log"]["refused"])
        events = RS.log_events(L.read(log))
        doc, missing = RS.build(self.raw, 2027, events, "2026-11-23T12:00:00Z")
        self.assertEqual((len(doc["events"]), missing, doc["origin"]), (2, {}, "ESPN"))
        path = [self.dir / "a.json", self.dir / "b.json"]
        path[0].write_text(json.dumps(doc))
        path[1].write_text(json.dumps({**doc, "origin": "MADE UP SECOND SOURCE"}))
        later = (NOW + pd.Timedelta(days=3)).to_pydatetime()
        one = G.grade(log, [G.load_results(path[0])], now=later)
        self.assertEqual(one["counts"], {"HELD:SECOND_SOURCE_MISSING": 26})
        two = G.grade(log, [G.load_results(p) for p in path], now=later)
        self.assertEqual(two["counts"], {"SETTLED": 26})

    def test_results_are_left_out_when_the_files_disagree(self):
        g = self.today.iloc[0]
        ev, gid, tid = [{k: self.event()[k] for k in ("event_id", "home", "away", "start_utc")}], g.game_id, int(g.home_id)
        raw = Path(tempfile.mkdtemp(dir=self.dir))
        for k in ("mbb_schedule", "player_box", "team_box"):
            (raw / f"{k}_2027.parquet").write_bytes((self.raw / f"{k}_2027.parquet").read_bytes())
        make = lambda events=ev: RS.build(raw, 2027, events, "2026-11-23T12:00:00Z")
        e = make()[0]["events"][0]
        self.assertEqual((e["status"], sum(e["home_periods"]), e["home_score"]), ("final", g.home_score, g.home_score))
        self.assertEqual((e["players"][str(tid * 100)]["participated"], e["players"][str(tid * 100 + 8)]["participated"]), (True, False))
        self.assertEqual(e["players"][str(tid * 100)], e["players"][A.name_id(f"Pat Qa{chr(96 + tid)}")])
        b = pd.read_parquet(raw / "player_box_2027.parquet")
        b.loc[(b.game_id == gid) & (b.athlete_id == tid * 100), "points"] += 1
        b.to_parquet(raw / "player_box_2027.parquet")
        self.assertNotIn(str(tid * 100), make()[0]["events"][0]["players"])
        t = pd.read_parquet(raw / "team_box_2027.parquet")
        t.loc[(t.game_id == gid) & (t.team_id == tid), "team_score"] += 1
        t.to_parquet(raw / "team_box_2027.parquet")
        e = make()[0]["events"][0]
        self.assertNotIn("home_score", e)
        self.assertIn("away_score", e)
        self.assertEqual(make([{**ev[0], "home": "Nowhere Poly"}])[0]["events"], [])
        two = make([ev[0], {**ev[0], "home": ev[0]["home"] + " Owls"}])[0]["events"]      # the board changed its wording
        self.assertEqual([("event_id" in e, e["home_team"]) for e in two], [(False, ev[0]["home"]), (False, ev[0]["home"] + " Owls")])
        self.assertIsNone(RS.halves("[{'value': 30.0}\n {'value': 31.0}]", 62))
        self.assertEqual(RS.halves("[{'value': 30.0}\n {'value': 31.0} {'value': 9.0}]", 70), [30, 31, 9])


class Isolation(unittest.TestCase):
    def test_other_engines_modules_with_the_same_names_are_neither_used_nor_replaced(self):
        code = ("import os, sys, types\n"
                f"sys.path.insert(0, {str(ROOT)!r})\n"
                "from research.cbb_possession_sim.adapter import OWN\n"
                "import importlib\n"
                "fakes = {n: types.ModuleType(n) for n in OWN}\n"
                "sys.modules.update(fakes); path = list(sys.path); os.environ.pop('OPENBLAS_NUM_THREADS', None)\n"
                "import research.cbb_possession_sim.adapter as A\n"
                "A = importlib.reload(A)\n"
                "assert all(sys.modules[n] is m for n, m in fakes.items())\n"
                "assert sys.path == path and 'OPENBLAS_NUM_THREADS' not in os.environ\n"
                "assert all(getattr(A.M, n).__file__ == str(A.HERE / (n + '.py')) for n in OWN)\n"
                "assert A.M.board.MU is A.M.matchup and A.M.matchup.S is A.M.sim and A.M.dk.join\n"
                "import research.cbb_possession_sim.cbb_refresh, research.cbb_possession_sim.cbb_results, research.cbb_possession_sim.cbb_replay\n"
                "assert all(sys.modules[n] is m for n, m in fakes.items())\n")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=tempfile.gettempdir(), env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
