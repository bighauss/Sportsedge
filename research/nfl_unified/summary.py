"""Aggregate `run_eval` rows: calibration, log loss and CRPS against the naive baselines. PAPER / 0u."""
import numpy as np
import pandas as pd

from research.shared_bootstrap import mean_difference
from sportsedge.sim import evaluate as EV

QUARTER = ("1Q", "2Q", "3Q", "4Q")


def base_table(train, k=5.0):
    """{(stat, group): rate} of clearing the player's own naive line, from training rows only."""
    t = train.assign(o=train.y > train.line)
    return {**t.groupby("stat").o.mean().to_dict(), **t.groupby(["stat", "group"]).o.mean().to_dict()}, k


def base_p(d, table):
    rate, k = table
    r = np.array([rate.get((s, g), rate.get(s, 0.5)) for s, g in zip(d.stat, d.group)])
    return (d.hits.to_numpy() + k * r) / (d.n_hist.to_numpy() + k)


def fit_k(train):
    """Shrink constant of the naive baseline per stat, chosen on training rows (gives it its best shot)."""
    out = {}
    rate, _ = base_table(train)
    for s, d in train.groupby("stat"):
        y = (d.y > d.line).to_numpy()
        ll = {k: _ll(base_p(d, (rate, k)), y).mean() for k in (2, 5, 10, 20, 40, 80)}
        out[s] = min(ll, key=ll.get)
    return rate, out


def _ll(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -np.where(y, np.log(p), np.log(1 - p))


def diff(df, d, block="game_id", reps=2000):
    m = mean_difference({k: list(v) for k, v in pd.Series(np.asarray(d), index=df[block].to_numpy()).groupby(level=0)}, reps=reps, block_unit=block)
    return m


def players(d, base, reps=2000):
    """One line per stat: n, bias, log loss at the naive line, CRPS and 50/80% coverage, model vs naive."""
    rate, ks = base
    rows = []
    for s, x in d.groupby("stat", sort=False):
        y = (x.y > x.line).to_numpy()
        pb = base_p(x, (rate, ks.get(s, 5)))
        a, b = _ll(x.p.to_numpy(), y), _ll(pb, y)
        c = x.crps_base.notna()
        r = diff(x, a - b, reps=reps)
        rows.append(dict(stat=s, n=len(x), mean=x["mean"].mean(), actual=x.y.mean(), p=x.p.mean(), obs=y.mean(), ll=a.mean(), ll_naive=b.mean(),
                         ll_diff=r["mean"], lo=r["ci95"][0], hi=r["ci95"][1], crps=x.crps[c].mean(), crps_naive=x.crps_base[c].mean(),
                         mae=(x.med - x.y).abs()[c].mean(), mae_naive=(x.base_med - x.y).abs()[c].mean(), **coverage(x.pit_lo, x.pit_hi)))
    return pd.DataFrame(rows)


def coverage(lo, hi, levels=(0.5, 0.8), seed=7):
    """Share of outcomes inside the central interval, by randomised PIT (exact for discrete draws)."""
    u = np.random.default_rng(seed).random(len(lo))
    pit = np.asarray(lo) + u * (np.asarray(hi) - np.asarray(lo))
    return {f"cov{int(q * 100)}": float((np.abs(pit - 0.5) <= q / 2).mean()) for q in levels}


def games(g):
    out = {}
    for per in ("FG", "REG", "1H", "2H", *QUARTER):
        for k in ("m", "t"):
            c = f"{per}_{k}"
            out[c] = dict(sim=g[c].mean(), actual=g[c + "_y"].mean(), crps=g[c + "_crps"].mean(), mae=(g[c] - g[c + "_y"]).abs().mean(),
                          **coverage(g[c + "_lo"], g[c + "_hi"]))
    t = pd.DataFrame(out).T
    s = {"ot": (g.ot.mean(), g.ot_y.mean())}
    tot, toty = g.FG_t.mean(), g.FG_t_y.mean()
    for q in QUARTER:
        s["share_" + q] = (g[q + "_t"].mean() / tot, g[q + "_t_y"].mean() / toty)
        s["tie_" + q] = (g[q + "_p_tie"].mean(), (g[q + "_m_y"] == 0).mean())
    s["tie_1H"] = (g["1H_p_tie"].mean(), (g["1H_m_y"] == 0).mean())
    for x in ("PASS_ATT", "PASS_YDS", "RUSH_ATT", "RUSH_YDS", "DEF_SACKS", "DEF_INTERCEPTIONS", "TACKLES_ASSISTS", "FG_MADE", "TDS"):
        s[x] = tuple(pd.concat([g[f"HOME_{x}{e}"], g[f"AWAY_{x}{e}"]]).mean() for e in ("", "_y"))
        s[x + "_cov"] = tuple(coverage(pd.concat([g[f"HOME_{x}_lo"], g[f"AWAY_{x}_lo"]]), pd.concat([g[f"HOME_{x}_hi"], g[f"AWAY_{x}_hi"]])).values())
    return t, pd.DataFrame(s, index=["sim", "actual"]).T


def pairs(p, base_rates=None):
    """Joint hit rate and correlation: simulated against observed, beside the independence product."""
    rows = []
    for k, x in p.groupby("pair", sort=False):
        y = (x.y1 & x.y2).to_numpy()
        z = ((x.v1 - x.m1) / x.s1) * ((x.v2 - x.m2) / x.s2)
        z1, z2 = (x.v1 - x.m1) / x.s1, (x.v2 - x.m2) / x.s2
        dd = diff(x, _ll(x.p_joint.to_numpy(), y) - _ll(x.p_indep.to_numpy(), y))
        r = np.corrcoef(z1, z2)[0, 1]
        rng = np.random.default_rng(7)
        gi = list(x.groupby("game_id").indices.values())
        a, b = z1.to_numpy(), z2.to_numpy()
        bs = []
        for _ in range(500):
            i = np.concatenate([gi[q] for q in rng.integers(len(gi), size=len(gi))])
            bs.append(np.corrcoef(a[i], b[i])[0, 1])
        rows.append(dict(pair=k, n=len(x), sim_corr=x["corr"].mean(), hist_corr=r, lo=np.quantile(bs, .025), hi=np.quantile(bs, .975),
                         p_joint=x.p_joint.mean(), p_indep=x.p_indep.mean(), obs=y.mean(), ll_vs_indep=dd["mean"], ll_lo=dd["ci95"][0], ll_hi=dd["ci95"][1]))
        del z
    return pd.DataFrame(rows)


__all__ = ["EV", "base_table", "fit_k", "games", "pairs", "players"]
