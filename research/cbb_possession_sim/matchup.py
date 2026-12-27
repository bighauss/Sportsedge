"""From point-in-time ratings to simulator inputs: matchup rates, scoring anchor, pace anchor. PAPER / 0u.

The separate shot, turnover, rebound and foul rates give each game its texture. The level is anchored:
a logit shift on field-goal makes is solved so expected points per possession equal the anchor, and the
possession length multiplier is solved so expected possessions equal the pace rating's projection.
"""
from __future__ import annotations

import numpy as np

import sim as S

CLIP = {"tov": (.06, .32), "rim_share": (.12, .65), "three_share": (.15, .65), "rim_pct": (.40, .75),
        "mid_pct": (.25, .52), "three_pct": (.24, .43), "oreb": (.12, .48), "dfoul": (.09, .30), "ft_pct": (.55, .85)}


def analytic_ppp(rates, const, shift=0., fouls=(.62, .24, .14)):
    """Expected points per possession away from the final minutes.

    fouls: share of possessions with the defense out of the bonus, in the one-and-one, in the double bonus.
    """
    lg = {k: S.logit(rates[k]) for k in ("tov", "three_share", "rim_share", "rim_pct", "mid_pct", "three_pct", "oreb")}
    fm = rates["dfoul"] / const["mean"]["dfoul"]
    ft = rates["ft_pct"]
    orb = {k: S.expit(lg["oreb"] + const["oreb_by_miss"][k]) for k in ("rim", "mid", "three", "ft")}
    qn, qb = const["common_foul"]["none"], const["common_foul"]["bonus"]
    a1 = const["and_one"]
    out = []
    for o in ("first", "second"):
        off = const[o]
        award1, award2 = fouls[1] * qb * fm, fouls[2] * qb * fm
        pt, ps = S.expit(lg["tov"] + off["tov"]), off["trip"] * fm
        rest = 1 - award1 - award2
        three3 = const["three_shot_foul"]
        e = award1 * (ft + ft * ft) + award2 * 2 * ft + rest * ps * (2 + three3) * ft
        c = (award1 * ((1 - ft) + ft * (1 - ft)) + (award2 + rest * ps) * (1 - ft)) * orb["ft"]
        shot = rest * (1 - pt - ps)
        p3 = S.expit(lg["three_share"] + off["three"])
        rim = np.minimum(S.expit(lg["rim_share"] + off["rim"]) * (1 - p3) / np.maximum(1 - rates["three_share"], .05), 1 - p3)
        for name, share, v in (("rim", rim, 2), ("mid", 1 - p3 - rim, 2), ("three", p3, 3)):
            m = S.expit(lg[name + "_pct"] + shift)
            e = e + shot * share * m * (v + a1[name] * fm * ft)
            c = c + shot * share * ((1 - m) * orb[name] + m * a1[name] * fm * (1 - ft) * orb["ft"])
        out.append((e, c))
    (e1, c1), (e2, c2) = out
    return e1 + c1 * e2 / (1 - c2)


def solve_shift(rates, const, target, lo=-1.2, hi=1.2):
    lo, hi = np.full(np.shape(target), lo), np.full(np.shape(target), hi)
    for _ in range(24):
        mid = (lo + hi) / 2
        low = analytic_ppp(rates, const, mid) < target
        lo, hi = np.where(low, mid, lo), np.where(low, hi, mid)
    return (lo + hi) / 2


def clip_rates(rates):
    return {k: np.clip(rates[k], *CLIP[k]) for k in S.RATE_NAMES}


def tempo_for(poss, rates, cal):
    """Length multiplier that gives `poss` regulation possessions, from a fitted log-linear response."""
    x = (cal["b0"] + cal["oreb"] * rates["oreb"].mean(1) + cal["tov"] * rates["tov"].mean(1)
         + cal["dfoul"] * rates["dfoul"].mean(1))
    return np.exp((np.log(poss) - x) / cal["b1"])


