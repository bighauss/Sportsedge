"""Hierarchical-Bayesian (Gaussian, empirical-Bayes) early-season CBB ratings. RESEARCH ONLY; PAPER / 0u / NON_COUNTED.

Team-score model  y = mu + hca*h + off[o] + def[d] + eps,  eps ~ N(0, s2).
Partial pooling prior per team t (offense and defense separately):
  returning team (rated last season): off_t ~ N(b*prev_t + (1-b)*confmean_prev(c_t), tau_ret^2)
  team with no previous rating:       off_t ~ N(g_new, tau_new^2), g_new a learned group mean (unpenalised column)
Conferences are the connected components of LAST season's conference-game graph (known pre-season; no current-season info).
Posterior = generalized ridge; predictive variance of the margin = s2_game + x' Cov x with Cov = s2 * (A + P)^-1.
Hyper-parameters (b, tau_ret) are chosen walk-forward by prequential log score on current-season games already played;
before any current-season game the a-priori default (b=0.8, tau_ret=4) is used. Nothing from the evaluated day or later
enters a prediction. Dev seasons only (2024-25 used solely as the previous season; 2025-26 evaluated)."""
import math, collections
from datetime import date, timedelta
import numpy as np

GRID_B = (0.6, 0.8, 1.0)
GRID_TAU = (2.0, 4.0, 7.0)
TAU_NEW = 8.0
DEFAULT = (0.8, 4.0)


def conferences(games):
    par = {}
    def f(x):
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for g in games:
        if g.get("conf"):
            par[f(g["home"])] = f(g["away"])
    return {t: f(t) for t in list(par)}


def final_ratings(games, lam=0.5):
    """plain ridge fit of a whole (previous) season -> team -> (off, def)."""
    m = fit(games, {}, {}, s2=100.0, tau_ret=math.sqrt(100.0 / lam), tau_new=math.sqrt(100.0 / lam), all_new_free=False)
    return {t: (m["off"][t], m["dfn"][t]) for t in m["teams"]}


def prior_means(prev, conf, b, b_team=None):
    """b_team: optional team -> b_t (e.g. returning-minutes share); falls back to scalar b."""
    cm = collections.defaultdict(list)
    for t, c in conf.items():
        if t in prev:
            cm[c].append(prev[t])
    cmean = {c: (np.mean([v[0] for v in L]), np.mean([v[1] for v in L])) for c, L in cm.items()}
    out = {}
    for t, (o, d) in prev.items():
        c = conf.get(t)
        mo, md = cmean.get(c, (o, d))
        bt = b_team.get(t, b) if b_team else b
        out[t] = (bt * o + (1 - bt) * mo, bt * d + (1 - bt) * md)
    return out


def fit(train, pmean, prev, s2, tau_ret, tau_new=TAU_NEW, all_new_free=True):
    teams = sorted({g["home"] for g in train} | {g["away"] for g in train} | set(pmean))
    ix = {t: i for i, t in enumerate(teams)}; n = len(teams)
    k = 4 + 2 * n  # mu, hca, g_new_off, g_new_def, off..., def...
    A = np.zeros((k, k)); rhs = np.zeros(k)
    for g in train:
        h = 0.0 if g["neutral"] else 1.0
        for o, d, y, hh in ((g["home"], g["away"], g["hs"], h), (g["away"], g["home"], g["as_"], -h)):
            idx = [0, 1, 4 + ix[o], 4 + n + ix[d]]; val = [1.0, hh, 1.0, 1.0]
            for a_, va in zip(idx, val):
                rhs[a_] += va * y
                for c_, vc in zip(idx, val):
                    A[a_, c_] += va * vc
    P = np.zeros(k); w0 = np.zeros(k)
    P[0] = P[1] = 1e-6
    if all_new_free:
        P[2] = P[3] = 1e-6
    else:
        P[2] = P[3] = 1.0
    newc = []
    for t, i in ix.items():
        if t in pmean:
            P[4 + i] = P[4 + n + i] = s2 / tau_ret ** 2
            w0[4 + i], w0[4 + n + i] = pmean[t]
        else:
            P[4 + i] = P[4 + n + i] = s2 / tau_new ** 2
            newc.append(i)
    M = A + np.diag(P); b_ = rhs + P * w0
    if all_new_free and newc:
        # off_t = g_new + u_t for new teams: implement by coupling via penalty s2/tau_new^2 * (off_t - g_new)^2
        lam = s2 / tau_new ** 2
        for i in newc:
            for col, gcol in ((4 + i, 2), (4 + n + i, 3)):
                M[gcol, gcol] += lam; M[col, gcol] -= lam; M[gcol, col] -= lam
    Minv = np.linalg.inv(M); sol = Minv @ b_
    return dict(teams=teams, ix=ix, n=n, mu=sol[0], hca=sol[1], off={t: sol[4 + i] for t, i in ix.items()},
                dfn={t: sol[4 + n + i] for t, i in ix.items()}, gnew=(sol[2], sol[3]), Minv=Minv, s2=s2)


