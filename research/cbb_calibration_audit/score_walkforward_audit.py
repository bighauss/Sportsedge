"""CBB score-only walk-forward calibration audit (research only, PAPER / 0u / NON_COUNTED).

Input: cached ESPN final scores (one JSON list per day: id, date, completed, neutral, teams[{id,homeAway,score}]).
There is NO historical market line in this input, so ROI / CLV / no-vig comparison are NOT computed here.

Model: ridge regression of points on [home-court, team offense, opponent defense], refit weekly
using only games strictly before the refit date (point-in-time). Splits are chronological:
  burn-in -> tune (lambda chosen here only) -> validation (reported) -> holdout (evaluated once, frozen params).
"""
from __future__ import annotations

import argparse, glob, json, math
from datetime import datetime, timedelta, timezone
import numpy as np


def load_games(sb_dir):
    games, seen = [], set()
    for f in sorted(glob.glob(f"{sb_dir}/*.json")):
        for g in json.load(open(f)):
            if g["id"] in seen or not g.get("completed") or len(g["teams"]) != 2:
                continue
            t = {x["homeAway"]: x for x in g["teams"]}
            if set(t) != {"home", "away"}:
                continue
            try:
                hs, as_ = int(t["home"]["score"]), int(t["away"]["score"])
            except (TypeError, ValueError):
                continue
            seen.add(g["id"])
            when = datetime.strptime(g["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            games.append(dict(id=g["id"], t=when, day=(when - timedelta(hours=6)).date(),
                              home=t["home"]["id"], away=t["away"]["id"], hs=hs, as_=as_,
                              neutral=bool(g.get("neutral"))))
    games.sort(key=lambda g: (g["t"], g["id"]))
    return games


def fit_ridge(train, lam, hca_min_games=0):
    """Returns (mu, hca, off, dfn) dicts from games in `train` only.

    hca_min_games>0: after the ridge fit, re-estimate home court from the mean residual of non-neutral
    games in which BOTH teams already had >= hca_min_games earlier games in `train`. This removes the
    confound where early-season buy games (strong home team vs thinly-sampled opponent) inflate HCA
    when ratings are shrunk (DEFECT D1, see regression test).
    """
    teams = sorted({g["home"] for g in train} | {g["away"] for g in train})
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    rows, y = [], []
    X = np.zeros((2 * len(train), 2 * n + 2))
    for k, g in enumerate(train):
        h = 0.0 if g["neutral"] else 1.0
        for j, (o, d, pts, hh) in enumerate(((g["home"], g["away"], g["hs"], h), (g["away"], g["home"], g["as_"], -h))):
            r = 2 * k + j
            X[r, 0] = 1.0
            X[r, 1] = hh
            X[r, 2 + ix[o]] = 1.0
            X[r, 2 + n + ix[d]] = 1.0
            y.append(pts)
    y = np.array(y, float)
    P = np.eye(X.shape[1]) * lam
    P[0, 0] = P[1, 1] = 1e-6
    w = np.linalg.solve(X.T @ X + P, X.T @ y)
    mu, hca = w[0], w[1]
    off = {t: w[2 + i] for t, i in ix.items()}
    dfn = {t: w[2 + n + i] for t, i in ix.items()}
    if hca_min_games > 0:
        seen, res = {}, []
        for g in train:  # train is chronological
            if not g["neutral"] and seen.get(g["home"], 0) >= hca_min_games and seen.get(g["away"], 0) >= hca_min_games:
                hp = mu + off[g["home"]] + dfn[g["away"]]
                ap = mu + off[g["away"]] + dfn[g["home"]]
                res.append(((g["hs"] - g["as_"]) - (hp - ap)) / 2)
            seen[g["home"]] = seen.get(g["home"], 0) + 1
            seen[g["away"]] = seen.get(g["away"], 0) + 1
        if len(res) >= 30:
            hca = float(np.mean(res))
    return mu, hca, off, dfn


def predict(model, g):
    mu, hca, off, dfn = model
    h = 0.0 if g["neutral"] else 1.0
    hp = mu + h * hca + off.get(g["home"], 0.0) + dfn.get(g["away"], 0.0)
    ap = mu - h * hca + off.get(g["away"], 0.0) + dfn.get(g["home"], 0.0)
    return hp, ap