def fit_tempo(rates, const, n=300, seed=3):
    """Regress simulated regulation possessions on the multiplier and the game's rates."""
    G = len(rates["tov"])
    mult = np.exp(np.random.default_rng(seed).uniform(-.18, .18, G))
    o = S.simulate(rates, mult, const, n, seed)
    y = np.log(o["POSS"].mean((1, 2)))
    X = np.c_[np.ones(G), np.log(mult), rates["oreb"].mean(1), rates["tov"].mean(1), rates["dfoul"].mean(1)]
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    return dict(zip(("b0", "b1", "oreb", "tov", "dfoul"), map(float, b)))


def pregame_rates(pred, games):
    """{name: (G, 2)} from per-row rate predictions in `ratings.design` order (away row, then home row)."""
    n = len(games)
    out = {}
    for k, v in pred.items():
        a = np.asarray(v, float).reshape(n, 2)
        out[k] = a[:, ::-1]                       # side 0 home, 1 away
    return out


def spread(cal, games_played, exp_margin):
    """sd of the shared and the opposite make shifts, from games played by the less-seen team and mismatch."""
    b = np.searchsorted(cal["gp_edges"], games_played, side="right") - 1
    extra = np.maximum(np.abs(exp_margin) - 12, 0)
    return tuple(np.sqrt(np.maximum(np.asarray(cal[k])[b] + cal[k + "_mismatch"] * extra, 0)) for k in ("var_common", "var_edge"))


def inputs(rates, const, cal, games_played, neutral):
    """Simulator inputs for a slate: what sim.simulate takes, plus poss and target.

    `rates` must also hold "ppp" (anchor rating) and "pace" (regulation possessions).
    cal: params.json's "cal": ppp_a, w (direct scoring rating), w_comp (components), site (home edge left
    over by the two ratings), stretch, analytic_gap, pace_a, tempo.
    """
    r = clip_rates(rates)
    comp = analytic_ppp(r, const)
    target = cal["ppp_a"] + cal["w"] * rates["ppp"] + cal["w_comp"] * comp
    target = target + cal["site"] * np.where(np.asarray(neutral, bool), 0., 1.)[:, None] * [.5, -.5]
    mid = target.mean(1, keepdims=True)
    target = mid + cal["stretch"] * (target - mid)
    shift = solve_shift(r, const, target + cal["analytic_gap"])
    poss = rates["pace"].mean(1) + cal["pace_a"]
    margin = (target[:, 0] - target[:, 1]) * poss
    common, edge = spread(cal, games_played, margin)
    return {"rates": r, "shift": shift, "tempo": tempo_for(poss, r, cal["tempo"]), "poss": poss, "target": target,
            "exp_margin": margin, "sd_common": common, "sd_edge": edge}


def run(inp, sl, const, n, seed):
    """Simulate the games in slice or index `sl` of an inputs() dict."""
    return S.simulate({k: v[sl] for k, v in inp["rates"].items()}, inp["tempo"][sl], const, n, seed,
                      **{k: inp[k][sl] for k in ("shift", "exp_margin", "sd_common", "sd_edge")})


def to_joint(res, g, *, event_id, seed, model_version, asof_utc, inputs_sha256):
    """One game's draws as the shared JointDraws contract. 2H includes overtime, as graded in
    sportsedge/grading/settlement.py; second-half regulation points are REG minus 1H."""
    from sportsedge.sim import JointDraws
    p = res["PTS"][g].astype(np.int64)                # (n, 2, 3)
    jd = JointDraws(sport="CBB", event_id=event_id, n=p.shape[0], seed=seed, model_version=model_version,
                    asof_utc=asof_utc, inputs_sha256=inputs_sha256)
    for s, name in enumerate(("HOME", "AWAY")):
        jd.add(name, "POINTS", p[:, s, 0], "1H").add(name, "POINTS", p[:, s, 1] + p[:, s, 2], "2H")
        jd.add(name, "POINTS", p[:, s, 0] + p[:, s, 1], "REG").add(name, "POINTS", p[:, s].sum(1), "FG")
        for k in S.STATS[:-1]:
            jd.add(name, k, res[k][g, :, s])
    return jd
