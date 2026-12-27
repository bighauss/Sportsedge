"""Vectorised MLB plate-appearance Monte Carlo. PAPER / 0u, research only.

Every lane is one simulated game. Each step plays one plate appearance in every live lane: pitching change,
runner events before the last pitch, pinch hitter, outcome, runner moves. Score, periods, starter lines and
batter lines come from the same lanes, so they reconcile exactly. No price or market line enters here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib

import numpy as np

from .etl import AO, BB, D2, GO, HBP, HR, K, S1, T3
from sportsedge.sim.draws import JointDraws

Q = 4096                      # quantile resolution of the empirical move tables
SUB = 9                       # batter row of the generic pinch hitter
CATS = 5                      # reliever-entry situations
MAX_INNING = 40
MODEL_VERSION = "mlb_pa_sim_v1"
HITS = (S1, D2, T3, HR)
FORM_CLASSES = ([K], [BB], [S1, D2, T3], [HR])
FORM_RATE = np.array([.225, .083, .19, .031], np.float32)
_BASES = np.array([0, 0, 0, 1, 2, 3, 4, 0, 0])


class SimulationDidNotFinish(RuntimeError):
    pass


@dataclass(frozen=True)
class GameInput:
    """p: (2 batting sides, 10 batters, 3 + relievers, 9) outcome probabilities. Side 0 is away.

    Batter rows 0-8 are the starting order, row 9 is a generic substitute. Pitcher columns 0-2 are the
    opposing starter first / second / third-or-later time through, the rest are the opposing relievers.
    rel_w: (2 fielding sides, relievers, CATS) entry weights. sp_pitches: usual pitch count per fielding side.
    """
    event_id: str
    asof_utc: str
    p: np.ndarray
    rel_w: np.ndarray
    sp_pitches: np.ndarray
    lineup: tuple                    # ((9 away ids), (9 home ids))
    starters: tuple                  # (away starter id, home starter id)
    auto_runner: bool = True
    reg_innings: int = 9

    def check(self):
        p, w = np.asarray(self.p, float), np.asarray(self.rel_w, float)
        if p.ndim != 4 or p.shape[:2] != (2, 10) or p.shape[3] != 9 or p.shape[2] < 4:
            raise ValueError("INVALID_PA_TABLE")
        if not np.isfinite(p).all() or (p < 0).any() or np.abs(p.sum(-1) - 1).max() > 1e-6:
            raise ValueError("INVALID_PA_PROBABILITIES")
        if w.shape != (2, p.shape[2] - 3, CATS) or not np.isfinite(w).all() or (w < 0).any() or (w.sum(1) <= 0).any():
            raise ValueError("INVALID_RELIEVER_WEIGHTS")
        if any(len(set(x)) != 9 for x in self.lineup) or len(self.lineup) != 2 or len(self.starters) != 2:
            raise ValueError("NINE_DISTINCT_BATTERS_PER_SIDE_REQUIRED")
        if set(self.lineup[0]) & set(self.lineup[1]) or self.starters[0] == self.starters[1]:
            raise ValueError("PLAYER_ON_BOTH_TEAMS")
        if self.reg_innings not in (7, 9):
            raise ValueError("INVALID_REGULATION_LENGTH")
        return self

    def sha256(self):
        h = hashlib.sha256(repr((self.event_id, self.asof_utc, self.lineup, self.starters, self.auto_runner,
                                 self.reg_innings)).encode())
        for a in (self.p, self.rel_w, self.sp_pitches):
            h.update(np.ascontiguousarray(a, "<f8").tobytes())
        return h.hexdigest()


@dataclass(frozen=True)
class Tables:
    """League move tables and hazards, fitted on seasons before the one simulated (see fit.py)."""
    move: np.ndarray        # (9 classes, 8 bases, 3 outs, Q) packed move codes
    rbi: np.ndarray         # same shape
    err: np.ndarray         # same shape, True when the batter reached on an error
    mid: np.ndarray         # (8, 3, Q) packed moves before the last pitch
    pitches: np.ndarray     # (9, Q)
    sp_new: np.ndarray      # starter removal, first batter of a half inning
    sp_mid: np.ndarray      # starter removal, during a half inning
    rp_new: np.ndarray
    rp_mid: np.ndarray
    sub: np.ndarray         # pinch hitter hazard
    form: np.ndarray = field(default_factory=lambda: np.zeros((3, 4)))
    unearned: float = 0.0   # chance that a run on a play is unearned for a reason the PA classes do not show
    # form: day-to-day spread (log odds): rows starter, bullpen, whole game; columns K, walk, hit in play, home run.

    def sha256(self):
        h = hashlib.sha256()
        for k in ("move", "rbi", "err", "mid", "pitches", "sp_new", "sp_mid", "rp_new", "rp_mid", "sub", "form"):
            h.update(np.ascontiguousarray(getattr(self, k)).tobytes())
        h.update(repr(float(self.unearned)).encode())
        return h.hexdigest()


def sp_x(pitches, usual, bf, runs, inning, lead, runners, outs):
    """Starter removal features. lead: fielding side's lead."""
    p = np.asarray(pitches, float)
    r = p - usual
    one = np.ones_like(p)
    al = np.abs(lead)
    return np.stack([one, p / 10, np.maximum(p - 70, 0) / 10, np.maximum(p - 85, 0) / 10, np.maximum(p - 95, 0) / 10,
                     r / 10, np.maximum(r, 0) / 10, bf / 9, (bf >= 18) * 1., (bf >= 27) * 1., np.minimum(runs, 10) / 3.,
                     np.maximum(runs - 4, 0) / 3., (inning >= 6) * 1., (inning >= 7) * 1., (inning >= 8) * 1.,
                     (inning >= 9) * 1., (al >= 5) * 1., ((lead > 0) & (lead <= 3) & (inning >= 6)) * 1.,
                     runners * 1., (runners * 1.) * (inning >= 6), outs * 1., (bf < 9) * 1.], axis=-1)


