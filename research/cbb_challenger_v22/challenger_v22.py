"""CBB challenger v2.2 (research only; PAPER / 0u / NON_COUNTED). Built on frozen v2.1 (tag cbb-challenger-v2.1-frozen-20261202).
Optional features, each ablated individually:
  rest      : clip(rest_self - rest_opp, -4, 4) on each team-row
  b2b       : team played the previous day (rest <= 1)
  travel    : approximate state-centroid km/1000 for the row's team (proxy)
  instate   : neutral site in the row team's home state
  team_hca  : team-specific home-court deviations (ridge, lam_team_hca)
  tempo     : two-stage possessions x efficiency model instead of raw points
Recalibration (always prior-day OOS only): pooled linear recal plus group-specific slope/intercept for
  margin: neutral vs home-site   (fixes neutral favourite inflation, D6)
  total : early (either team < EARLY_GP season games) vs later (fixes early-season total dispersion, D7)
"""
from __future__ import annotations
import math, collections
from dataclasses import dataclass, asdict
from datetime import date
import numpy as np
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "cbb_calibration_audit"))
import challenger_v2 as c2

EARLY_GP = 8


@dataclass(frozen=True)
class Cfg22:
    lam: float = 0.5
    lam_no_prior: float = 0.1
    rho: float = 0.8
    feats: tuple = ()
    lam_team_hca: float = 20.0
    refit_days: int = 7
    group_recal: bool = True


def _row_feats(g, side, feats):
    o = "away" if side == "home" else "home"
    f = {}
    if "rest" in feats:
        a, b = g.get(f"rest_{side}"), g.get(f"rest_{o}")
        f["rest"] = max(-4, min(4, (a or 4) - (b or 4)))
    if "b2b" in feats:
        f["b2b"] = 1.0 if (g.get(f"rest_{side}") is not None and g[f"rest_{side}"] <= 1) else 0.0
    if "travel" in feats:
        f["travel"] = (g.get(f"travel_km_{side}") or 0.0) / 1000.0
    if "instate" in feats:
        f["instate"] = 1.0 if (g["neutral"] and g.get("venue_state") and g.get(f"home_state_{side}") == g["venue_state"]) else 0.0
    return f


def _ridge(rows, teams, extra_names, lam, lam_team_hca, w0, use_team_hca):
    """rows: list of (weight, y, idx_vals) with idx_vals list of (index, value)."""
    n = len(teams); k = 3 + 2 * n + len(extra_names) + (n if use_team_hca else 0)
    A = np.zeros((k, k)); b = np.zeros(k)
    for w, y, iv in rows:
        idx = np.array([i for i, _ in iv]); val = np.array([v for _, v in iv])
        A[np.ix_(idx, idx)] += w * np.outer(val, val); b[idx] += w * val * y
    P = np.full(k, lam); P[:3] = 1e-6
    for j in range(len(extra_names)):
        P[3 + 2 * n + j] = 1e-3
    if use_team_hca:
        P[3 + 2 * n + len(extra_names):] = lam_team_hca
    W0 = np.zeros(k)
    if w0 is not None:
        W0[:len(w0)] = w0
    return np.linalg.solve(A + np.diag(P), b + P * W0)


