"""Vectorised possession Monte Carlo for men's college basketball. PAPER / 0u, research only.

Every draw is a full game played possession by possession on a clock: turnovers, common and shooting
fouls, one-and-one and double bonus, rim / other two / three attempts, and-ones, offensive rebounds,
late-game fouling and clock use taken from play-by-play by time and margin, a slower and harder
possession after the other team scores, shooting that leans back toward the expected margin, and as many
overtimes as needed. Game-level random effects add what single possessions miss: shared pace, shared shooting, the edge
one team has over its rating, and shared whistle.

Rates are per matchup (offense against defense), one row per game and side (0 home, 1 away). No price or
market line is an input.
"""
from __future__ import annotations

import numpy as np

RATE_NAMES = ("tov", "rim_share", "three_share", "rim_pct", "mid_pct", "three_pct", "oreb", "dfoul", "ft_pct")
T_EDGES = np.array([5, 10, 15, 20, 30, 35, 45, 60, 90, 120, 180, 300, 600, 1200], float)   # start <= edge
M_EDGES = np.array([-16, -11, -7, -4, -3, -1, 0, 2, 3, 6, 10, 15], float)                         # margin <= edge
N_T, N_M = len(T_EDGES), len(M_EDGES) + 2                                                  # last column: 1H
FRACTION_BELOW = 45.                                                                       # table holds sec / clock
LATE = 180.                                                                                # deliberate-foul window
STATS = ("FG2M", "FG3M", "FTM", "FG2A", "FG3A", "FTA", "OREB", "DREB", "TOV", "POSS")   # POSS: regulation only


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def expit(x):
    return 1 / (1 + np.exp(-x))


def cell(clock, margin, first_half):
    """Flat index into the time x margin tables."""
    t = np.searchsorted(T_EDGES, clock, side="left")
    m = np.where(first_half, N_M - 1, np.searchsorted(M_EDGES, margin, side="left"))
    return np.minimum(t, N_T - 1) * N_M + m


