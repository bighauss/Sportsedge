"""CBB challenger v2 (research only; PAPER / 0u / NON_COUNTED; production models untouched).

Input: JSONL from build_dataset.py (ESPN public scoreboard + ESPN core odds, pregame providers only).
Point-in-time: every prediction for day d uses ONLY games with day < refit_day <= d.

Model: weighted ridge on team points  y = mu + hca*h + n_off*neutral + off[team] + def[opp]
  - recency weights exp(-age/half_life) (optional)
  - margin cap in TRAINING targets only (optional; total is preserved)
  - ratings shrink toward rho * previous-season final rating (optional prior)
  - hca/mu/neutral-total offset unpenalized
Separate, independently fitted model for first-half (1H) scores.
"""
from __future__ import annotations

import json, math
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import date
import numpy as np


@dataclass(frozen=True)
class Cfg:
    lam: float = 0.25
    half_life: float | None = None   # days
    mov_cap: float | None = None
    rho: float = 0.0                 # weight on previous-season rating prior
    neutral_total: bool = False
    refit_days: int = 7
    target: str = "fg"              # "fg" or "h1"
    lam_no_prior: float | None = None  # ridge lambda when no previous-season prior exists (DEFECT D4)


def load(path):
    rows = [json.loads(l) for l in open(path)]
    for r in rows:
        r["d"] = date.fromisoformat(r["day"])
    rows.sort(key=lambda r: (r["utc"], r["id"]))
    return rows


def scores(g, target):
    if target == "fg":
        return g["hs"], g["as_"]
    if g.get("h1_home") is None or g.get("h1_away") is None:
        return None
    return g["h1_home"], g["h1_away"]


def fit(train, cfg: Cfg, asof: date, prior=None):
    """Fit on `train` (all strictly before asof). prior: dict team->(off,def) from previous season."""
    tr = []
    for g in train:
        s = scores(g, cfg.target)
        if s is not None:
            tr.append((g, s))
    teams = sorted({g["home"] for g, _ in tr} | {g["away"] for g, _ in tr} | (set(prior) if prior else set()))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams); k = 3 + 2 * n
    A = np.zeros((k, k)); b = np.zeros(k)
    for g, (hs, as_) in tr:
        w = 1.0 if cfg.half_life is None else 0.5 ** ((asof - g["d"]).days / cfg.half_life)
        if cfg.mov_cap is not None:
            m = hs - as_
            if abs(m) > cfg.mov_cap:
                t = hs + as_; m = math.copysign(cfg.mov_cap, m)
                hs, as_ = (t + m) / 2, (t - m) / 2
        h = 0.0 if g["neutral"] else 1.0
        nu = 1.0 if (g["neutral"] and cfg.neutral_total) else 0.0
        for o, d, y, hh in ((g["home"], g["away"], hs, h), (g["away"], g["home"], as_, -h)):
            idx = [0, 1, 2, 3 + ix[o], 3 + n + ix[d]]
            val = [1.0, hh, nu, 1.0, 1.0]
            for a_, va in zip(idx, val):
                b[a_] += w * va * y
                for c_, vc in zip(idx, val):
                    A[a_, c_] += w * va * vc
    w0 = np.zeros(k)
    if prior and cfg.rho:
        for t, (po, pd) in prior.items():
            w0[3 + ix[t]] = cfg.rho * po; w0[3 + n + ix[t]] = cfg.rho * pd
    lam = cfg.lam if (prior and cfg.rho) or cfg.lam_no_prior is None else cfg.lam_no_prior
    P = np.full(k, lam); P[:3] = 1e-6
    if not cfg.neutral_total:
        P[2] = 1.0  # unused column, keep well-posed
    sol = np.linalg.solve(A + np.diag(P), b + P * w0)
    return dict(mu=sol[0], hca=sol[1], nt=sol[2], off={t: sol[3 + i] for t, i in ix.items()},
                dfn={t: sol[3 + n + i] for t, i in ix.items()}, n_train=len(tr))