def fit(train, cfg: Cfg22, asof, prior=None, target="pts"):
    """target 'pts' (team points), 'eff' (points per 100 poss), 'poss' (game possessions per 40; one row per game)."""
    pt = set(prior.get(target, {})) if (prior and target in prior) else (set(prior.get("eff", {})) if (prior and target == "poss" and "eff" in prior) else set())
    teams = sorted({g["home"] for g in train} | {g["away"] for g in train} | pt)
    ix = {t: i for i, t in enumerate(teams)}; n = len(teams)
    extra = [f for f in ("rest", "b2b", "travel", "instate") if f in cfg.feats] if target != "poss" else []
    ex_ix = {f: 3 + 2 * n + j for j, f in enumerate(extra)}
    use_th = "team_hca" in cfg.feats and target != "poss"
    th0 = 3 + 2 * n + len(extra)
    rows = []
    for g in train:
        h = 0.0 if g["neutral"] else 1.0; nu = 1.0 if g["neutral"] else 0.0
        if target == "poss":
            if g.get("poss40") is None:
                continue
            rows.append((1.0, g["poss40"], [(0, 1.0), (2, nu), (3 + ix[g["home"]], 1.0), (3 + ix[g["away"]], 1.0)]))
            continue
        if target == "eff" and g.get("poss40") is None:
            continue
        for side, o, pts, hh in (("home", "away", g["hs"], h), ("away", "home", g["as_"], -h)):
            y = pts if target == "pts" else pts * 100.0 / (g["poss40"] * (40 + 5 * max(g["periods"] - 2, 0)) / 40)
            iv = [(0, 1.0), (1, hh), (2, nu), (3 + ix[g[side]], 1.0), (3 + n + ix[g[o]], 1.0)]
            for f, v in _row_feats(g, side, cfg.feats).items():
                if f in ex_ix and v:
                    iv.append((ex_ix[f], v))
            if use_th and h:
                iv.append((th0 + ix[g["home"]], hh))
            rows.append((1.0, y, iv))
    w0 = None
    if prior and cfg.rho and target in prior:
        w0 = np.zeros(3 + 2 * n)
        for t, (po, pd) in prior[target].items():
            w0[3 + ix[t]] = cfg.rho * po; w0[3 + n + ix[t]] = cfg.rho * pd
    lam = cfg.lam if (prior and cfg.rho) else cfg.lam_no_prior
    sol = _ridge(rows, teams, extra, lam if target != "poss" else max(lam, 1.0), cfg.lam_team_hca, w0, use_th)
    return dict(target=target, sol=sol, ix=ix, n=n, ex_ix=ex_ix, th0=th0 if use_th else None)


def _pred_side(m, g, side, cfg):
    sol, ix, n = m["sol"], m["ix"], m["n"]
    o = "away" if side == "home" else "home"
    h = 0.0 if g["neutral"] else (1.0 if side == "home" else -1.0)
    v = sol[0] + h * sol[1] + (sol[2] if g["neutral"] else 0.0)
    v += sol[3 + ix[g[side]]] if g[side] in ix else 0.0
    v += sol[3 + n + ix[g[o]]] if g[o] in ix else 0.0
    for f, val in _row_feats(g, side, cfg.feats).items():
        if f in m["ex_ix"]:
            v += sol[m["ex_ix"][f]] * val
    if m["th0"] is not None and not g["neutral"] and g["home"] in ix:
        v += sol[m["th0"] + ix[g["home"]]] * h
    return v


def predict(models, g, cfg):
    if "tempo" in cfg.feats:
        mp, me = models["poss"], models["eff"]
        ix, n, sol = mp["ix"], mp["n"], mp["sol"]
        poss = sol[0] + (sol[2] if g["neutral"] else 0.0) + (sol[3 + ix[g["home"]]] if g["home"] in ix else 0) + (sol[3 + ix[g["away"]]] if g["away"] in ix else 0)
        return poss * _pred_side(me, g, "home", cfg) / 100.0, poss * _pred_side(me, g, "away", cfg) / 100.0
    mm = models["pts"]
    return _pred_side(mm, g, "home", cfg), _pred_side(mm, g, "away", cfg)


def _final_prior(models):
    out = {}
    for tgt, m in models.items():
        if tgt == "poss":
            continue
        out[tgt] = {t: (m["sol"][3 + i], m["sol"][3 + m["n"] + i]) for t, i in m["ix"].items()}
    return out


