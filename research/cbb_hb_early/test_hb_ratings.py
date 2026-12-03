import os, sys, math, random
from datetime import date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hb_ratings as hb


def _season(teams, strength, start, n_days, seed, conf_pairs=True):
    rnd = random.Random(seed); G = []; gid = 0
    for k in range(n_days):
        d = start + timedelta(days=k)
        T = teams[:]; rnd.shuffle(T)
        for a, b in zip(T[::2], T[1::2]):
            gid += 1
            hs = 70 + strength[a][0] - strength[b][1] + 1.5 + rnd.gauss(0, 8)
            as_ = 70 + strength[b][0] - strength[a][1] - 1.5 + rnd.gauss(0, 8)
            G.append(dict(id=f"{seed}-{gid}", d=d, neutral=False, home=a, away=b, hs=hs, as_=as_,
                          conf=conf_pairs and (int(a[1:]) // 10 == int(b[1:]) // 10)))
    return G


def test_conferences_are_components_of_conf_graph():
    G = [dict(home="a", away="b", conf=True), dict(home="b", away="c", conf=True), dict(home="d", away="e", conf=True), dict(home="a", away="d", conf=False)]
    c = hb.conferences(G)
    assert c["a"] == c["b"] == c["c"] and c["d"] == c["e"] and c["a"] != c["d"]


def test_strong_prior_pulls_early_ratings_to_previous_season():
    teams = [f"t{i}" for i in range(40)]; rnd = random.Random(1)
    s = {t: (rnd.gauss(0, 6), rnd.gauss(0, 6)) for t in teams}
    prev = _season(teams, s, date(2024, 11, 1), 60, 1)
    cur = _season(teams, s, date(2025, 11, 1), 3, 2)
    pr = hb.final_ratings(prev); conf = hb.conferences(prev)
    tight = hb.fit(cur, hb.prior_means(pr, conf, 1.0), pr, 64.0, 1.0)
    loose = hb.fit(cur, hb.prior_means(pr, conf, 1.0), pr, 64.0, 50.0)
    err = lambda m: np.mean([abs(m["off"][t] - (s[t][0] - np.mean([v[0] for v in s.values()]))) for t in teams])
    assert err(tight) < err(loose)


def test_predictive_variance_shrinks_with_data():
    teams = [f"t{i}" for i in range(20)]; s = {t: (0.0, 0.0) for t in teams}
    G = _season(teams, s, date(2025, 11, 1), 30, 3)
    few = hb.fit(G[:20], {}, {}, 64.0, 4.0); many = hb.fit(G, {}, {}, 64.0, 4.0)
    g = dict(home="t1", away="t2", neutral=True)
    assert hb.predict(many, g)[2] < hb.predict(few, g)[2]


def test_walk_forward_ignores_future_games():
    teams = [f"t{i}" for i in range(20)]; rnd = random.Random(4)
    s = {t: (rnd.gauss(0, 5), rnd.gauss(0, 5)) for t in teams}
    prev = _season(teams, s, date(2024, 11, 1), 30, 5); cur = _season(teams, s, date(2025, 11, 1), 30, 6)
    a = hb.walk(prev, cur, date(2025, 11, 10), tune=False)
    cur2 = [dict(g, hs=g["hs"] + (50 if g["d"] >= date(2025, 11, 20) else 0)) for g in cur]
    b = hb.walk(prev, cur2, date(2025, 11, 10), tune=False)
    pa = {o["g"]["id"]: o["m"] for o in a if o["g"]["d"] < date(2025, 11, 20)}
    pb = {o["g"]["id"]: o["m"] for o in b if o["g"]["d"] < date(2025, 11, 20)}
    assert pa and all(abs(pa[k] - pb[k]) < 1e-9 for k in pa)
