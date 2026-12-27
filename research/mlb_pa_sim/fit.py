"""League move tables and hazards for the plate-appearance simulator. PAPER / 0u, research only."""
from __future__ import annotations

import numpy as np

from .etl import ABSENT, NO_PA, apply_moves, pack
from .sim import CATS, FORM_CLASSES, Q, Tables, rp_x, sp_x, sub_x
from .usage import NF, Usage


def _quantiles(values, counts, q=Q):
    """Expand a discrete distribution into q equally likely entries."""
    c = np.cumsum(np.asarray(counts, float))
    edge = np.rint(c / c[-1] * q).astype(int)
    return np.repeat(np.asarray(values), np.diff(np.r_[0, edge]))


def move_tables(pa):
    """Empirical runner moves by outcome, bases and outs. Rows the feed cannot reproduce are left out."""
    after = np.array([apply_moves(c) for c in pa.move.to_numpy()])
    third = pa.outs2.to_numpy() >= 3
    ok = (pa.cls != NO_PA).to_numpy() & (pa.outs1 < 3).to_numpy() & ((after[:, 0] == pa.post_base) | third).to_numpy()
    d = pa[ok]
    move, rbi, err = (np.zeros((9, 8, 3, Q), t) for t in (np.int16, np.int8, bool))
    key = d.move.to_numpy() * 10 + np.minimum(d.rbi.to_numpy(), 4) * 2 + d.err.to_numpy()
    for c in range(9):
        for b in range(8):
            for o in range(3):
                m = ((d.cls == c) & (d.base1 == b) & (d.outs1 == o)).to_numpy()
                if not m.any():
                    raise ValueError(f"NO_MOVES_OBSERVED:{c}:{b}:{o}")
                v, n = np.unique(key[m], return_counts=True)
                x = _quantiles(v, n)
                move[c, b, o], rbi[c, b, o], err[c, b, o] = x // 10, x % 10 // 2, x % 2
    mid = np.zeros((8, 3, Q), np.int16)
    for b in range(8):
        for o in range(3):
            m = ((pa.base0 == b) & (pa.outs0 == o) & (pa.mid % 6 == ABSENT)).to_numpy()
            stay = pack(ABSENT, *[i if b >> (i - 1) & 1 else ABSENT for i in (1, 2, 3)])
            v, n = np.unique(pa.mid.to_numpy()[m], return_counts=True) if b and m.any() else ([stay], [1])
            mid[b, o] = _quantiles(v, n)
    pit = np.zeros((9, Q), np.int8)
    for c in range(9):
        v, n = np.unique(pa.npitch.to_numpy()[(pa.cls == c).to_numpy() & (pa.npitch > 0).to_numpy()].astype(int),
                         return_counts=True)
        pit[c] = _quantiles(np.minimum(v, 14), n)
    return move, rbi, err, mid, pit


def logit(x, y, ridge=1.0, iters=30):
    """Ridge logistic regression by Newton steps (no penalty on the intercept)."""
    b = np.zeros(x.shape[1])
    pen = np.full(x.shape[1], ridge)
    pen[0] = 1e-6
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(x @ b, -30, 30)))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + np.diag(pen), x.T @ (y - p) - pen * b)
        b += step
        if np.abs(step).max() < 1e-8:
            break
    return b


def usage_pass(pa, games, apps=None):
    """Walk the calendar once. Returns usual starter pitches {(game, top)} and reliever-choice situations."""
    from .usage import appearances
    apps = appearances(pa) if apps is None else apps
    by_known = {k: list(v.itertuples(index=False)) for k, v in apps.groupby("known")}
    by_game = {k: list(v.itertuples(index=False)) for k, v in apps.groupby("game_pk", sort=False)}
    u, usual, choice, last = Usage(), {}, [], -1
    pending = sorted(by_known)
    for g in games.itertuples(index=False):
        while pending and pending[0] < g.day:
            u.update(by_known[pending.pop(0)])
        rows = by_game.get(g.game_pk, [])
        for top, team in ((True, g.home_team_id), (False, g.away_team_id)):
            side = [r for r in rows if r.top == top]
            if not side:
                continue
            usual[g.game_pk, top] = u.usual_pitches(side[0].pitcher)
            ids, X = u.pool(team, g.day, side[0].pitcher)
            free = np.ones(len(ids), bool)
            for r in side[1:]:
                j = ids.index(r.pitcher) if r.pitcher in ids else 0
                choice.append((g.game_pk, int(r.cat), X, free.copy(), j))
                if j:
                    free[j] = False
    return usual, choice


def fit_choice(choice, ridge=2.0, iters=25):
    """Conditional logit for which reliever comes in, one coefficient row per situation."""
    out = np.zeros((CATS, NF))
    for c in range(CATS):
        rows = [x for x in choice if x[1] == c]
        n = max(len(x[2]) for x in rows)
        X, ok = np.zeros((len(rows), n, NF)), np.zeros((len(rows), n), bool)
        j = np.array([x[4] for x in rows])
        for i, x in enumerate(rows):
            X[i, :len(x[2])], ok[i, :len(x[2])] = x[2], x[3]
        b = np.zeros(NF)
        chosen = X[np.arange(len(rows)), j]
        for _ in range(iters):
            s = np.where(ok, X @ b, -np.inf)
            p = np.exp(s - s.max(1, keepdims=True))
            p /= p.sum(1, keepdims=True)
            mean = np.einsum("ij,ijk->ik", p, X)
            H = np.einsum("ij,ijk,ijl->kl", p, X, X) - mean.T @ mean + ridge * np.eye(NF)
            step = np.linalg.solve(H, (chosen - mean).sum(0) - ridge * b)
            b += np.clip(step, -2, 2)
            if np.abs(step).max() < 1e-7:
                break
        out[c] = b
    return out


