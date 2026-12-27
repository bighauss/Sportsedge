"""Player workloads inside the simulated college game. PAPER / 0u challenger.

Every draw already holds each team's plays, yards, touchdowns and turnovers. This file splits those
numbers into passing, rushing and receiving and hands them to named players, with an explicit OTHER row
for everyone not named, so players plus OTHER equal the team in every draw. Shares come from box scores
of earlier games of the same team. The named starting quarterback takes the quarterback role's volume.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .ratings import walk_forward

BOX = ("pa", "cmp", "pyds", "ptd", "pint", "ra", "ryds", "rtd", "rec", "reyds", "retd")
TEAM_STATS = ("prate", "ypa", "ypc", "cp")
# chosen on 2022-2024 only (PREREG_players.md): per-game fade, last-season weight, share shrink in games,
# Dirichlet concentration of carries and catches, yards noise
TUNED = {"fade": 0.8, "carry": 0.2, "shrink": 0.3, "absent": 0.25, "k_ra": 20.0, "k_rec": 40.0, "sd_carry": 8.0, "sd_qb": 11.0,
         "g_rec": 1.3, "floor": 0.03}
SPLIT_BINS = (-17, 17)                     # final margin bins for the starter's share of attempts
NAMES = {"pa": "PASS_ATT", "cmp": "COMPLETIONS", "pyds": "PASS_YDS", "ptd": "PASS_TDS", "pint": "INTERCEPTIONS",
         "ra": "RUSH_ATT", "ryds": "RUSH_YDS", "rtd": "RUSH_TDS", "rec": "RECEPTIONS", "reyds": "REC_YDS",
         "retd": "REC_TDS", "td": "TDS", "first": "FIRST_TD"}


def _n(s):
    return pd.to_numeric(s, errors="coerce").fillna(0)


def load_box(root, seasons, games):
    """One row per player, team and game. ESPN's "Team" row (kneels, spikes) keeps id -1 and stays in the totals."""
    out = []
    for y in seasons:
        b = pd.read_parquet(f"{root}/pbox_{y}.parquet")
        ca = b["completions/passingAttempts"].astype("string").str.split("/", expand=True)
        b = b.assign(cmp=_n(ca[0]), pa=_n(ca[1]), pyds=_n(b.passingYards), ptd=_n(b.passingTouchdowns),
                     pint=_n(b.interceptions).where(b.category == "passing", 0), ra=_n(b.rushingAttempts), ryds=_n(b.rushingYards),
                     rtd=_n(b.rushingTouchdowns), rec=_n(b.receptions), reyds=_n(b.receivingYards), retd=_n(b.receivingTouchdowns))
        b = b[b.category.isin(["passing", "rushing", "receiving"])]
        pid = pd.to_numeric(b.athlete_id, errors="coerce").fillna(-1).astype("int64")
        b = b.assign(pid=pid.where(pid > 0, -1), name=b.athlete_name)
        out.append(b.groupby(["game_id", "team_id", "pid"]).agg(**{k: (k, "sum") for k in BOX}, name=("name", "first")).reset_index())
    b = pd.concat(out, ignore_index=True)
    g = games[["game_id", "season", "day", "home_id"]]
    return b.merge(g, on="game_id").assign(home=lambda x: x.team_id == x.home_id).sort_values(["day", "game_id", "team_id", "pid"]).reset_index(drop=True)


def team_box(box):
    t = box.groupby(["game_id", "team_id", "season", "day", "home"])[list(BOX)].sum().reset_index()
    return t[(t.pa >= 5) & (t.ra >= 5)].reset_index(drop=True)


def team_rates(tb, tg, seasons, only=None):
    """Walk-forward expected pass rate, yards per attempt and carry, completion rate per team-game."""
    x = tg[["game_id", "season", "day", "neutral_site", "fbs", "home", "o", "d", "pts"]].merge(
        tb.drop(columns=["season", "day", "team_id"]), on=["game_id", "home"], how="left")
    x["prate"], x["ypa"] = x.pa / (x.pa + x.ra), x.pyds / x.pa
    x["ypc"], x["cp"] = x.ryds / x.ra, x.cmp / x.pa
    p, h = walk_forward(x, TEAM_STATS, seasons, only, half_life=250, season_keep=.6, ridge=2.0)
    H = np.where(x.neutral_site, 0.0, np.where(x.home, .5, -.5))
    for j, s in enumerate(TEAM_STATS):
        x["e_" + s] = p[:, j] + h[:, j] * H
    return x


def _logit(p):
    p = np.clip(p, .02, .98)
    return np.log(p / (1 - p))


