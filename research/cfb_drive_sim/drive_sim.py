"""College football drive-by-drive Monte Carlo, vectorised over draws and games. PAPER / 0u challenger.

fit() turns finished drives into look-up tables; simulate() plays ordered possessions from them:
outcome (multinomial logit on field position, matchup strength, clock and score state), clock used,
next field position, conversions, and the season's overtime rule. One correlated strength shock per
offence and one tempo shock per game stand for what the ratings do not know. No price is ever read.
"""
from __future__ import annotations

import numpy as np

from sportsedge.sim import JointDraws

from .data import CATS

VERSION = "cfb_drive_sim_v1"
C = {c: i for i, c in enumerate(CATS)}
K = len(CATS)
YK = (10, 25, 40, 60, 80, 90)                 # field-position hinges
LK = (30, 60, 120, 240, 480, 900)             # clock ramps (seconds left in the half)
GROUPS = 9                                    # score state of the offence, second half only
LBINS = (90, 180, 400)                        # clock bins of the elapsed-time multiplier
YBINS = (45, 65, 74, 76, 85)                  # start bins of the drive pools
POOL = 1500
DIFF_LO, DIFF_HI = -24, 16                    # fourth-quarter conversion table
PAIR = 0.35                                   # elapsed multiplier shrink count / 1000


# chosen on 2022-2024 walk-forward games only (see PREREG.md): scale of the two teams' shared and opposed
# strength, shock size and its correlation between the teams, tempo shock, clock scale
TUNED = {"k_sum": 0.75, "k_gap": 1.15, "tau": 0.3, "rho": 0.7, "tau_pace": 0.05, "clock": 1.03}


def group(diff):
    """0 behind 25+, 1 -24..-17, 2 -16..-9, 3 -8..-4, 4 -3..-1, 5 tied, 6 +1..8, 7 +9..16, 8 +17 or more."""
    return np.searchsorted([-24, -16, -8, -3, 0, 1, 9, 17], diff, side="right")


def _y_basis(y):
    y = np.asarray(y, float)
    return np.stack([np.ones_like(y), y / 100] + [np.maximum(y - k, 0) / 100 for k in YK], -1)


def _l_basis(left):
    left = np.asarray(left, float)
    return np.stack([np.minimum(left, k) / k for k in LK], -1)


def _g_basis(left):
    left = np.asarray(left, float)
    return np.stack([np.ones_like(left), np.maximum(0, 1 - left / 600), np.maximum(0, 1 - left / 150)], -1)


def design(ytg, left, half, diff, s, h, era):
    """Feature matrix; every block is a function of a few integers, so simulate() uses look-ups."""
    yb, lb, gb = _y_basis(ytg), _l_basis(left), _g_basis(left)
    h2 = np.asarray(half) == 1
    g = group(diff)
    cols = [yb, (s[:, None] * yb[:, :2]), h[:, None], era[:, None],
            lb * ~h2[:, None], lb * h2[:, None], h2[:, None].astype(float), np.clip(diff, -28, 28)[:, None] / 14]
    for k in range(GROUPS):
        if k != 5:
            cols.append(gb * (h2 & (g == k))[:, None])
    cols.append((s * (h2 & (np.abs(diff) >= 25)))[:, None])
    return np.concatenate(cols, 1)