def rp_x(bf, runs, inning, lead, runners, outs):
    al = np.abs(lead)
    one = np.ones(np.shape(bf), float)
    return np.stack([one, np.minimum(bf, 15) / 3., (bf >= 4) * 1., (bf >= 7) * 1., np.minimum(runs, 6) * 1.,
                     (inning >= 7) * 1., (inning >= 8) * 1., (inning >= 9) * 1., (al >= 5) * 1.,
                     ((lead > 0) & (lead <= 3)) * 1., ((lead > 0) & (lead <= 3) & (inning >= 9)) * 1.,
                     runners * 1., outs * 1., (inning >= 10) * 1.], axis=-1)


def sub_x(slot, inning, lead, reliever):
    """Pinch hitter for the starting batter in this slot. lead: batting side's lead."""
    al = np.abs(lead)
    one = np.ones(np.shape(slot), float)
    return np.stack([one, slot / 8., (slot >= 6) * 1., (inning >= 5) * 1., (inning >= 6) * 1., (inning >= 7) * 1.,
                     (inning >= 8) * 1., (inning >= 9) * 1., reliever * 1., (al >= 6) * 1., (al >= 6) * (inning >= 7),
                     ((lead < 0) & (lead >= -3) & (inning >= 7)) * 1., (inning >= 7) * slot / 8.], axis=-1)


def entry_cat(inning, lead):
    """Situation in which a reliever enters. lead: fielding side's lead."""
    lead = np.asarray(lead)
    c = np.where((lead > 0) & (lead <= 3), 1, np.where((lead <= 0) & (lead >= -2), 2, 3))
    c = np.where(np.asarray(inning) <= 6, 0, c)
    return np.where((np.asarray(inning) >= 9) & (c == 1), 4, c)


def _hit(x, beta, u):
    return u < 1 / (1 + np.exp(-(x @ beta)))


