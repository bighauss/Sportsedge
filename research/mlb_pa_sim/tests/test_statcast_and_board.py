"""Offline tests: pitch trees, trailing Statcast features, residual model, calendar walk, board pricing."""
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research.mlb_pa_sim import dk_check, etl, fit, forecast, frame, pitches, quality, sim
from research.mlb_pa_sim.tests.test_mlb_pa_sim import LG, game, tables
from sportsedge.sim import Leg, combo
from sportsedge.sim.price_board import price_board


def test_trees_find_an_interaction_and_ignore_noise():
    r = np.random.default_rng(1)
    X = r.random((6000, 3))
    f = lambda X: .3 * ((X[:, 0] > .5) & (X[:, 1] > .5))
    y = f(X) + r.normal(0, .1, 6000)
    T = pitches.Trees(depth=3, rounds=40, leaf=20).fit(X, y)
    new = r.random((2000, 3))
    assert np.abs(T.predict(new) - f(new)).mean() < .03


def daily(day_rows, cols):
    d = {}
    for day, p, v in day_rows:
        x = np.zeros((1, len(cols)))
        for k, a in v.items():
            x[0, cols.index(k)] = a
        d.setdefault(day, []).append((p, x))
    return {k: (np.array([p for p, _ in v]), np.concatenate([x for _, x in v])) for k, v in d.items()}


COLS = sorted({c for s in quality.SPEC.values() for c in s[2:4]} | {f"{a}{g}" for g in range(pitches.NG) for a in (
    "n", "swing", "whiff", "bip", "xwoba")})


def _quality(last_whiffs):
    rows = [(1, 1, dict(n=1000, whiff=200)), (1, 2, dict(n=1000, whiff=80)), (5, 1, dict(n=100, whiff=last_whiffs))]
    ix = {c: i for i, c in enumerate(COLS)}
    return quality.Quality({"pit": (daily(rows, COLS), ix), "bat": (daily([(1, 0, dict(swing=300, whiff=50, n=600))], COLS), ix)}, 3)


def test_features_use_earlier_days_only_and_shrink():
    a, b = _quality(0).to(5), _quality(100).to(5)
    z = a.z(np.array([0, 0, 0]), np.array([0, 1, 2]))
    assert np.array_equal(z, b.z(np.array([0, 0, 0]), np.array([0, 1, 2])))      # day 5 is not known on day 5
    k = quality.NAMES.index("p_whiff")
    assert z[1, k] > 0 > z[2, k] and abs(z[0, k]) < 1e-9                         # an unseen pitcher is average
    assert (.2 - .14) * .5 < z[1, k] * .02 < .2 - .14                           # pulled toward the league's 14%
    c, d = _quality(0).to(6), _quality(100).to(6)
    assert c.z(np.array([0]), np.array([1]))[0, k] < d.z(np.array([0]), np.array([1]))[0, k]


def test_residual_model_recovers_a_signal_and_stays_put_without_one():
    r = np.random.default_rng(2)
    n, p = 60000, LG / LG.sum()
    Z = r.normal(size=(n, 2))
    B = np.zeros((9, 2))
    B[0, 0] = .2
    q = quality.softmax(np.log(p) + Z @ B.T)
    cls = (r.random(n)[:, None] > np.cumsum(q, 1)).sum(1).clip(0, 8)
    coef = quality.fit(np.tile(np.log(p), (n, 1)), Z, cls, 50.0)
    gap = coef[0, :2] - coef[[1, 3, 7, 8], :2].mean(0)
    assert abs(gap[0] - .2) < .04 and abs(gap[1]) < .04
    out = quality.apply(np.tile(p, (2, 1)), np.array([[-1., 0.], [1., 0.]]), coef, cols=[0, 1])
    assert np.allclose(out.sum(1), 1) and out[0, 0] < p[0] < out[1, 0]