def softmax_fit(X, y, w, k, lam=2.0, iters=30):
    """Weighted multinomial logit by damped Newton steps with a small ridge; last class is the reference."""
    n, p = X.shape
    B = np.zeros((p, k - 1))
    Y = np.zeros((n, k))
    Y[np.arange(n), y] = 1

    def loss(B):
        Z = np.c_[X @ B, np.zeros(n)]
        Z -= Z.max(1, keepdims=True)
        L = Z - np.log(np.exp(Z).sum(1, keepdims=True))
        return float(w @ L[np.arange(n), y]) - lam / 2 * (B[1:] ** 2).sum(), np.exp(L)
    ll, P = loss(B)
    for _ in range(iters):
        G = X.T @ ((Y - P)[:, :-1] * w[:, None])
        G[1:] -= lam * B[1:]
        A = np.empty((p * (k - 1), p * (k - 1)))
        for a in range(k - 1):
            for b in range(a, k - 1):
                v = w * P[:, a] * ((a == b) - P[:, b])
                M = X.T @ (X * v[:, None])
                A[a * p:(a + 1) * p, b * p:(b + 1) * p] = M
                A[b * p:(b + 1) * p, a * p:(a + 1) * p] = M
        A[np.arange(len(A)), np.arange(len(A))] += lam
        step = np.linalg.solve(A, G.T.ravel()).reshape(k - 1, p).T
        t = 1.0
        while True:
            new, Q = loss(B + t * step)
            if new > ll or t < 1e-4:
                break
            t /= 2
        gain = new - ll
        if gain <= 0:
            return np.c_[B, np.zeros(p)]
        B, ll, P = B + t * step, new, Q
        if gain < 1e-7 * abs(ll):
            return np.c_[B, np.zeros(p)]
    raise ValueError("OUTCOME_MODEL_DID_NOT_CONVERGE")


def conversion_tables(td):
    """td: columns pts (6/7/8), diff before the drive, q4. -> P(6,7,8) base and by 4th-quarter margin."""
    td = td[td.pts.isin([6, 7, 8])]
    base = np.array([(td.pts[~td.q4] == p).mean() for p in (6, 7, 8)])
    late = td[td.q4]
    tab = np.empty((DIFF_HI - DIFF_LO + 1, 3))
    for i, x in enumerate(range(DIFF_LO, DIFF_HI + 1)):
        v = late.pts[late["diff"] == x]
        tab[i] = (np.array([(v == p).sum() for p in (6, 7, 8)]) + 10 * base) / (len(v) + 10)
    return base, tab


def _thin(a, rng):
    return a if len(a) <= POOL else a[np.sort(rng.choice(len(a), POOL, replace=False))]