def _ols(X, y):
    A = np.c_[X, np.ones(len(y))]
    b = np.linalg.lstsq(A, y, rcond=None)[0]
    return b, float((y - A @ b).std())


def fit_team(x, drives):
    """x: team_rates rows of finished seasons (both teams of a game present). -> split parameters."""
    x = x.dropna(subset=["prate"] + ["e_" + s for s in TEAM_STATS])
    opp = x[["game_id", "home", "pts"]].assign(home=lambda v: ~v.home).rename(columns={"pts": "opp"})
    x = x.merge(opp, on=["game_id", "home"])
    m = (x.pts - x.opp).to_numpy() / 10
    b, sd = _ols(np.c_[_logit(x.e_prate), m], _logit(x.prate).to_numpy())
    p = {"prate": b.tolist(), "prate_sd": sd}
    Y, e1, e2 = x.pyds + x.ryds, x.pa * x.e_ypa, x.ra * x.e_ypc
    b, sd = _ols((Y - e1 - e2).to_numpy()[:, None], (x.pyds - e1).to_numpy())
    p["pyds"], p["pyds_sd"] = b.tolist(), sd
    b, sd = _ols(np.c_[x.e_cp, x.ypa - x.e_ypa], x.cp.to_numpy())
    p["cp"], p["cp_sd"] = b.tolist(), sd
    td = x[(x.ptd + x.rtd) > 0]
    f = (td.pyds / (td.pyds + td.ryds).clip(lower=1)).clip(0, 1).to_numpy()
    w = np.sqrt((td.ptd + td.rtd).to_numpy())
    A = np.c_[f, np.ones(len(f))]
    p["ptd"] = np.linalg.lstsq(A * w[:, None], (td.ptd / (td.ptd + td.rtd)).to_numpy() * w, rcond=None)[0].tolist()
    k = drives[drives.game_id.isin(x.game_id) & ~drives.ot]
    p["pint"] = float(x.pint.sum() / k.cat.isin(["TO", "DEFTD"]).sum())
    dp = k.groupby(["game_id", "home"]).plays.sum().rename("dplays").reset_index()
    z = x.merge(dp, on=["game_id", "home"])
    p["plays"] = float((z.pa + z.ra).sum() / z.dplays.sum())
    return p


def fit_players(box, x):
    """League rates used for shrinkage and the starter's share of attempts by final margin."""
    b = box[box.pid > 0]
    lead = b.sort_values("pa").groupby(["game_id", "team_id"]).tail(1)
    tot = box.groupby(["game_id", "team_id"]).pa.sum().rename("tpa").reset_index()
    pts = x[["game_id", "home", "pts"]]
    mg = pts.merge(pts.assign(home=lambda v: ~v.home), on=["game_id", "home"], suffixes=("", "_o"))
    lead = lead.merge(tot, on=["game_id", "team_id"]).merge(mg, on=["game_id", "home"])
    lead = lead[lead.tpa >= 10]
    s, k = (lead.pa / lead.tpa).to_numpy(), np.searchsorted(SPLIT_BINS, (lead.pts - lead.pts_o).to_numpy())
    rng = np.random.default_rng(0)
    return {"start": [np.sort(rng.choice(s[k == i], 400)).tolist() for i in range(3)],
            "ypc": float(b.ryds.sum() / b.ra.sum()), "ypc_qb": float(lead.ryds.sum() / lead.ra.sum()), "ypr": float(b.reyds.sum() / b.rec.sum()),
            "rtd": float(b.rtd.sum() / b.ra.sum()), "retd": float(b.retd.sum() / b.rec.sum())}