def season(days=6, seed=0):
    """Two clubs, one game a day, three pitchers each; random outcomes. Mirrors frame.load()."""
    r, rows, games = np.random.default_rng(seed), [], []
    for g in range(days):
        score = [0, 0]
        for inning in range(1, 10):
            for top in (True, False):
                me, other = (10, 20) if top else (20, 10)
                for _ in range(5):
                    k = sum(x["game_pk"] == g and x["top"] == top for x in rows)
                    c = int(r.choice(9, p=LG / LG.sum()))
                    lead = score[0] - score[1] if top else score[1] - score[0]
                    rows.append(dict(game_pk=g, idx=len(rows), inning=inning, top=top, batter=100 * me + k % 9,
                                     pitcher=100 * other + 50 + (0 if inning < 6 else inning % 2 + 1), is_sp=inning < 6,
                                     cls=c, slot=k % 9, team_pa=k, stand="L" if k % 3 else "R", p_throws="R", npitch=4,
                                     fielder_2=100 * other, season=2023, bat_lead=lead, pitcher_bats=False, runs=0,
                                     known=100 + g, day=100 + g, ump=7, venue_id=3, home_team_id=20, away_team_id=10,
                                     game_type="R"))
        games.append(dict(game_pk=g, day=100 + g, known=100 + g, season=2023, game_type="R", home_team_id=20, away_team_id=10,
                          venue_id=3, ump=7, double_header="N", game_datetime=f"2023-04-{g + 1:02d}T23:00:00Z"))
    pa = pd.DataFrame(rows)
    pa["bf_before"] = pa.groupby(["game_pk", "pitcher"]).cumcount()
    C = lambda *v: frame.Coder(np.unique(np.concatenate([[0], *v])))
    code = dict(player=C(pa.batter, pa.pitcher, pa.fielder_2), park=C([3]), ump=C([7]), team=C([10, 20]))
    return SimpleNamespace(pa=pa, games=pd.DataFrame(games), code=code)


def test_inputs_do_not_change_when_the_forecast_day_is_rewritten():
    beta = np.zeros((sim.CATS, 11))
    a, b, c = season(), season(), season()
    today = (b.pa.day >= 105).to_numpy()
    b.pa.loc[today, "cls"], b.pa.loc[today, "npitch"], b.pa.loc[today, "bat_lead"] = etl.HR, 9, 5
    c.pa.loc[c.pa.day == 104, "cls"] = etl.HR
    got = [list(forecast.build_inputs(x, [2023], None, beta))[-1][1] for x in (a, b, c)]
    assert got[0].sha256() == got[1].sha256() != got[2].sha256()
    assert np.allclose(got[0].p.sum(-1), 1) and got[0].starters == ("1050", "2050")
    assert got[2].p[0, :9, 0, etl.HR].mean() > got[0].p[0, :9, 0, etl.HR].mean()


def test_every_mlb_family_prices_from_one_run():
    T, g = tables(), game()
    d = sim.joint_draws(g, sim.simulate([g], T, n=4000, seed=5), 0, T)
    base = {"sport": "MLB", "away": "A", "home": "B", "period": "FG", "player": "", "price_a": "-110", "price_b": "-110",
            "dk_event_id": "e", "tip_utc": "2026-04-01T18:00:00Z", "captured_utc": "2026-04-01T17:30:00Z"}
    rows = [{**base, "market": m, "line": x, "player": p, "period": per} for m, x, p, per in (
        ("ML", "", "", "FG"), ("ML", "", "", "F5"), ("SPREAD", "-1.5", "", "FG"), ("ALT_SPREAD", "-3.5", "", "FG"),
        ("TOTAL", "8.5", "", "FG"), ("ALT_TOTAL", "11.5", "", "FG"), ("TOTAL", "4.5", "", "F5"), ("NRFI", "", "", "FG"),
        ("pitcher_k", "4.5", "ph", "FG"), ("pitcher_outs", "17.5", "ph", "FG"), ("pitcher_hits", "5.5", "ph", "FG"),
        ("pitcher_er", "2.5", "ph", "FG"), ("pitcher_walks", "1.5", "ph", "FG"), ("hits", "0.5", "a1", "FG"),
        ("total_bases", "1.5", "a1", "FG"), ("home_runs", "0.5", "a1", "FG"), ("rbi", "0.5", "a1", "FG"),
        ("runs", "0.5", "a1", "FG"), ("hits_runs_rbi", "1.5", "a1", "FG"), ("stolen_bases", "0.5", "a1", "FG"))]
    out = price_board({"e": d}, rows, resolve_player=lambda r: r["player"])["rows"]
    state = {(r["board_market"], i): (r["state"], r.get("reason")) for i, r in enumerate(out)}
    assert [k for k, v in state.items() if v[0] != "PRICED"] == [("stolen_bases", 19)], state
    assert all(r["stake_u"] == 0 for r in out)
    legs = (Leg("ML", "AWAY"), Leg("OU", "OVER", .5, subject="a1", stat="RUNS"))
    c = combo.price_combo(d, legs, rule="LOSE")
    assert c["p_all_win"] > d.joint(legs)["p_independent"]
    assert combo.to_batch(d, model_sha256="sha256:" + "ab" * 32,
                          generated_at_utc=datetime(2026, 4, 1, 17, 5, tzinfo=timezone.utc)) is not None