def fit(drives, td, *, ref_season, seed=1):
    """drives: finished drives (data.load_drives) with `s`, `spp`, `nt` (neutral) merged in point in time."""
    rng = np.random.default_rng(seed)
    d = drives[~drives.ot & drives.cat.notna() & drives.s.notna()].reset_index(drop=True)
    d["lastinhalf"] = d.lastinhalf.astype(bool)
    y = d.cat.map(C).to_numpy()
    w = 0.85 ** np.clip(ref_season - d.season.to_numpy(), 0, None)
    h = np.where(d.nt, 0.0, np.where(d.home, .5, -.5))
    s_mean = float(d.s.mean())
    s = d.s.to_numpy() - s_mean
    era = np.clip(d.season.to_numpy() - ref_season, -6, 0) / 3.0
    order = [c for c in range(K) if c != C["PUNT"]] + [C["PUNT"]]      # punt is the reference class
    pos = np.argsort(order)
    X = design(d.ytg.to_numpy(), d.left.to_numpy(), d.half.to_numpy(), d["diff"].to_numpy(), s, h, era)
    B = softmax_fit(X, pos[y], w, K)[:, pos]
    i = 0

    def take(n):
        nonlocal i
        i += n
        return B[i - n:i]
    ny = len(YK) + 2
    grid_y, grid_l = np.arange(100), np.arange(1801)
    by, bs, bh = take(ny), take(2), take(1)
    take(1)                                                             # era term is 0 in the reference season
    bl1, bl2, b2, bd = take(len(LK)), take(len(LK)), take(1), take(1)
    TG = np.zeros((GROUPS, 1801, K))
    for k in range(GROUPS):
        if k != 5:
            TG[k] = _g_basis(grid_l) @ take(3)
    p = {"version": VERSION, "ref_season": ref_season, "s_mean": s_mean, "TY": _y_basis(grid_y) @ by,
         "TS": _y_basis(grid_y)[:, :2] @ bs, "BH": bh[0], "TL": np.stack([_l_basis(grid_l) @ bl1, _l_basis(grid_l) @ bl2 + b2[0]]),
         "TG": TG, "BD": bd[0] / 14, "BG": take(1)[0], "n_drives": len(d)}
    # clock, plays and yards of a drive: pools by outcome and start bin, then a state multiplier
    recent = d[d.season >= ref_season - 4]
    yb = np.searchsorted(YBINS, recent.ytg.to_numpy())
    cat = recent.cat.map(C).to_numpy()
    free = (recent.left > 400).to_numpy() & ~recent.lastinhalf.to_numpy() & (recent.el > 0).to_numpy()
    mean_el = np.zeros((K, len(YBINS) + 1))
    pools = {}
    for c in range(K):
        for b in range(len(YBINS) + 1):
            m = (cat == c) & (yb == b) & (free if c != C["EOH"] else True)
            if m.sum() < 40:
                m = (cat == c) & (free if c != C["EOH"] else True)
            r = recent[m]
            a = _thin(np.c_[r.el, r.plays, r.yds.clip(-30, 99), r.spp.fillna(r.spp.mean())], rng)
            pools[c, b] = a[:, :3].copy()
            mean_el[c, b] = a[:, 0].mean()
    p["pools"] = pools
    p["spp_mean"] = float(recent.spp.mean())
    use = ~recent.lastinhalf.to_numpy() & (recent.el > 0).to_numpy() & (cat != C["EOH"])
    lb = np.searchsorted(LBINS, recent.left.to_numpy())
    gg = np.where(recent.half == 1, group(recent["diff"].to_numpy()), GROUPS)
    late = ((recent.half == 1) & (recent.left <= 900)).to_numpy()
    pace = (recent.spp / p["spp_mean"]).fillna(1).to_numpy()
    MT = np.ones((GROUPS + 1, 5))                                       # last clock bin split at 15:00
    lb5 = np.where((lb == 3) & (late | ((recent.half == 0) & (recent.left <= 900)).to_numpy()), 3, np.where(lb == 3, 4, lb))
    for a in range(GROUPS + 1):
        for b in range(5):
            m = use & (gg == a) & (lb5 == b)
            num, den = recent.el.to_numpy()[m].sum(), (mean_el[cat, yb] * pace)[m].sum()
            k = 1000 * PAIR * 150
            MT[a, b] = (num + k) / (den + k) if den else 1.0
    p["MT"] = MT
    m = (d.left <= 150).to_numpy() & (d.cat == "TD").to_numpy() & ~d.lastinhalf.to_numpy()
    p["short"] = _thin(np.clip(d.el[m] / d.left[m].clip(lower=1), .02, 1).to_numpy(), rng)
    # next start: same offence chance and spot, by outcome and start bin
    nx = d.assign(nh=d.home.shift(-1), ny=d.ytg.shift(-1))[~d.lastinhalf & (d.season >= ref_season - 4)]
    same = nx.nh == nx.home
    p["psame"] = np.array([same[nx.cat == c].mean() if (nx.cat == c).any() else 0.0 for c in CATS])
    p["psame"][[C["TD"], C["FG"], C["SAFETY"], C["EOH"]]] = 0.0
    p["psame"][C["DEFTD"]] = 1.0
    late_tr = (nx.half == 1) & (nx.left <= 300) & (nx["diff"] + nx.op).between(-16, -1) & nx.cat.isin(["TD", "FG"])
    p["onside"] = float(same[late_tr].mean()) if late_tr.any() else 0.07
    nyb = np.searchsorted(YBINS, nx.ytg.to_numpy())
    ko = _thin(nx.ny[nx.cat.isin(["TD", "FG"]) & ~same].to_numpy(int), rng)
    starts = {}
    for c in range(K):
        for b in range(len(YBINS) + 1):
            m = ((nx.cat == CATS[c]) & ~same).to_numpy() & (nyb == b)
            v = nx.ny.to_numpy()[m]
            if len(v) < 40:
                v = nx.ny[(nx.cat == CATS[c]) & ~same].to_numpy()
            starts[c, b] = _thin(v.astype(int), rng) if len(v) else ko
    for c in ("TD", "FG", "DEFTD", "EOH"):
        for b in range(len(YBINS) + 1):
            starts[C[c], b] = ko
    p["starts"], p["ko"] = starts, ko
    p["conv"], p["conv4"] = conversion_tables(td)
    p["ot"] = _fit_ot(drives[drives.ot & drives.cat.notna()])
    p.update(TUNED)
    return p