def simulate(games, tables, *, n, seed):
    """Play each GameInput n times. Results do not depend on which games share a batch."""
    games = [g.check() for g in games]
    if type(n) is not int or n < 1 or type(seed) is not int:
        raise ValueError("INVALID_SIM_CONTROL")
    G, N = len(games), len(games) * n
    R = max(g.p.shape[2] - 3 for g in games)
    # tables padded to a common number of relievers
    P = np.zeros((G, 2, 10, 3 + R, 9), np.float32)
    W = np.zeros((G, 2, R, CATS), np.float32)
    for i, g in enumerate(games):
        k = g.p.shape[2]
        P[i, :, :, :k] = g.p
        P[i, :, :, k:] = P[i, :, :, k - 1:k]
        W[i, :, :k - 3] = g.rel_w
    usual = np.array([g.sp_pitches for g in games], float)
    auto = np.array([g.auto_runner for g in games])
    regl = np.array([g.reg_innings for g in games])
    rngs = [np.random.Generator(np.random.PCG64(np.random.SeedSequence(
        [seed & 0xFFFFFFFF, int(hashlib.sha256(str(g.event_id).encode()).hexdigest()[:8], 16)]))) for g in games]
    gi = np.repeat(np.arange(G), n)
    z = lambda *s, t=np.int16: np.zeros((N,) + s, t)
    inning, outs, half = np.ones(N, np.int16), z(), z()             # half 0: away bats
    fresh = np.ones(N, bool)
    on = np.full((N, 3), -1, np.int8)                               # batter row (0-9) on each base
    slot_on = z(3, t=np.int8)
    spr, une = z(3, t=bool), z(3, t=bool)                           # charged to the starter; unearned
    phantom = z()
    score, pos = z(2), z(2, t=np.int8)
    gone = z(2, 9, t=bool)                                          # starting batter replaced
    sp_in = np.ones((N, 2), bool)
    npit, bf = z(2), z(2)
    rel, rbf, rrun = z(2), z(2), z(2)
    used = z(2, R, t=bool)
    bat = {k: z(2, 10) for k in ("HITS", "TOTAL_BASES", "HOME_RUNS", "RBI", "RUNS", "WALKS", "PA", "K")}
    sp = {k: z(2) for k in ("PITCHER_K", "PITCHER_OUTS", "PITCHER_HITS", "PITCHER_ER", "PITCHER_BB")}
    per = {k: z(2) for k in ("1IN", "F5", "REG")}
    limit = {"1IN": np.ones(N, int), "F5": np.full(N, 5), "REG": regl[gi]}
    # multipliers per lane: [fielding side, starter / bullpen, outcome]; a whole-game effect hits both sides
    e = np.concatenate([r.standard_normal((n, 5, 4), dtype=np.float32) for r in rngs]).astype(np.float32)
    sd = tables.form.astype(np.float32)
    e = e[:, :4].reshape(N, 2, 2, 4) * sd[:2] + (e[:, 4] * sd[2])[:, None, None]
    e -= (sd[:2, None].swapaxes(0, 1) ** 2 + sd[2] ** 2) / 2 * (1 - 2 * FORM_RATE)      # keeps the mean rate
    tilt = np.ones((N, 2, 2, 9), np.float32)
    for j, cl in enumerate(FORM_CLASSES):
        tilt[..., cl] = np.exp(e[..., j])[..., None]
    live = np.arange(N)
    U = np.zeros((8, N), np.float32)

    def move_runners(L, code, batter, bslot, off, allowed):
        """Apply packed moves in lanes L. Returns runs and outs. allowed: most runs that count."""
        d = [code % 6, code // 6 % 6, code // 36 % 6, code // 216 % 6]
        new_on = np.full((len(L), 3), -1, np.int8)
        new_slot = np.zeros((len(L), 3), np.int8)
        new_spr, new_une = np.zeros((len(L), 3), bool), np.zeros((len(L), 3), bool)
        runs, o = np.zeros(len(L), np.int16), np.zeros(len(L), np.int16)
        deff = 1 - off
        for b in (3, 2, 1, 0):
            db = d[b]
            if b:
                who, sl, cs, un = on[L, b - 1], slot_on[L, b - 1], spr[L, b - 1], une[L, b - 1]
            else:
                who, sl, cs, un = batter, bslot, sp_in[L, deff], reached_err
            o += db == 0
            m = np.nonzero((db >= 1) & (db <= 3))[0]
            if len(m):
                q = db[m] - 1
                new_on[m, q], new_slot[m, q], new_spr[m, q], new_une[m, q] = who[m], sl[m], cs[m], un[m]
            m = np.nonzero((db == 4) & (runs < allowed))[0]
            if len(m):
                runs[m] += 1
                LL = L[m]
                bat["RUNS"][LL, off[m], who[m]] += 1
                earned = cs[m] & ~un[m] & (phantom[LL] < 3) & (U[7, LL] >= tables.unearned)
                sp["PITCHER_ER"][LL, deff[m]] += earned
        on[L], slot_on[L], spr[L], une[L] = new_on, new_slot, new_spr, new_une
        return runs, o

    def book(L, off, runs, o):
        score[L, off] += runs
        for k, lim in limit.items():
            m = inning[L] <= lim[L]
            per[k][L[m], off[m]] += runs[m]
        outs[L] += o
        phantom[L] += o
        s = sp_in[L, 1 - off]
        sp["PITCHER_OUTS"][L, 1 - off] += np.where(s, o, 0)
        rrun[L, 1 - off] += np.where(s, 0, runs)

    while len(live):
        L = live
        for g in np.unique(gi[L]):
            U[:, g * n:(g + 1) * n] = rngs[g].random((8, n), dtype=np.float32)
        u = U[:, L]
        off = half[L].astype(int)
        deff = 1 - off
        inn = inning[L]
        # 1. half-inning start, automatic runner
        m = np.nonzero(fresh[L] & (inn > regl[gi[L]]) & auto[gi[L]])[0]
        if len(m):
            LL, s = L[m], (pos[L[m], off[m]] + 8) % 9
            on[LL, 1] = np.where(gone[LL, off[m], s], SUB, s)
            slot_on[LL, 1], spr[LL, 1], une[LL, 1] = s, False, True
        # 2. pitching change
        lead = score[L, deff] - score[L, off]
        runners = (on[L] >= 0).any(1)
        isp, new = sp_in[L, deff], fresh[L]
        change = np.zeros(len(L), bool)
        for flag, b_new, b_mid in ((True, tables.sp_new, tables.sp_mid), (False, tables.rp_new, tables.rp_mid)):
            faced = bf if flag else rbf
            m = np.nonzero((isp == flag) & (faced[L, deff] > 0))[0]
            if not len(m):
                continue
            LL, dd = L[m], deff[m]
            if flag:
                x = sp_x(npit[LL, dd], usual[gi[LL], dd], bf[LL, dd], score[LL, off[m]], inn[m], lead[m],
                         runners[m], outs[LL])
            else:
                x = rp_x(rbf[LL, dd], rrun[LL, dd], inn[m], lead[m], runners[m], outs[LL])
            change[m] = np.where(new[m], _hit(x, b_new, u[0, m]), _hit(x, b_mid, u[0, m]))
        m = np.nonzero(change)[0]
        if len(m):
            LL, dd = L[m], deff[m]
            w = W[gi[LL], dd, :, entry_cat(inn[m], lead[m])] * ~used[LL, dd]
            tot = w.sum(1)
            empty = tot <= 0
            if empty.any():                       # everyone used: anyone may go again
                w[empty] = W[gi[LL[empty]], dd[empty], :, 0]
                tot = w.sum(1)
            pick = np.minimum((u[1, m][:, None] * tot[:, None] >= np.cumsum(w, 1)).sum(1), R - 1)
            sp_in[LL, dd] = False
            rel[LL, dd], used[LL, dd, pick] = pick, True
            rbf[LL, dd] = rrun[LL, dd] = 0
        fresh[L] = False
        # 3. steals, wild pitches, pickoffs before the last pitch
        mask = ((on[L] >= 0) * np.array([1, 2, 4])).sum(1)
        m = np.nonzero(mask)[0]
        done = np.zeros(len(L), bool)
        if len(m):
            LL = L[m]
            code = tables.mid[mask[m], outs[LL], (u[2, m] * Q).astype(int)].astype(int)
            stay = 5 + 6 * np.where(mask[m] & 1, 1, 5) + 36 * np.where(mask[m] & 2, 2, 5) + 216 * np.where(mask[m] & 4, 3, 5)
            k = np.nonzero(code != stay)[0]
            if len(k):
                LL, mm = LL[k], m[k]
                reached_err = np.zeros(len(LL), bool)
                late = (half[LL] == 1) & (inning[LL] >= regl[gi[LL]])
                allow = np.where(late, score[LL, 0] - score[LL, 1] + 1, 9)
                runs, o = move_runners(LL, code[k], np.full(len(LL), -1), np.zeros(len(LL), np.int8), off[mm], allow)
                book(LL, off[mm], runs, o)
                done[mm] = (outs[LL] >= 3) | (late & (score[LL, 1] > score[LL, 0]))
        # 4. plate appearance
        m = np.nonzero(~done)[0]
        LL, oo, dd = L[m], off[m], deff[m]
        s = pos[LL, oo].astype(int)
        starter_bats = ~gone[LL, oo, s]
        k = np.nonzero(starter_bats & (inn[m] >= 2) & (bat["PA"][LL, oo, s] > 0))[0]
        if len(k):
            q = _hit(sub_x(s[k], inn[m[k]], score[LL[k], oo[k]] - score[LL[k], dd[k]], ~sp_in[LL[k], dd[k]]),
                     tables.sub, u[3, m[k]])
            gone[LL[k[q]], oo[k[q]], s[k[q]]] = True
            starter_bats[k[q]] = False
        b = np.where(starter_bats, s, SUB)
        isp = sp_in[LL, dd]
        col = np.where(isp, np.minimum(bf[LL, dd] // 9, 2), 3 + rel[LL, dd])
        q = np.cumsum(P[gi[LL], oo, b, col] * tilt[LL, dd, 1 - isp], 1)
        c = np.minimum((u[4, m][:, None] * q[:, -1:] >= q).sum(1), 8)
        base = ((on[LL] >= 0) * np.array([1, 2, 4])).sum(1)
        t = (c, base, outs[LL], (u[5, m] * Q).astype(int))
        code, rbi, reached_err = tables.move[t].astype(int), tables.rbi[t], tables.err[t]
        late = (half[LL] == 1) & (inning[LL] >= regl[gi[LL]])
        allow = np.where(late & (c != HR), score[LL, 0] - score[LL, 1] + 1, 9)
        runs, o = move_runners(LL, code, b.astype(np.int8), s.astype(np.int8), oo, allow)
        for name, v in (("HITS", (c >= S1) & (c <= HR)), ("TOTAL_BASES", _BASES[c]), ("HOME_RUNS", c == HR),
                        ("RBI", np.minimum(rbi, runs)), ("WALKS", c == BB), ("PA", 1), ("K", c == K)):
            bat[name][LL, oo, b] += v
        for name, v in (("PITCHER_K", c == K), ("PITCHER_HITS", (c >= S1) & (c <= HR)), ("PITCHER_BB", c == BB)):
            sp[name][LL, dd] += isp & v
        npit[LL, dd] += np.where(isp, tables.pitches[c, (u[6, m] * Q).astype(int)], 0)
        bf[LL, dd] += isp
        rbf[LL, dd] += ~isp
        phantom[LL] += reached_err
        pos[LL, oo] = (s + 1) % 9
        book(LL, oo, runs, o)
        # 5. ends
        reg = regl[gi[L]]
        lead_home = score[L, 1] - score[L, 0]
        walk = (off == 1) & (inn >= reg) & (lead_home > 0)
        third = outs[L] >= 3
        over = walk | (third & (inn >= reg) & np.where(off == 0, lead_home > 0, lead_home != 0))
        flip = L[third & ~over]
        half[flip] ^= 1
        inning[flip] += half[flip] == 0
        outs[flip] = phantom[flip] = 0
        on[flip] = -1
        fresh[flip] = True
        live = L[~over]
        if len(live) and inning[live].max() > MAX_INNING:
            raise SimulationDidNotFinish("INNING_CAP")
    shape = lambda a: a.reshape((G, n) + a.shape[1:])
    return {"score": shape(score), "innings": shape(inning), "bat": {k: shape(v) for k, v in bat.items()},
            "sp": {k: shape(v) for k, v in sp.items()}, "per": {k: shape(v) for k, v in per.items()}, "n": n,
            "seed": seed}


PLAYER_STATS = ("HITS", "TOTAL_BASES", "HOME_RUNS", "RBI", "RUNS", "WALKS")


def joint_draws(game, raw, i, tables):
    """JointDraws for game i of a simulate() result; raises unless players reconcile to the team totals."""
    d = JointDraws(sport="MLB", event_id=game.event_id, n=raw["n"], seed=raw["seed"], model_version=MODEL_VERSION,
                   asof_utc=game.asof_utc,
                   inputs_sha256=hashlib.sha256((game.sha256() + tables.sha256()).encode()).hexdigest())
    for s, team in enumerate(("AWAY", "HOME")):
        d.add(team, "POINTS", raw["score"][i][:, s])
        for period, v in raw["per"].items():
            d.add(team, "POINTS", v[i][:, s], period)
        for stat in PLAYER_STATS:
            v = raw["bat"][stat][i][:, s]
            for b in range(9):
                d.add(game.lineup[s][b], stat, v[:, b])
            d.add(team + "_SUBS", stat, v[:, SUB])
            if stat != "RUNS":
                d.add(team, stat, v.sum(1))
        ids = tuple(game.lineup[s]) + (team + "_SUBS",)
        d.reconcile((team, "POINTS"), [(x, "RUNS") for x in ids])
        d.reconcile((team, "HITS"), [(x, "HITS") for x in ids])
        for stat, v in raw["sp"].items():
            d.add(game.starters[s], stat, v[i][:, s])
    return d
