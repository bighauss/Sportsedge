"""Research extension (does NOT modify models/pga/tournament_sim.py).

Why an extension: the frozen simulator draws continuous scores and ranks ties by player_id, so
it cannot represent (a) integer-stroke ties, (b) DraftKings dead-heat reduction on Top-N,
(c) playoff settlement of a tied 72-hole lead, or (d) 72-hole head-to-head matchups with a push.
This module keeps the frozen sim's skill model exactly (score = par - sum(SG) + N(0, round_sd)
per round, optional shared round effect) and only adds integer rounding and settlement rules.
Output is UNCALIBRATED, PAPER / 0u / NON_COUNTED.
"""
import math
import numpy as np

SG_KEYS = ("sg_ott", "sg_app", "sg_arg", "sg_putt")


def simulate_scores(players, n, seed, rounds=4, par=72, common_sd=0.0, sg_scale=1.0,
                    sd_scale=1.0):
    for p in players:
        for k in SG_KEYS + ("round_sd",):
            v = p.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError("MISSING_OR_INVALID_" + k.upper())
        if p["round_sd"] <= 0:
            raise ValueError("INVALID_VARIANCE")
    if len({p["player_id"] for p in players}) != len(players):
        raise ValueError("DUPLICATE_PLAYER")
    rng = np.random.default_rng(seed)
    mu = np.array([par - sg_scale * sum(p[k] for k in SG_KEYS) for p in players])
    sd = np.array([p["round_sd"] * sd_scale for p in players])
    tot = np.zeros((n, len(players)), dtype=np.int32)
    for _ in range(rounds):
        common = rng.normal(0, common_sd, size=(n, 1)) if common_sd > 0 else 0.0
        tot += np.rint(mu + common + rng.normal(0, 1, size=(n, len(players))) * sd).astype(np.int32)
    return tot, rng


def settle(tot, rng, tops=(5, 10)):
    """Per-sim settlement shares. Outright: tied leaders go to a playoff won uniformly at random
    (equal-skill playoff assumption). Top-N: DraftKings dead-heat, share = slots left / tied."""
    n, m = tot.shape
    best = tot.min(axis=1, keepdims=True)
    lead = tot == best
    nlead = lead.sum(axis=1)
    u = rng.random((n, m)) * lead
    winner = np.argmax(np.where(lead, u + 1.0, 0.0), axis=1)
    win = np.zeros((n, m))
    win[np.arange(n), winner] = 1.0
    better = (tot[:, None, :] < tot[:, :, None]).sum(axis=2)   # strictly better than player j
    same = (tot[:, None, :] == tot[:, :, None]).sum(axis=2)    # includes self
    out = {"win": win, "lead_tie": lead & (nlead[:, None] > 1)}
    for N in tops:
        slots = np.clip(N - better, 0, None)
        out["top%d" % N] = np.minimum(slots, same) / same
    return out


def summarize(players, tot, shares):
    n = tot.shape[0]
    res = {}
    for j, p in enumerate(players):
        r = {}
        for key in ("win", "top5", "top10"):
            x = shares[key][:, j]
            mean = float(x.mean())
            se = float(x.std(ddof=1) / math.sqrt(n))
            r[key] = {"p": mean, "mc_se": se,
                      "p_full_win_noDH": float((x == 1).mean()) if key != "win" else mean}
        r["p_lead_tie_after72"] = float(shares["lead_tie"][:, j].mean())
        r["mean_total"] = float(tot[:, j].mean())
        res[p["player_id"]] = r
    return res


def matchup(tot, i, j):
    """72-hole head-to-head. Returns P(i wins), P(tie), P(j wins), with MC SE."""
    a, b = tot[:, i], tot[:, j]
    n = len(a)
    out = {}
    for k, m in (("i", a < b), ("tie", a == b), ("j", a > b)):
        p = float(m.mean())
        out[k] = {"p": p, "mc_se": math.sqrt(p * (1 - p) / n)}
    return out