OT_CAT = {"TD": 0, "FG": 1, "DEFTD": 3}      # 0 TD, 1 FG, 2 nothing, 3 defence scores


def _fit_ot(o):
    """P(TD, FG, nothing, defensive TD) from the 25: first team, then second given the first's points."""
    r = o.cat.map(OT_CAT).fillna(2).astype(int).to_numpy()
    k = o.groupby("game_id").cumcount().to_numpy()
    first = np.bincount(r[k % 2 == 0], minlength=4) + np.array([5, 2, 3, .1])
    tab = np.zeros((4, 4))
    tab[3] = first / first.sum()                                        # row 3 = the first team
    for f in range(3):
        m = np.flatnonzero((k % 2 == 1))
        m = m[(m > 0) & (r[m - 1] == f)]
        x = np.bincount(r[m], minlength=4) + 10 * tab[3]
        if f == 0:
            x[2] += x[1]                                                # a field goal cannot answer a touchdown
            x[1] = 0
        tab[f] = x / x.sum()
    return tab


def _pick(cum, u):
    return (u[:, None] > cum).sum(1)


def _flat(pools, width):
    """Pools laid end to end, so one index draws from the right pool."""
    size = np.zeros((K, len(YBINS) + 1), int)
    for k, v in pools.items():
        size[k] = len(v)
    start = np.r_[0, size.ravel().cumsum()[:-1]].reshape(size.shape)
    return np.concatenate([np.asarray(pools[k], float).reshape(-1, width) for k in np.ndindex(size.shape)]), start, size


def _draw_pool(flat, c, b, u):
    a, start, size = flat
    return a[start[c, b] + (u * size[c, b]).astype(int)]