def walk_forward(games, lam, start_day, refit_days=7, hca_min_games=0, min_train=200):
    """Predict every game with day >= start_day using a model fit on games with day < refit day."""
    out, model, model_day = [], None, None
    days = sorted({g["day"] for g in games})
    for d in days:
        if d < start_day:
            continue
        if model is None or (d - model_day).days >= refit_days:
            train = [g for g in games if g["day"] < d]
            if len(train) < min_train:
                continue
            model, model_day = fit_ridge(train, lam, hca_min_games), d
            prior = train
        for g in (x for x in games if x["day"] == d):
            hp, ap = predict(model, g)
            # naive: league mean of games strictly before model_day
            out.append(dict(g=g, hp=hp, ap=ap, model_day=model_day))
    return out


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def metrics(preds, sigma, label=""):
    if not preds:
        return {}
    m = np.array([p["hp"] - p["ap"] for p in preds]); am = np.array([p["g"]["hs"] - p["g"]["as_"] for p in preds])
    t = np.array([p["hp"] + p["ap"] for p in preds]); at = np.array([p["g"]["hs"] + p["g"]["as_"] for p in preds])
    pw = np.clip(np.array([phi(x / sigma) for x in m]), 1e-6, 1 - 1e-6)
    yw = (am > 0).astype(float)
    return dict(n=len(preds), margin_mae=float(np.mean(abs(m - am))), margin_rmse=float(np.sqrt(np.mean((m - am) ** 2))),
                total_mae=float(np.mean(abs(t - at))), total_rmse=float(np.sqrt(np.mean((t - at) ** 2))),
                brier=float(np.mean((pw - yw) ** 2)), logloss=float(-np.mean(yw * np.log(pw) + (1 - yw) * np.log(1 - pw))),
                ece10=ece(pw, yw), margin_bias_pred_minus_actual=float(np.mean(m - am)),
                total_bias_pred_minus_actual=float(np.mean(t - at)), home_win_rate=float(yw.mean()), mean_p_home=float(pw.mean()))


def ece(p, y, bins=10):
    e, n = 0.0, len(p)
    for b in range(bins):
        mask = (p >= b / bins) & (p < (b + 1) / bins if b < bins - 1 else p <= 1)
        if mask.any():
            e += mask.sum() / n * abs(p[mask].mean() - y[mask].mean())
    return float(e)


def baseline(preds, games):
    """Naive: league mean total and league mean HCA from games strictly before model_day."""
    out = []
    cache = {}
    for p in preds:
        d = p["model_day"]
        if d not in cache:
            prior = [g for g in games if g["day"] < d]
            tot = np.mean([g["hs"] + g["as_"] for g in prior])
            nn = [g["hs"] - g["as_"] for g in prior if not g["neutral"]]
            cache[d] = (tot, float(np.mean(nn)))
        tot, hca = cache[d]
        g = p["g"]; mg = 0.0 if g["neutral"] else hca
        out.append(dict(g=g, model_day=d, hp=(tot + mg) / 2, ap=(tot - mg) / 2))
    return out


def sigma_from(preds):
    r = [(p["hp"] - p["ap"]) - (p["g"]["hs"] - p["g"]["as_"]) for p in preds]
    return float(np.std(r))


def buckets(preds, sigma):
    rows = {}
    for lo in (0.5, 0.6, 0.7, 0.8, 0.9):
        sel = []
        for p in preds:
            ph = phi((p["hp"] - p["ap"]) / sigma); fav = max(ph, 1 - ph)
            if lo <= fav < lo + 0.1 + (1e-9 if lo == 0.9 else 0):
                won = (p["g"]["hs"] > p["g"]["as_"]) == (ph >= 0.5)
                sel.append((fav, won))
        if sel:
            rows[f"fav_{lo:.1f}-{lo+0.1:.1f}"] = dict(n=len(sel), mean_p=float(np.mean([a for a, _ in sel])), win_rate=float(np.mean([b for _, b in sel])))
    return rows


def run(sb_dir, lams=(0.25, 0.5, 1, 2, 5, 10, 20), hca_min_games=0, tag=''):
    games = load_games(sb_dir)
    D = lambda s: datetime.strptime(s, "%Y-%m-%d").date()
    burn_end, tune_end, val_end = D("2025-12-15"), D("2026-02-01"), D("2026-03-01")
    res = dict(n_games=len(games), first=str(games[0]["day"]), last=str(games[-1]["day"]))
    best = None
    res["tune"] = {}
    for lam in lams:
        wf = walk_forward(games, lam, burn_end, hca_min_games=hca_min_games)
        tune = [p for p in wf if p["g"]["day"] < tune_end]
        mm = float(np.mean([((p["hp"] - p["ap"]) - (p["g"]["hs"] - p["g"]["as_"])) ** 2 for p in tune]))
        res["tune"][lam] = mm
        if best is None or mm < best[1]:
            best, bwf = (lam, mm), wf
    lam = best[0]
    res["chosen_lambda"] = lam
    tune = [p for p in bwf if p["g"]["day"] < tune_end]
    sigma = sigma_from(tune)               # frozen from tune window only
    res["sigma_margin_frozen"] = sigma
    val = [p for p in bwf if tune_end <= p["g"]["day"] < val_end]
    hold = [p for p in bwf if p["g"]["day"] >= val_end]
    for name, ps in (("validation", val), ("holdout", hold)):
        res[name] = dict(model=metrics(ps, sigma), naive_baseline=metrics(baseline(ps, games), sigma),
                         by_neutral={k: metrics([p for p in ps if p["g"]["neutral"] == k], sigma) for k in (False, True)},
                         buckets=buckets(ps, sigma))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("sb_dir"); ap.add_argument("--out")
    ap.add_argument("--hca-min-games", type=int, default=0)
    a = ap.parse_args()
    r = run(a.sb_dir, hca_min_games=a.hca_min_games)
    s = json.dumps(r, indent=1, default=str)
    print(s)
    if a.out:
        open(a.out, "w").write(s)