def test_dk_join_picks_the_right_game_and_side():
    pmf = np.zeros((1, 2, 9, 7))
    pmf[..., 0], pmf[..., 1] = .3, .7
    k = np.zeros((1, 2, 17))
    k[..., 6] = 1
    lineup = (tuple(str(i) for i in range(1, 10)), tuple(str(i) for i in range(11, 20)))
    f = ([(9, lineup)], [("30", "31")], {"HITS": pmf, "TOTAL_BASES": np.zeros((1, 2, 9, 13)), "PITCHER_K": k})
    q = lambda **kw: dict(gid="5", player="mlb:3", market="batter_hits", line=.5, pa=100.0, pb=-120.0, y=1.0, p_dk=.48, mins=9., **{}) | kw
    quotes = pd.DataFrame([q(), q(player="mlb:31", market="pitcher_strikeouts", line=6.5), q(player="mlb:77"), q(line=1.0)])
    ev = pd.DataFrame({"event_id": [5], "commence_time": [pd.Timestamp("2026-09-15T22:40Z")]})
    games = pd.DataFrame({"game_pk": [9], "game_datetime": ["2026-09-15T22:41:00Z"]})
    rows, missed = dk_check.join(quotes, ev, f, games)
    assert missed == 2 and [r["p"] for r in rows] == pytest.approx([.7, 0.0])
    bets = dk_check.sides(rows)
    assert bets[0]["won"] is True and bets[0]["dec"] == 2.0
    assert bets[1]["won"] is False and bets[1]["p"] == 1.0


def test_day_spread_is_recovered_and_only_widens_the_draws():
    r = np.random.default_rng(3)
    G, n = 6000, 25
    base = np.tile(LG / LG.sum(), (2 * G * n, 1))
    who = np.repeat(np.arange(2 * G), n)
    tilt = np.ones_like(base)
    tilt[:, 0] = np.exp(.3 * r.normal(size=2 * G))[who]                       # each club's pitcher has a day
    tilt[:, 6] = np.exp(.5 * r.normal(size=G))[who // 2]                      # both clubs share the weather
    q = base * tilt
    q /= q.sum(1, keepdims=True)
    cls = (r.random(len(q))[:, None] >= np.cumsum(q, 1)).sum(1).clip(0, 8)
    pa = pd.DataFrame({"cls": cls, "game_pk": who // 2, "top": who % 2 == 0, "is_sp": np.arange(len(q)) % n < 24})
    s = fit.day_spread(pa, base)
    assert abs(s[0, 0] - .3) < .05 and abs(s[2, 3] - .5) < .12 and s[0, 1] < .12 and s[2, 0] < .1
    T, g = tables(), game()
    a = sim.simulate([g], T, n=20000, seed=1)["sp"]["PITCHER_K"][0][:, 1]
    form = np.zeros((3, 4))
    form[0, 0] = .4
    b = sim.simulate([g], replace(T, form=form), n=20000, seed=1)["sp"]["PITCHER_K"][0][:, 1]
    assert abs(a.mean() - b.mean()) < .12 and b.var() > a.var() * 1.2


def test_an_unplayed_game_with_posted_lineups_gets_the_same_input():
    beta, fr = np.zeros((sim.CATS, 11)), season()
    played = list(forecast.build_inputs(fr, [2023], None, beta))[-1][1]
    d = fr.pa[fr.pa.game_pk == 5]
    posted = {(5, t): (d[d.top == t].batter.tolist()[:9], d[d.top == t].pitcher.iloc[0], d[d.top == t].fielder_2.iloc[0])
              for t in (True, False)}
    fr.pa = fr.pa[fr.pa.game_pk < 5]
    assert list(forecast.build_inputs(fr, [2023], None, beta, posted=posted))[-1][1].sha256() == played.sha256()
    posted[5, True] = ([999999] + posted[5, True][0][1:],) + posted[5, True][1:]              # a debut
    debut = list(forecast.build_inputs(fr, [2023], None, beta, posted=posted))[-1][1]
    assert debut.lineup[0][0] == "999999" and np.isfinite(debut.p).all()