def simulate(p, games, n, seed):
    """games: list of dicts s_home, s_away, spp_home, spp_away, neutral, season. -> dict of int arrays (G, n).

    pts (G, n, 2, 5): points by team (0 home, 1 away) and quarter, column 4 is overtime.
    """
    rng = np.random.default_rng(seed)
    G = len(games)
    N = G * n
    gi = np.repeat(np.arange(G), n)
    S = np.array([[g["s_home"], g["s_away"]] for g in games], float)
    if not np.isfinite(S).all():
        raise ValueError("NO_DATA:pregame strength missing")
    pace = np.array([[g["spp_home"], g["spp_away"]] for g in games], float) / p["spp_mean"]
    H = np.array([[0.0, 0.0] if g["neutral"] else [.5, -.5] for g in games])
    z = rng.standard_normal((N, 4))
    r = p["rho"]
    sh = np.sqrt(abs(r)) * z[:, [2]] * np.array([1.0, np.sign(r)]) + np.sqrt(1 - abs(r)) * z[:, :2]
    S = S - p["s_mean"]
    mid, gap = S.mean(1, keepdims=True), (S - S.mean(1, keepdims=True))
    s = (p["k_sum"] * mid + p["k_gap"] * gap)[gi] + p["tau"] * sh
    pace = pace[gi] * p["clock"] * np.exp(p["tau_pace"] * z[:, [3]])
    pts = np.zeros((N, 2, 5), np.int32)
    out = {k: np.zeros((N, 2), np.int32) for k in ("otd", "dtd", "fg", "drives", "plays", "yds", "to")}
    first_td = np.full(N, -1, np.int8)                                  # 0/1 offence TD by home/away, 2/3 defensive
    score = np.zeros((N, 2), np.int32)
    recv = (rng.random(N) < .5).astype(int)
    pools, starts = _flat(p["pools"], 3), _flat(p["starts"], 1)
    for half in (0, 1):
        left = np.full(N, 1800)
        off = recv.copy() if half == 0 else 1 - recv
        ytg = p["ko"][(rng.random(N) * len(p["ko"])).astype(int)]
        live = np.arange(N)
        for _ in range(60):
            if not len(live):
                break
            o, l, y = off[live], left[live], ytg[live]
            diff = score[live, o] - score[live, 1 - o]
            sv = s[live, o]
            Z = p["TY"][y] + sv[:, None] * p["TS"][y] + H[gi[live], o][:, None] * p["BH"] + p["TL"][half, l] \
                + (np.clip(diff, -28, 28))[:, None] * p["BD"]
            if half == 1:
                Z = Z + p["TG"][group(diff), l]
                Z = Z + (sv * (np.abs(diff) >= 25))[:, None] * p["BG"]
            Z -= Z.max(1, keepdims=True)
            cum = np.exp(Z).cumsum(1)
            u = rng.random((len(live), 6))
            c = _pick(cum[:, :-1], u[:, 0] * cum[:, -1])
            b = np.searchsorted(YBINS, y)
            rec = _draw_pool(pools, c, b, u[:, 1])
            lb = np.searchsorted(LBINS, l)
            lb = np.where((lb == 3) & (l > 900), 4, lb)
            mt = p["MT"][group(diff) if half == 1 else np.full(len(live), GROUPS), lb]
            el = np.maximum(3, rec[:, 0] * mt * pace[live, o])
            over = el >= l
            sh_ = p["short"][(u[:, 2] * len(p["short"])).astype(int)]
            el = np.where(over, np.where(c == C["EOH"], l, np.maximum(1, sh_ * l)), el)
            el = np.where(c == C["EOH"], l, np.minimum(np.rint(el), l)).astype(int)
            q = half * 2 + ((l - el) < 900)
            out["drives"][live, o] += 1
            out["plays"][live, o] += rec[:, 1].astype(int)
            out["yds"][live, o] += np.where(c == C["TD"], y, np.minimum(rec[:, 2], y)).astype(int)
            out["to"][live, o] += c == C["TO"]
            m = np.flatnonzero(c == C["FG"])
            pts[live[m], o[m], q[m]] += 3
            out["fg"][live[m], o[m]] += 1
            m = np.flatnonzero(c == C["SAFETY"])
            pts[live[m], 1 - o[m], q[m]] += 2
            m = np.flatnonzero((c == C["TD"]) | (c == C["DEFTD"]))
            if len(m):
                off_td = c[m] == C["TD"]
                t = np.where(off_td, o[m], 1 - o[m])
                md = np.where(off_td, diff[m], -diff[m])
                tab = np.where((q[m] == 3)[:, None], p["conv4"][np.clip(md, DIFF_LO, DIFF_HI) - DIFF_LO], p["conv"])
                v = 6 + _pick(tab.cumsum(1)[:, :-1], u[m, 3])
                pts[live[m], t, q[m]] += v
                out["otd"][live[m[off_td]], t[off_td]] += 1
                out["dtd"][live[m[~off_td]], t[~off_td]] += 1
                f = first_td[live[m]] < 0
                first_td[live[m[f]]] = t[f] + 2 * ~off_td[f]
            score[live] = pts[live].sum(2)
            left[live] = l - el
            nd = score[live, o] - score[live, 1 - o]
            keep = u[:, 4] < p["psame"][c]
            on = half == 1
            if on:
                kick = (c == C["TD"]) | (c == C["FG"])
                keep |= kick & (left[live] <= 300) & (nd < 0) & (nd >= -16) & (u[:, 4] < p["onside"])
            ny = _draw_pool(starts, c, b, u[:, 5])[:, 0].astype(int)
            ytg[live] = np.where(keep & ~(c == C["DEFTD"]), np.where((c == C["TD"]) | (c == C["FG"]), 50, 100 - np.clip(ny, 1, 99)), ny).clip(1, 99)
            off[live] = np.where(keep, o, 1 - o)
            live = live[left[live] > 0]
    tie = np.flatnonzero(score[:, 0] == score[:, 1])
    if len(tie):
        _overtime(p, tie, s, np.array([g["season"] for g in games])[gi], pts, out, first_td, rng)
    res = {k: v.reshape(G, n, 2) for k, v in out.items()}
    res["pts"], res["first_td"] = pts.reshape(G, n, 2, 5), first_td.reshape(G, n)
    return res