def hazard_rows(pa, usual):
    """Decision points for removing the pitcher and for replacing the starting batter."""
    d = pa.sort_values(["game_pk", "top", "idx"]).reset_index(drop=True)
    side = d.groupby(["game_pk", "top"], sort=False)
    prev = side.shift(1)
    npit = d.npitch.fillna(4)
    cum = npit.groupby([d.game_pk, d.pitcher], sort=False).cumsum()
    faced = d.groupby(["game_pk", "pitcher"], sort=False).cumcount() + 1
    ra = d.runs + d.runs_mid
    rruns = ra.groupby([d.game_pk, d.pitcher], sort=False).cumsum()
    runs_before = (ra.groupby([d.game_pk, d.top], sort=False).cumsum() - ra)
    has = prev.pitcher.notna().to_numpy()
    k = [d.game_pk, d.top]
    p_c, p_f, p_r = (x.groupby(k, sort=False).shift(1).to_numpy() for x in (cum, faced, rruns))
    same = (prev.pitcher == d.pitcher).to_numpy()
    new = (prev.inning != d.inning).to_numpy()
    use = np.array([usual.get(x, 86.0) for x in zip(d.game_pk, d.top)])
    lead, runner = -d.bat_lead.to_numpy(), (d.base0 > 0).to_numpy()
    prev_sp = (prev.is_sp == True).to_numpy()  # noqa: E712  (object column with missing first rows)
    m = has & prev_sp
    X = sp_x(p_c[m], use[m], p_f[m], runs_before.to_numpy()[m], d.inning.to_numpy()[m], lead[m], runner[m],
             d.outs0.to_numpy()[m])
    r = has & ~prev_sp
    Y = rp_x(p_f[r], p_r[r], d.inning.to_numpy()[r], lead[r], runner[r], d.outs0.to_numpy()[r])
    q = d[d.cls != NO_PA].sort_values(["game_pk", "top", "team_pa"])
    first = q[q.team_pa < 9][["game_pk", "top", "slot", "batter", "pitcher_bats"]].rename(columns={"batter": "b0", "pitcher_bats": "pb0"})
    q = q.merge(first, on=["game_pk", "top", "slot"])
    q = q.sort_values(["game_pk", "top", "slot", "team_pa"])
    was = q.groupby(["game_pk", "top", "slot"]).batter.shift(1)
    q = q[(was == q.b0) & ~q.pb0 & (q.inning >= 2)]
    Z = sub_x(q.slot.to_numpy(), q.inning.to_numpy(), q.bat_lead.to_numpy(), ~q.is_sp.to_numpy())
    return {"sp": (X, ~same[m], new[m]), "rp": (Y, ~same[r], new[r]), "sub": (Z, (q.batter != q.b0).to_numpy())}


def day_spread(pa, p):
    """SD of a pitcher's day around his forecast (log odds), by method of moments: extra squared error of the
    game residuals beyond binomial noise, and the covariance of the two clubs for the whole-game effect."""
    cls, game = pa.cls.to_numpy(), np.unique(pa.game_pk.to_numpy(), return_inverse=True)[1]
    top, sp = pa.top.to_numpy(), pa.is_sp.to_numpy()
    out = np.zeros((3, 4))
    for j, cl in enumerate(FORM_CLASSES):
        q = p[:, cl].sum(1)
        r, v = np.isin(cls, cl) - q, q * (1 - q)
        s = lambda x, m: np.bincount(2 * game[m] + top[m], x[m], 2 * game.max() + 2)
        for i, m in enumerate((sp, ~sp)):
            R, V = s(r, m), s(v, m)
            out[i, j] = (R ** 2 - V).sum() / (V ** 2).sum()
        R, V = (s(x, np.ones(len(r), bool)).reshape(-1, 2) for x in (r, v))
        out[2, j] = (R[:, 0] * R[:, 1]).sum() / (V[:, 0] * V[:, 1]).sum()
    out = np.maximum(out, 0)
    out[:2] = np.maximum(out[:2] - out[2], 0)
    return np.sqrt(out)


RULE_UNEARNED = .025         # share of starter runs the simulator's own error rule already marks (measured on 2023)


def unearned_share(pa, er):
    """Starters' unearned share of runs charged, less what the error rule covers."""
    d = pa.loc[pa.is_sp, ["game_pk", "pitcher"]].drop_duplicates().merge(er, on=["game_pk", "pitcher"])
    return max(0.0, 1 - d.er.sum() / d.r.sum() - RULE_UNEARNED)


def fit_tables(pa, usual, er):
    h = hazard_rows(pa, usual)
    (X, a, n), (Y, b, r) = h["sp"], h["rp"]
    move, rbi, err, mid, pit = move_tables(pa)
    return Tables(move=move, rbi=rbi, err=err, mid=mid, pitches=pit,
                  sp_new=logit(X[n], a[n]), sp_mid=logit(X[~n], a[~n]), rp_new=logit(Y[r], b[r]),
                  rp_mid=logit(Y[~r], b[~r]), sub=logit(*h["sub"]), unearned=unearned_share(pa, er))