def predict(m, g):
    h = 0.0 if g["neutral"] else 1.0
    nu = m["nt"] if g["neutral"] else 0.0
    hp = m["mu"] + h * m["hca"] + nu + m["off"].get(g["home"], 0.0) + m["dfn"].get(g["away"], 0.0)
    ap = m["mu"] - h * m["hca"] + nu + m["off"].get(g["away"], 0.0) + m["dfn"].get(g["home"], 0.0)
    return hp, ap


def walk_forward(rows, cfg: Cfg, starts: dict, min_train=150):
    """starts: season -> first prediction date. Returns list of (game, hp, ap, refit_day).
    Previous-season prior = final fit of previous season (fit on all its games), only if cfg.rho>0."""
    out = []
    by_season = defaultdict(list)
    for r in rows:
        by_season[r["season"]].append(r)
    prior = None
    for s in sorted(by_season):
        games = by_season[s]
        if s in starts:
            model, mday = None, None
            for d in sorted({g["d"] for g in games}):
                if d < starts[s]:
                    continue
                if model is None or (d - mday).days >= cfg.refit_days:
                    train = [g for g in games if g["d"] < d]
                    if len(train) < min_train and not (prior and cfg.rho):
                        continue
                    model, mday = fit(train, cfg, d, prior), d
                for g in games:
                    if g["d"] == d and scores(g, cfg.target) is not None:
                        hp, ap = predict(model, g)
                        out.append((g, hp, ap, mday))
        if cfg.rho:
            last = max(g["d"] for g in games)
            fm = fit(games, cfg, date.fromordinal(last.toordinal() + 1), prior)
            prior = {t: (fm["off"][t], fm["dfn"][t]) for t in fm["off"]}
    return out


# ---------------- probability / variance models ----------------
def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def t_cdf(x, df):
    # Student-t CDF via regularized incomplete beta (scipy-free)
    from math import lgamma
    xt = df / (df + x * x)
    def betacf(a, b, x):
        qab, qap, qam = a + b, a + 1, a - 1
        c, d = 1.0, 1 - qab * x / qap
        d = 1 / (d if abs(d) > 1e-30 else 1e-30); h = d
        for m in range(1, 200):
            m2 = 2 * m
            aa = m * (b - m) * x / ((qam + m2) * (a + m2))
            d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30)
            c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
            h *= d * c
            aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
            d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30)
            c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
            de = d * c; h *= de
            if abs(de - 1) < 1e-10:
                break
        return h
    a, b = df / 2, 0.5
    bt = math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * math.log(xt) + b * math.log(1 - xt)) if 0 < xt < 1 else 0.0
    ib = bt * betacf(a, b, xt) / a if xt < (a + 1) / (a + b + 2) else 1 - bt * betacf(b, a, 1 - xt) / b
    return 1 - 0.5 * ib if x > 0 else 0.5 * ib


def win_prob(margin, sigma, dist="normal", df=None):
    z = margin / sigma
    if dist == "normal":
        return phi(z)
    if dist == "t":
        # scale so that the t has std = sigma
        s = sigma * math.sqrt((df - 2) / df)
        return t_cdf(margin / s, df)
    if dist == "logistic":
        s = sigma * math.sqrt(3) / math.pi
        return 1 / (1 + math.exp(-margin / s))
    raise ValueError(dist)


def prob_metrics(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6); y = np.asarray(y, float)
    e = 0.0
    for lo in np.arange(0, 1, 0.1):
        msk = (p >= lo) & ((p < lo + 0.1) if lo < 0.9 else (p <= 1))
        if msk.any():
            e += msk.mean() * abs(p[msk].mean() - y[msk].mean())
    return dict(n=int(len(p)), brier=float(np.mean((p - y) ** 2)),
                logloss=float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))), ece10=float(e))


def point_metrics(pred, act):
    pred = np.asarray(pred, float); act = np.asarray(act, float); e = pred - act
    return dict(n=int(len(e)), mae=float(np.mean(abs(e))), rmse=float(np.sqrt(np.mean(e ** 2))), bias=float(np.mean(e)))


def novig(a, b):
    def ip(x):
        return 100 / (x + 100) if x > 0 else -x / (-x + 100)
    pa, pb = ip(a), ip(b)
    return pa / (pa + pb)