def simulate(rates, tempo, const, n, seed, *, shift=None, exp_margin=None, sd_common=None, sd_edge=None):
    """rates: {name: (G, 2)}; tempo: (G,) multiplier on possession length; const: fitted constants.

    shift: optional (G, 2) logit added to every field-goal make. sd_common, sd_edge: optional (G,) sd, in
    logits, of a make shift that is the same for both teams and one that is opposite for the two (what the
    ratings do not know about this game; larger early in the season). exp_margin: optional (G,) expected home regulation margin; shooting leans
    against a team that is ahead of that path (const["chase"], logit per point). Returns {"PTS": (G, n, 2, 3) for 1H, 2H, OT; "N_OT": (G, n); STATS: (G, n, 2);
    "HALF": the same STATS at half time}.
    """
    rng = np.random.default_rng(seed)
    G = len(tempo)
    M = G * n
    gi = np.repeat(np.arange(G), n)
    u = rng.random
    R = {k: np.asarray(rates[k], np.float32).reshape(-1) for k in RATE_NAMES}      # index 2 * game + side
    lg = {k: logit(R[k]).astype(np.float32) for k in RATE_NAMES}
    sh0 = np.zeros((G, 2)) if shift is None else np.asarray(shift, float)
    s = const["sd"]
    both, edge = (np.broadcast_to(0. if x is None else x, (G,))[gi] * rng.standard_normal(M) for x in (sd_common, sd_edge))
    eps = (np.c_[both + edge, both - edge] + sh0[gi]).astype(np.float32).reshape(-1)          # index 2 * draw + side
    pace = np.exp(s["tempo"] * rng.standard_normal(M) - s["tempo"] ** 2 / 2) * np.asarray(tempo, float)[gi]
    whistle = np.exp(s["foul"] * rng.standard_normal(M) - s["foul"] ** 2 / 2).astype(np.float32)

    path = (np.zeros(G) if exp_margin is None else np.asarray(exp_margin, float)).astype(np.float32) / 2400
    q1 = np.asarray(const["dur_first"], np.float32)                 # (last possession scored, cell, quantile)
    q2 = np.asarray(const["dur_second"], np.float32)
    nq = q1.shape[2]
    tab = {k: np.asarray(const["cell"][k], np.float32) for k in const["cell"]}
    off1, off2 = const["first"], const["second"]
    lg_or = {k: float(v) for k, v in const["oreb_by_miss"].items()}
    a1 = const["and_one"]
    aft = {k: np.array([v["stop"], v["score"]], np.float32) for k, v in const["after"].items()}
    half_foul, half_tov, half_make = (np.asarray(const["half_" + x], np.float32) for x in ("foul", "tov", "make"))

    clock = np.full(M, 1200., np.float32)
    period = np.ones(M, np.int8)
    tip = rng.integers(0, 2, M).astype(np.int8)
    side = tip.copy()
    score = np.zeros((M, 2), np.int16)
    fouls = np.zeros((M, 2), np.int8)
    pts = np.zeros((M, 2, 3), np.int16)
    st = {k: np.zeros(2 * M, np.int16) for k in STATS}
    half = {k: np.zeros((M, 2), np.int16) for k in STATS}                           # copy at half time
    alive = np.arange(M)
    scored = np.zeros(M, np.int8)                                                   # last possession scored

    while len(alive):
        idx, second = alive, np.zeros(len(alive), bool)
        redo = second
        before = score[alive].sum(1)
        # ---- one possession, chance by chance ----
        while len(idx):
            k = len(idx)
            sd = side[idx]
            me, opp = 2 * idx + sd, 2 * idx + 1 - sd
            r = 2 * gi[idx] + sd
            ck, per = clock[idx], period[idx]
            c = cell(ck, score[idx, sd] - score[idx, 1 - sd], per == 1)
            j = (u(k) * nq).astype(np.int64)
            q = np.where(second, q2[c // N_M, j], q1[scored[idx], c, j])
            dur = np.where(ck <= FRACTION_BELOW, q * ck, q * np.where(ck > 60, pace[idx], 1.))
            dur = np.maximum(dur, .3)
            left = ck - dur
            clock[idx] = np.maximum(left, 0)
            live = left >= 0                                    # else the period ran out first
            if not live.all():
                idx, second, redo, sd, me, opp, r, per, c, left = (
                    x[live] for x in (idx, second, redo, sd, me, opp, r, per, c, left))
                k = len(idx)
                if not k:
                    break
            st["POSS"][me[~second & (per <= 2) & ~redo]] += 1
            hf = np.where(per == 1, 0, 1)
            fm = R["dfoul"][r] / const["mean"]["dfoul"] * whistle[idx] * half_foul[hf]
            nf = fouls[idx, 1 - sd] + 1
            late = (per > 1) & (clock[idx] <= LATE)
            common_q = np.where(nf >= 7, const["common_foul"]["bonus"], const["common_foul"]["none"]) * fm
            qn = np.maximum(common_q, np.where(late, tab["foul"][c], 0.))
            ns = u(k) < qn
            o = np.where(second, 1, 0)
            pr = scored[idx]
            pt = expit(lg["tov"][r] + tab["tov"][c] + half_tov[hf] + aft["tov"][pr] * ~second + np.array([off1["tov"], off2["tov"]])[o])
            ps = np.array([off1["trip"], off2["trip"]])[o] * fm
            x = u(k)
            award = ns & (nf >= 7)
            stop = ns & (nf < 7) & late                         # dead ball, still the offense's ball
            play = ~award & ~stop
            tov = play & (x < pt)
            trip = play & ~tov & (x < pt + ps)
            shot = play & ~tov & ~trip
            fouls[idx, 1 - sd] = np.minimum(nf - 1 + ns + trip, 100)
            pts_now = np.zeros(k, np.int16)
            again = stop.copy()                                 # possession continues
            st["TOV"][me[tov]] += 1
            miss = np.zeros(k, np.int8)                         # 1 rim, 2 mid, 3 three, 4 free throw

            # free throws from trips
            f = np.flatnonzero(award | trip)
            if len(f):
                p = R["ft_pct"][r[f]]
                one = award[f] & (nf[f] < 10)
                three_ft = trip[f] & (u(len(f)) < const["three_shot_foul"])
                m1, m2, m3 = (u((3, len(f))) < p).astype(np.int16)
                att = np.where(one, 1 + m1, np.where(three_ft, 3, 2))
                got = m1 + m2 * np.where(one, m1, 1) + m3 * three_ft
                lastmiss = np.where(three_ft, m3, np.where(one & (m1 == 0), 0, m2)) == 0
                pts_now[f] += got.astype(np.int16)
                st["FTM"][me[f]] += got.astype(np.int16)
                st["FTA"][me[f]] += att.astype(np.int16)
                miss[f[lastmiss]] = 4

            # field goals
            f = np.flatnonzero(shot)
            if len(f):
                rf, of, cf, pf, first = r[f], o[f], c[f], pr[f], ~second[f]
                p3 = expit(lg["three_share"][rf] + tab["three"][cf] + np.array([off1["three"], off2["three"]])[of])
                prim = expit(lg["rim_share"][rf] + aft["rim"][pf] * first + np.array([off1["rim"], off2["rim"]])[of])
                prim = prim * (1 - p3) / np.maximum(1 - R["three_share"][rf], .05)
                x = u(len(f))
                kind = np.where(x < p3, 3, np.where(x < p3 + prim, 1, 2)).astype(np.int8)
                lm = np.choose(kind - 1, [lg["rim_pct"][rf], lg["mid_pct"][rf], lg["three_pct"][rf]])
                adj = np.where(kind == 3, tab["make3"][cf], tab["make2"][cf])
                x, sf = idx[f], sd[f]
                gone = np.where(per[f] == 1, 1200, 2400) - np.where(per[f] > 2, 0, clock[x])
                ahead = score[x, 0] - score[x, 1] - path[gi[x]] * gone
                lean = -const["chase"] * np.clip(np.where(sf == 0, ahead, -ahead), -20, 20)
                good = u(len(f)) < expit(lm + eps[me[f]] + adj + lean + half_make[hf[f]] + aft["make"][pf] * first)
                v = np.where(kind == 3, 3, 2)
                pts_now[f] += (v * good).astype(np.int16)
                is3 = kind == 3
                st["FG3A"][me[f]] += is3
                st["FG2A"][me[f]] += ~is3
                st["FG3M"][me[f]] += is3 & good
                st["FG2M"][me[f]] += ~is3 & good
                miss[f[~good]] = kind[~good]
                pa = np.choose(kind - 1, [a1["rim"], a1["mid"], a1["three"]]) * fm[f]
                ao = f[good & (u(len(f)) < pa)]
                if len(ao):
                    fouls[idx[ao], 1 - sd[ao]] += 1
                    hit = u(len(ao)) < R["ft_pct"][r[ao]]
                    pts_now[ao] += hit
                    st["FTM"][me[ao]] += hit
                    st["FTA"][me[ao]] += 1
                    miss[ao[~hit]] = 4

            f = np.flatnonzero(miss)
            if len(f):
                add = np.array([0., lg_or["rim"], lg_or["mid"], lg_or["three"], lg_or["ft"]])[miss[f]]
                ob = u(len(f)) < expit(lg["oreb"][r[f]] + add)
                st["OREB"][me[f[ob]]] += 1
                st["DREB"][opp[f[~ob]]] += 1
                again[f[ob]] = True
            seg = np.minimum(per, 3) - 1
            pts[idx, sd, seg] += pts_now
            score[idx, sd] += pts_now
            second = second | (miss > 0)
            idx, second, redo = idx[again], second[again], stop[again]

        # ---- next possession, half or overtime ----
        scored[alive] = score[alive].sum(1) > before
        side[alive] = 1 - side[alive]
        out = alive[clock[alive] < .5]
        if len(out):
            p = period[out]
            h = out[p == 1]
            for a in STATS:
                half[a][h] = st[a].reshape(M, 2)[h]
            period[h], clock[h], side[h], fouls[h] = 2, 1200., 1 - tip[h], 0
            e = out[p > 1]
            tied = score[e, 0] == score[e, 1]
            t = e[tied]
            period[t] += 1
            clock[t] = 300.
            side[t] = rng.integers(0, 2, len(t))
            period[e[~tied]] = -period[e[~tied]]
            scored[out] = 0
            alive = alive[period[alive] > 0]
    res = {k: v.reshape(G, n, 2) for k, v in st.items()}
    res["HALF"] = {k: v.reshape(G, n, 2) for k, v in half.items()}
    res["PTS"] = pts.reshape(G, n, 2, 3)
    res["N_OT"] = (-period.astype(np.int16) - 2).reshape(G, n)
    return res