def predict(m, g):
    h = 0.0 if g["neutral"] else 1.0
    def get(t, side):
        if t in m["ix"]:
            return (m["off"] if side == "o" else m["dfn"])[t]
        return m["gnew"][0 if side == "o" else 1]
    hp = m["mu"] + h * m["hca"] + get(g["home"], "o") + get(g["away"], "d")
    ap = m["mu"] - h * m["hca"] + get(g["away"], "o") + get(g["home"], "d")
    # margin parameter variance: x = e_off(home) - e_off(away) + e_def(away) - e_def(home) + 2h e_hca
    n, ix = m["n"], m["ix"]; x = np.zeros(len(m["Minv"]))
    x[1] = 2 * h
    for t, sgn in ((g["home"], 1), (g["away"], -1)):
        if t in ix:
            x[4 + ix[t]] += sgn; x[4 + n + ix[t]] -= sgn
    var_par = m["s2"] * float(x @ m["Minv"] @ x)
    return hp, ap, var_par


def margin_logscore(m, games, s2_game):
    ls = 0.0
    for g in games:
        hp, ap, vp = predict(m, g)
        v = s2_game + vp; r = (g["hs"] - g["as_"]) - (hp - ap)
        ls += -0.5 * (math.log(2 * math.pi * v) + r * r / v)
    return ls


def walk(prev_games, cur_games, start, refit_days=7, s2=100.0, s2_game=121.0, tune=True, b_team=None):
    """yields dicts per current-season game from `start`, each predicted from games strictly before its refit day."""
    prev = final_ratings(prev_games); conf = conferences(prev_games)
    # s2_game: a-priori margin noise variance (11 pts sd, typical CBB margin residual; not tuned on 2025-26)
    days = sorted({g["d"] for g in cur_games}); out = []; m = None; md = None; hp_ = DEFAULT
    for d in days:
        if d < start:
            continue
        if m is None or (d - md).days >= refit_days:
            train = [g for g in cur_games if g["d"] < d]
            if tune and len(train) >= 100:
                # prequential: fit on games before cutoff c, score games in [c, d); choose best (b, tau)
                c = d - timedelta(days=7)
                tr0 = [g for g in train if g["d"] < c]; te0 = [g for g in train if g["d"] >= c]
                best = None
                for b in GRID_B:
                    pm = prior_means(prev, conf, b)
                    for tau in GRID_TAU:
                        sc = margin_logscore(fit(tr0, pm, prev, s2, tau), te0, s2_game)
                        if best is None or sc > best[0]:
                            best = (sc, (b, tau))
                hp_ = best[1]
            m = fit(train, prior_means(prev, conf, hp_[0], b_team), prev, s2, hp_[1]); md = d
            # residual variance from current-season training games (fallback to s2 prior)
        for g in cur_games:
            if g["d"] == d:
                hp, ap, vp = predict(m, g)
                out.append(dict(g=g, m=hp - ap, t=hp + ap, var_par=vp, sd_m=math.sqrt(s2_game + vp), hyper=hp_, refit=md))
    return out