class Usage:
    """Trailing player shares of one team, from its games before `day`."""

    def __init__(self, box, tuned=None):
        self.u = dict(TUNED, **(tuned or {}))
        self.by = {t: g for t, g in box.groupby("team_id")}

    def shares(self, team, day, season, starter=None):
        g = self.by.get(team)
        if g is None:
            return None
        g = g[(g.day < day - .4) & (g.season >= season - 1)]
        order = g.drop_duplicates("game_id").game_id.tolist()[::-1]
        if not order:
            return None
        age = g.game_id.map({k: i for i, k in enumerate(order)}).to_numpy()
        w = self.u["fade"] ** age * np.where(g.season == season, 1.0, self.u["carry"])
        now = g.season.to_numpy() == season
        n_now = len(set(g.game_id[now]))
        tot = g.groupby("game_id")[["pa", "ra", "rec"]].transform("sum")
        P = g.assign(w=w, tra=w * tot.ra, trec=w * tot.rec, seen=np.where(now if n_now >= 2 else True, age, 99),
                     **{"w_" + k: w * g[k] for k in BOX})
        P = P[P.pid > 0].groupby("pid").agg(name=("name", "last"), seen=("seen", "min"), games=("w", "sum"), tra=("tra", "sum"),
                                            trec=("trec", "sum"), **{k: ("w_" + k, "sum") for k in BOX})
        last = g[(g.game_id == order[0]) & (g.pid > 0)]
        role = g[g.pid > 0].assign(w=w[g.pid.to_numpy() > 0], tra=tot.ra).sort_values("pa").groupby("game_id").tail(1)
        qb = starter if starter is not None else (int(last.sort_values("pa").pid.iloc[-1]) if len(last) and last.pa.max() > 0 else None)
        P = P[(P.seen <= 2) | (P.index == qb)]
        if qb is not None and qb not in P.index:
            P.loc[qb] = [str(qb), 0, 0.0, 0.0, 0.0] + [0.0] * len(BOX)
        s = self.u["shrink"]
        # team games without a row for the player count in part: an unused receiver has no box row
        whole = (g.assign(w=w).drop_duplicates("game_id").set_index("game_id").w * g.groupby("game_id")[["ra", "rec"]].sum().T).T.sum()
        tra, trec = (P[c] + self.u["absent"] * (whole[k] - P[c]) for c, k in (("tra", "ra"), ("trec", "rec")))
        out = pd.DataFrame({"name": P.name, "ra_s": P.ra / (tra + s * 36.0), "rec_s": P.rec / (trec + s * 18.0),
                            "ypc": P.ryds, "ypr": P.reyds, "c": P.ra, "r": P.rec, "rtd": P.rtd, "retd": P.retd})
        if qb is not None:
            rs = float((role.w * role.ra).sum() / max((role.w * role.tra).sum(), 1e-9))
            own = P.loc[qb]
            out.loc[qb, "ra_s"] = (own.ra + 72 * rs) / (own.tra + 72)
        return out.astype({c: float for c in out.columns if c != "name"}), qb


def _alloc(rng, total, share, k):
    """Dirichlet-multinomial split of integer `total` (n,) over players; shares sum to 1."""
    g = rng.gamma(np.maximum(k * share, 1e-3), size=(len(total), len(share)))
    return rng.multinomial(total, g / np.maximum(g.sum(1, keepdims=True), 1e-300))


def _round_rows(v, total):
    """Integers per row that keep the row total: round the running sum, so zeros stay zero."""
    r = np.diff(np.rint(v.cumsum(1)), axis=1, prepend=0).astype(np.int64)
    r[:, -1] += total - r.sum(1)                                        # only when nobody had a touch
    return r