def walk_forward(rows, cfg: Cfg22, starts, min_train=150):
    targets = ("poss", "eff") if "tempo" in cfg.feats else ("pts",)
    out = []; by = collections.defaultdict(list)
    for r in rows:
        by[r["season"]].append(r)
    prior = None
    for s in sorted(by):
        games = by[s]
        if s in starts:
            models, mday = None, None
            for d in sorted({g["d"] for g in games}):
                if d < starts[s]:
                    continue
                if models is None or (d - mday).days >= cfg.refit_days:
                    train = [g for g in games if g["d"] < d]
                    if len(train) < min_train and not (prior and cfg.rho):
                        continue
                    models, mday = {t: fit(train, cfg, d, prior, t) for t in targets}, d
                for g in games:
                    if g["d"] == d:
                        hp, ap = predict(models, g, cfg)
                        out.append((g, hp, ap, mday))
        if cfg.rho:
            last = max(g["d"] for g in games)
            fm = {t: fit(games, cfg, date.fromordinal(last.toordinal() + 1), prior, t) for t in targets}
            prior = _final_prior(fm)
    return out


def group_recal(out, kind, groups, W=1500, min_n=300, min_group=150, kg=300, kn=50):
    """Prior-day OOS linear recal: pooled fit + group-specific fit shrunk toward pooled by n/(n+kg).
    groups: function(game)->label. For totals also a shrunk neutral residual offset (as v2.1)."""
    byday = collections.defaultdict(list)
    for x in out:
        byday[x[0]["d"]].append(x)
    H = []; newv = {}
    for d in sorted(byday):
        params = {}
        if len(H) >= min_n:
            Hw = H[-W:]
            p = np.array([h[0] for h in Hw]); a = np.array([h[1] for h in Hw])
            b0, a0 = np.polyfit(p, a, 1); params["_pooled"] = (a0, b0)
            labs = collections.defaultdict(list)
            for h in H[-4 * W:]:
                labs[h[2]].append(h)
            for lab, hs in labs.items():
                hs = hs[-W:]
                if len(hs) >= min_group:
                    pp = np.array([h[0] for h in hs]); aa = np.array([h[1] for h in hs])
                    bb, aa0 = np.polyfit(pp, aa, 1); wgt = len(hs) / (len(hs) + kg)
                    params[lab] = (wgt * aa0 + (1 - wgt) * a0, wgt * bb + (1 - wgt) * b0)
            if kind == "total":
                res = a - (a0 + b0 * p); nn = np.array([h[3] for h in Hw])
                params["_noff"] = res[nn].mean() * nn.sum() / (nn.sum() + kn) if nn.any() else 0.0
        for g, hp, ap, _ in byday[d]:
            v = (hp + ap) if kind == "total" else (hp - ap)
            lab = groups(g)
            a0, b0 = params.get(lab, params.get("_pooled", (0.0, 1.0)))
            nv = a0 + b0 * v
            # DEFECT D8 fix: neutral games whose own group is not yet populated must still get the neutral offset
            if kind == "total" and g["neutral"] and (lab is None or lab not in params):
                nv += params.get("_noff", 0.0)
            newv[g["id"]] = nv
        for g, hp, ap, _ in byday[d]:
            v = (hp + ap) if kind == "total" else (hp - ap)
            act = (g["hs"] + g["as_"]) if kind == "total" else (g["hs"] - g["as_"])
            H.append((v, act, groups(g), bool(g["neutral"])))
    return newv


def margin_group(g):
    return "neutral" if g["neutral"] else "site"


def total_group(g):
    e = min(g.get("gp_home", 99), g.get("gp_away", 99)) < EARLY_GP
    return ("early" if e else "late") + ("_neutral" if g["neutral"] else "")


def recalibrated(out, cfg: Cfg22):
    if cfg.group_recal:
        mm = group_recal(out, "margin", margin_group); tm = group_recal(out, "total", total_group)
    else:
        mm = group_recal(out, "margin", lambda g: None); tm = group_recal(out, "total", lambda g: None)
    return [(g, (mm[g["id"]] + tm[g["id"]]) / 2, (tm[g["id"]] - mm[g["id"]]) / 2, md) for g, hp, ap, md in out]
