"""Score simulated seasons against baselines on the same rows. PAPER / 0u, research only."""
from __future__ import annotations

import numpy as np

from models.mlb.sportsedge_mlb_model import W
from sportsedge.sim.evaluate import score_binary, score_numeric

from .baselines import LINES, SP_LINES, game_lines, nb_tables, player_lines

EPS = 1e-6
TOTALS, F5_TOTALS, TT = (6.5, 7.5, 8.5, 9.5, 10.5), (3.5, 4.5, 5.5), (2.5, 3.5, 4.5, 5.5)


def over(pmf, line):
    return pmf[..., int(np.floor(line)) + 1:].sum(-1)


def conv(a, h):
    return np.convolve(a, h)


def margin_over(a, h, line):
    """P(home - away > line)."""
    d = np.arange(len(h))[None, :] - np.arange(len(a))[:, None]
    return float((np.outer(a, h) * (d > line)).sum())


def rows(fr, ids, sim, base):
    """Binary rows {market: list of dicts} and numeric rows for games `ids` (order of the sim arrays)."""
    gl = game_lines(fr)
    g = fr.games.set_index("game_pk")
    bl, pl = player_lines(fr)
    nine = {}
    bd = {(a, t, s): i for i, (a, t, s) in enumerate(zip(bl.game_pk, bl.top, bl.batter))}
    pd_ = {(a, t): i for i, (a, t) in enumerate(zip(pl.game_pk, pl.top))}
    bv, pv = {k: bl[k].to_numpy() for k in LINES}, {k: pl[k].to_numpy() for k in SP_LINES}
    bi = [(k, x) for k, xs in LINES.items() for x in xs]
    si = [(k, x) for k, xs in SP_LINES.items() for x in xs]
    fg, f5, i1 = (gl[k].to_numpy() for k in ("FG", "F5", "1IN"))
    at = {k: i for i, k in enumerate(gl["FG"].index)}
    B, N = {}, {}
    add = lambda m, day, p, y, **kw: B.setdefault(m, []).append(dict(day=day, p=float(p), won=bool(y), **{k: float(v) for k, v in kw.items()}))
    num = lambda m, day, p, y, **kw: N.setdefault(m, []).append(dict(day=day, pred=float(p), actual=float(y), **{k: float(v) for k, v in kw.items()}))
    m5 = np.arange(sim["f5_margin"].shape[-1]) - (sim["f5_margin"].shape[-1] // 2)
    mg = np.arange(sim["margin"].shape[-1]) - (sim["margin"].shape[-1] // 2)
    ev = lambda p: float(p @ np.arange(len(p)))
    for i, (pk, lineup) in enumerate(ids):
        b, day, j = base[pk], int(g.loc[pk, "day"]), at[pk]
        a, h = fg[j]
        nat, lea = (nb_tables(b[k]) for k in ("native", "league"))
        tot = {"native": conv(*nat), "league": conv(*lea)}
        hw = {k: margin_over(*v, 0) + W["home_extra_inn_win"] * margin_over(*v, -.5) - W["home_extra_inn_win"] * margin_over(*v, 0)
              for k, v in (("native", nat), ("league", lea))}
        add("ML_HOME", day, sim["margin"][i][mg > 0].sum(), h > a, **hw)
        for x in (-1.5, 1.5):
            add(f"RL_HOME{x:+}", day, sim["margin"][i][mg + x > 0].sum(), h - a + x > 0, native=margin_over(*nat, -x), league=margin_over(*lea, -x))
        for x in TOTALS:
            add(f"TOTAL_{x}", day, over(sim["total"][i], x), a + h > x, **{k: over(v, x) for k, v in tot.items()})
        for s, r in enumerate((a, h)):
            for x in TT:
                add(f"TT_{x}", day, over(sim["runs"][i, s], x), r > x, native=over(nat[s], x), league=over(lea[s], x))
            num("TEAM_RUNS", day, ev(sim["runs"][i, s]), r, native=b["native"][s], league=b["league"][s])
        num("TOTAL", day, ev(sim["total"][i]), a + h, native=b["native"].sum(), league=b["league"].sum())
        num("MARGIN", day, ev(sim["runs"][i, 1]) - ev(sim["runs"][i, 0]), h - a, native=b["native"][1] - b["native"][0], league=b["league"][1] - b["league"][0])
        a5, h5 = f5[j]
        n5, l5 = (nb_tables(b[k], share=W["f5_share"]) for k in ("native", "league"))
        for x in F5_TOTALS:
            add(f"F5_TOTAL_{x}", day, over(sim["f5_total"][i], x), a5 + h5 > x, native=over(conv(*n5), x), league=over(conv(*l5), x))
        if a5 != h5:
            two = lambda v: margin_over(*v, 0) / (1 - margin_over(*v, -.5) + margin_over(*v, 0))
            w, l = sim["f5_margin"][i][m5 > 0].sum(), sim["f5_margin"][i][m5 < 0].sum()
            add("F5_ML_HOME", day, w / (w + l), h5 > a5, native=two(n5), league=two(l5))
        num("F5_TOTAL", day, ev(sim["f5_total"][i]), a5 + h5, native=b["native"].sum() * W["f5_share"], league=b["league"].sum() * W["f5_share"])
        nr = {k: np.prod(nb_tables(b[k], W["first_inn_var_ratio"], W["first_inn_share"])[:, 0]) for k in ("native", "league")}
        add("NRFI", day, sim["i1_total"][i][0], i1[j].sum() == 0, **nr)
        J = sim["joint"]
        pw = (sim["margin"][i][mg < 0].sum(), sim["margin"][i][mg > 0].sum())
        won = (a > h, h > a)
        joint = lambda m, p, y, ind: add("JOINT_" + m, day, p, y, indep=ind)
        joint("HOME_WIN+OVER_8.5", J["HOME_WIN+OVER_8.5"][i], won[1] and a + h > 8.5, pw[1] * over(sim["total"][i], 8.5))
        for s in (0, 1):
            top = s == 0
            k = pd_[pk, not top]                      # side s pitches in the other half
            for q, (stat, x) in enumerate(si):
                extra = {"k1": over(b["k1", s], x)} if stat == "PITCHER_K" else {}
                add(f"{stat}_{x}", day, over(sim[stat][i, s], x), pv[stat][k] > x, freq=b["sp"][s][q], **extra)
            for stat in SP_LINES:
                extra = {"k1": ev(b["k1", s])} if stat == "PITCHER_K" else {}
                num(stat, day, ev(sim[stat][i, s]), pv[stat][k], **extra)
            for m, stat, x in (("K_OVER_5.5+WIN", "PITCHER_K", 5.5), ("OUTS_OVER_17.5+WIN", "PITCHER_OUTS", 17.5)):
                joint(m, J[m][i, s], pv[stat][k] > x and won[s], over(sim[stat][i, s], x) * pw[s])
            for slot in range(9):
                r = bd[pk, top, int(lineup[s][slot])]
                H, R, T = (over(sim[q][i, s, slot], x) for q, x in (("HITS", .5), ("RUNS", .5), ("TOTAL_BASES", 1.5)))
                hit, run, tb = bv["HITS"][r] > 0, bv["RUNS"][r] > 0, bv["TOTAL_BASES"][r] > 1.5
                joint("HIT+RUN", J["HIT+RUN"][i, s, slot], hit and run, H * R)
                joint("RUN+WIN", J["RUN+WIN"][i, s, slot], run and won[s], R * pw[s])
                joint("TB_OVER_1.5+TT_OVER_4.5", J["TB_OVER_1.5+TT_OVER_4.5"][i, s, slot], tb and (a, h)[s] > 4.5,
                      T * over(sim["runs"][i, s], 4.5))
                for q, (stat, x) in enumerate(bi):
                    add(f"{stat}_{x}", day, over(sim[stat][i, s, slot], x), bv[stat][r] > x, freq=b["bat"][s, slot][q])
    return B, N


def _ll(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return -np.log(np.where(y, p, 1 - p))


def paired(d, day, *, reps=2000, seed=7):
    """Mean of paired differences with a whole-day bootstrap 95% interval."""
    u, inv = np.unique(day, return_inverse=True)
    s, n = np.bincount(inv, d), np.bincount(inv)
    r = np.random.default_rng(seed).integers(0, len(u), (reps, len(u)))
    m = s[r].sum(1) / n[r].sum(1)
    return float(d.mean()), float(np.quantile(m, .025)), float(np.quantile(m, .975))


def table(B, N):
    """One line per market: n, model loss, each baseline's loss and the paired difference."""
    out = {}
    for m, rs in B.items():
        y, p, day = (np.array([r[k] for r in rs]) for k in ("won", "p", "day"))
        e = {"n": len(rs), "base_rate": y.mean(), "pred": p.mean(), "log_loss": _ll(p, y).mean(), "vs": {}}
        for k in rs[0]:
            if k not in ("day", "p", "won"):
                q = np.array([r[k] for r in rs])
                e["vs"][k] = {"log_loss": _ll(q, y).mean(), "diff": paired(_ll(p, y) - _ll(q, y), day)}
        out[m] = e
    for m, rs in N.items():
        y, p, day = (np.array([r[k] for r in rs]) for k in ("actual", "pred", "day"))
        e = {"n": len(rs), "mae": np.abs(p - y).mean(), "bias": (p - y).mean(), "vs": {}}
        for k in rs[0]:
            if k not in ("day", "pred", "actual"):
                q = np.array([r[k] for r in rs])
                e["vs"][k] = {"mae": np.abs(q - y).mean(), "diff": paired(np.abs(p - y) - np.abs(q - y), day)}
        out["MAE_" + m] = e
    return out


def coverage(pmf, actual, level=.8):
    """Share of actuals inside the central interval, and the interval's own probability (discrete, so >= level)."""
    c = np.cumsum(pmf, -1)
    lo, hi = ((c >= x - 1e-9).argmax(-1) for x in ((1 - level) / 2, 1 - (1 - level) / 2))
    a = np.minimum(actual, pmf.shape[-1] - 1)
    below = np.where(lo > 0, np.take_along_axis(c, np.maximum(lo - 1, 0)[..., None], -1)[..., 0], 0)
    own = np.take_along_axis(c, hi[..., None], -1)[..., 0] - below
    return {"n": int(a.size), "inside": float(((a >= lo) & (a <= hi)).mean()), "own": float(own.mean())}


def show(t, keys=None):
    for m, e in t.items():
        if keys and m not in keys:
            continue
        head = f"{m:32s} n={e['n']:6d} " + (f"ll={e['log_loss']:.4f} base={e['base_rate']:.3f} pred={e['pred']:.3f}" if "log_loss" in e
                                              else f"mae={e['mae']:.4f} bias={e['bias']:+.3f}")
        print(head, *[f"| {k} {v['diff'][0]:+.4f} [{v['diff'][1]:+.4f},{v['diff'][2]:+.4f}]" for k, v in e["vs"].items()])


__all__ = ["rows", "table", "coverage", "show", "score_binary", "score_numeric"]