def split_team(rng, tp, lg, res, t, rate, sh, qb, tuned=None):
    """One team in one game. res: that game's simulated team columns (n, 2). -> dict stat -> (n, players + OTHER)."""
    u = dict(TUNED, **(tuned or {}))
    n = len(res["plays"])
    pts = res["pts"].sum(2)
    margin = pts[:, t] - pts[:, 1 - t]
    plays = np.maximum(np.rint(res["plays"][:, t] * tp["plays"]).astype(int), 10)
    yds = res["yds"][:, t].astype(float)
    a, b, c = tp["prate"]
    lo = a * _logit(rate["e_prate"]) + b * margin / 10 + c + rng.normal(0, tp["prate_sd"], n)
    pa = np.clip(np.rint(plays / (1 + np.exp(-lo))), 1, plays - 1).astype(int)
    ra = plays - pa
    e1, e2 = pa * rate["e_ypa"], ra * rate["e_ypc"]
    pyds = np.rint(np.maximum(e1 + tp["pyds"][0] * (yds - e1 - e2) + tp["pyds"][1] + rng.normal(0, tp["pyds_sd"], n), 0))
    ryds = yds - pyds
    cp = tp["cp"][0] * rate["e_cp"] + tp["cp"][1] * (pyds / pa - rate["e_ypa"]) + tp["cp"][2] + rng.normal(0, tp["cp_sd"], n)
    cmp_ = np.clip(np.rint(cp * pa), np.where(pyds > 0, 1, 0), pa).astype(int)
    otd = res["otd"][:, t].astype(int)
    f = np.clip(pyds / np.maximum(yds, 1), 0, 1)
    ptd = np.minimum(rng.binomial(otd, np.clip(tp["ptd"][0] * f + tp["ptd"][1], .02, .98)), cmp_)
    rtd = otd - ptd
    pint = np.minimum(rng.binomial(res["to"][:, t] + res["dtd"][:, 1 - t], min(tp["pint"], 1)), pa - cmp_)
    ids = list(sh.index)
    m = len(ids) + 1
    out = {k: np.zeros((n, m), np.int64) for k in NAMES}
    # passing: the starter's share by game script, the rest is OTHER
    bin_ = np.searchsorted(SPLIT_BINS, margin)
    share = np.array(lg["start"])[bin_, rng.integers(0, 400, n)]
    q = ids.index(qb) if qb in ids else m - 1
    qa = np.rint(share * pa).astype(int) if q != m - 1 else pa
    qc = rng.hypergeometric(cmp_, pa - cmp_, qa)
    qt = rng.hypergeometric(ptd, cmp_ - ptd, qc)
    qi = rng.hypergeometric(pint, pa - cmp_ - pint, qa - qc)
    qy = np.rint(pyds * np.where(cmp_ > 0, qc / np.maximum(cmp_, 1), 0)).astype(int)
    for k, v, tot in (("pa", qa, pa), ("cmp", qc, cmp_), ("pyds", qy, pyds.astype(int)), ("ptd", qt, ptd), ("pint", qi, pint)):
        out[k][:, q] += v
        out[k][:, m - 1] += tot - v
    # rushing and receiving
    for kind, tot, ty, tt, cs, kk in (("ra", ra, ryds, rtd, "ra_s", u["k_ra"]), ("rec", cmp_, pyds, ptd, "rec_s", u["k_rec"])):
        s = sh[cs].to_numpy(float).copy()
        s *= min(1.0, (1 - u["floor"]) / max(s.sum(), 1e-9))
        s = np.append(s, 1 - s.sum())
        cnt = _alloc(rng, tot, s, kk)
        used, y0, t0 = (sh.c, sh.ypc, sh.rtd) if kind == "ra" else (sh.r, sh.ypr, sh.retd)
        per, tdr = (lg["ypc"], lg["rtd"]) if kind == "ra" else (lg["ypr"], lg["retd"])
        k0, k1 = (60, 120) if kind == "ra" else (15, 60)
        eff = np.append(((y0 + k0 * per) / (used + k0)).to_numpy(float), per)
        tdw = np.append(((t0 + k1 * tdr) / (used + k1)).to_numpy(float), tdr)
        if kind == "ra":
            sd = np.full(m, u["sd_carry"])
            if q != m - 1:                                              # sacks count as quarterback carries
                eff[q] = (y0.iloc[q] + 30 * lg["ypc_qb"]) / (used.iloc[q] + 30)
                sd[q] = u["sd_qb"]
            y = cnt * eff + np.sqrt(cnt) * sd * rng.standard_normal(cnt.shape)
            y += (ty - y.sum(1))[:, None] * cnt / np.maximum(cnt.sum(1, keepdims=True), 1)
        else:
            g = np.where(cnt > 0, rng.gamma(np.maximum(cnt * u["g_rec"], 1e-3)) * eff, 0.0)
            y = ty[:, None] * g / np.maximum(g.sum(1, keepdims=True), 1e-9)
        out[kind] = cnt
        out["ryds" if kind == "ra" else "reyds"] = _round_rows(y, ty.astype(np.int64))
        w = cnt * tdw
        w[:, -1] += (w.sum(1) <= 0)
        out["rtd" if kind == "ra" else "retd"] = rng.multinomial(tt, w / w.sum(1, keepdims=True))
    out["td"] = out["rtd"] + out["retd"]
    # each of a team's touchdowns is equally likely to have been its first
    hit = np.flatnonzero((res["first_td"] == t) & (out["td"].sum(1) > 0))
    pick = (rng.random(len(hit))[:, None] * out["td"][hit].sum(1, keepdims=True) >= out["td"][hit].cumsum(1)).sum(1)
    out["first"][hit, pick] = 1
    return out


def add_to_joint(j, team, ids, out, res, t):
    """Write player, OTHER, D/ST and team columns; reconciles every stat in every draw."""
    subj = [str(i) for i in ids] + [team + "_OTHER"]
    for k, name in NAMES.items():
        for i, s in enumerate(subj):
            j.add(s, name, out[k][:, i])
        if k not in ("td", "first"):
            j.add(team, name, out[k].sum(1))
            j.reconcile((team, name), [(s, name) for s in subj])
    dst = team + "_DST"
    j.add(dst, "TDS", res["dtd"][:, t])
    j.add(dst, "FIRST_TD", res["first_td"] == t + 2)
    j.reconcile((team, "TDS"), [(s, "TDS") for s in subj + [dst]])
    j.reconcile((team, "FIRST_TD"), [(s, "FIRST_TD") for s in subj + [dst]])
    return j