def ot_rule(season):
    """(first round that forces a two-point try, first round of alternating two-point plays)."""
    if season <= 2018:
        return 3, 99
    if season <= 2020:
        return 3, 5
    return 2, 3


P2 = 0.42


def _overtime(p, live, s, season, pts, out, first_td, rng):
    rules = np.array([ot_rule(y) for y in season[live]])
    lead = (rng.random(len(live)) < .5).astype(int)
    slope = p["TS"][25][[C["TD"], C["FG"], C["DOWNS"], C["DEFTD"]]]
    for rnd in range(1, 40):
        if not len(live):
            return
        got = np.zeros((len(live), 2), int)                             # this round, by order of possession
        done = np.zeros(len(live), bool)
        alt = rnd >= rules[:, 1]
        prev = np.full(len(live), 3)
        for k in (0, 1):
            t = lead if k == 0 else 1 - lead
            act = ~done
            w = p["ot"][prev] * np.exp(np.clip(s[live, t], -2, 2)[:, None] * slope)
            cum = w.cumsum(1)
            r = _pick(cum[:, :-1], rng.random(len(live)) * cum[:, -1])
            u = rng.random(len(live))
            two = act & alt
            got[two, k] = 2 * (u[two] < P2)
            reg = act & ~alt
            fg, td, df = reg & (r == 1), reg & (r == 0), reg & (r == 3)
            got[fg, k] = 3
            need = got[:, 0] - 6                                        # second team: what a conversion must add
            go2 = (rnd >= rules[:, 0]) | ((k == 1) & (need == 2))
            conv = np.where(go2, 2 * (u < P2), u < .965)
            if k == 1:
                conv = np.where(need < 0, 0, conv)                      # already won, no try
            got[td, k] = (6 + conv)[td]
            np.add.at(out["fg"], (live[fg], t[fg]), 1)
            np.add.at(out["otd"], (live[td], t[td]), 1)
            df &= (k == 0) | (got[:, 0] == 0)                           # a lead already ends it on the turnover
            np.add.at(out["dtd"], (live[df], 1 - t[df]), 1)
            pts[live[df], 1 - t[df], 4] += 6
            for m, off_ in ((td, True), (df, False)):
                f = np.flatnonzero(m & (first_td[live] < 0))
                first_td[live[f]] = (t[f] if off_ else 1 - t[f]) + (0 if off_ else 2)
            done |= df
            prev = np.where(two, 3, np.minimum(r, 2))
        pts[live, lead, 4] += got[:, 0]
        pts[live, 1 - lead, 4] += got[:, 1]
        tot = pts[live].sum(2)
        go = tot[:, 0] == tot[:, 1]
        live, rules, lead = live[go], rules[go], 1 - lead[go]
    if len(live):                                                       # 39 level rounds: settle by coin
        pts[live, (rng.random(len(live)) < .5).astype(int), 4] += 2


PERIODS = {"1Q": [0], "2Q": [1], "3Q": [2], "4Q": [3], "1H": [0, 1], "2H": [2, 3, 4], "REG": [0, 1, 2, 3],
           "FG": [0, 1, 2, 3, 4]}


def to_joint(res, g, *, event_id, seed, asof_utc, inputs_sha256):
    """One simulated game as the repo's JointDraws: points by period, touchdowns, field goals, drives."""
    n = res["pts"].shape[1]
    j = JointDraws(sport="CFB", event_id=event_id, n=n, seed=seed, model_version=VERSION, asof_utc=asof_utc,
                   inputs_sha256=inputs_sha256)
    for t, team in enumerate(("HOME", "AWAY")):
        for per, qs in PERIODS.items():
            j.add(team, "POINTS", res["pts"][g][:, t, qs].sum(1), per)
        j.add(team, "TDS", res["otd"][g][:, t] + res["dtd"][g][:, t])
        j.add(team, "OFF_TDS", res["otd"][g][:, t])
        j.add(team, "FG_MADE", res["fg"][g][:, t])
        j.add(team, "DRIVES", res["drives"][g][:, t])
        j.add(team, "FIRST_TD", (res["first_td"][g] % 2 == t) & (res["first_td"][g] >= 0))
    return j
