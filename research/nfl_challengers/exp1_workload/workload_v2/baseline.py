"""Faithful replica of the INCUMBENT workload estimator (the object
the Dec 7 audit measured), used as the paired benchmark. It rebuilds,
from the same chain data:

  * rate(): each player's share of TEAM volume in the stat = role-
    gated recency-weighted mean of his per-game share over his last
    8 CURRENT-SEASON games on the target team (weights w =
    0.88^weeks_ago x R x Q, R from the incumbent similarity table
    against the player's own-position role class, Q = 0.5 for
    Questionable/Doubtful game entries) — player_model.py:590-625 +
    roles.py:438-470. The allocation universe is every player with
    volume in the stat (the incumbent's carries table included QB
    and WR carries — see the audit's recorded share ledger);
  * the over-claim proportional rescale (shares divided by their sum
    when it exceeds 1.0) — player_model.py:616-624;
  * Dirichlet-multinomial allocation with DIRICHLET_KAPPA = 60 over
    int(round(team total)), the team total held CONSTANT — the
    audit's D3/D4/D5 construction, verbatim in structure.

Fidelity check: on the DAL@SEA fixture inputs this replica must
reproduce the audit's measured incumbent distributions (Charbonnet
10.70 / SD 3.25, Wilson 11.60 / SD 3.30, P(Wilson > Charbonnet)
0.526, team carries SD ~0.01, raw share sum 1.4787). project.py
runs that check and reports the deltas honestly.
"""
from __future__ import annotations

import numpy as np

from .inputs import qb_pi, role_state_of, skill_pi

DIRICHLET_KAPPA = 60.0
RECENCY_BASE = 0.88
ROLE_SIM = {"same": 1.00, "similar": 0.60, "different": 0.10,
            "cameo_different": 0.00}
Q_DESIGNATION = 0.5
GROUP_OF = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}


def _similarity(target_state, game_class):
    if game_class == "inactive":
        return ROLE_SIM["different"]
    target_class = {"starter": "starter", "uncertain": "rotational",
                    "backup": "backup", "deep": "backup",
                    "unknown": "rotational"}.get(target_state,
                                                 "rotational")
    if game_class == target_class:
        return ROLE_SIM["same"]
    if game_class == "cameo":
        return ROLE_SIM["cameo_different"] if target_class == "starter" \
            else ROLE_SIM["same"]
    order = ["backup", "rotational", "starter"]
    if game_class not in order:
        return ROLE_SIM["different"]
    return ROLE_SIM["similar"] if abs(
        order.index(game_class) - order.index(target_class)) == 1 \
        else ROLE_SIM["different"]


def incumbent_shares(data, season, week, team, stat, universe=None):
    """{pid: share} under the incumbent estimator + diagnostics.
    stat in {"carries", "targets"} (attempts go through the QB
    mixture, handled separately). universe: the player set to build
    shares over (the challenger's input universe — chart-listed or
    recently active players — the operational analog of the
    incumbent's priced universe)."""
    if universe is not None:
        pids = list(universe)
    else:
        rows = data.stats[(data.stats.season == season)
                          & (data.stats.week < week)
                          & (data.stats.team == team)]
        pids = list(dict.fromkeys(rows.player_id.tolist()))
    charts, rank_desig = {}, {}
    for grp in ("QB", "RB", "WR", "TE"):
        charts[grp] = data.depth_group(team, season, week, grp)
        rank_desig[grp] = {}
        for pid, info in charts[grp].items():
            rank_desig[grp][info["rank"]] = data.designation_of(
                pid, season, week)

    shares, diag = {}, {}
    for pid in pids:
        prows = data.by_player.get(pid, [])
        if not prows:
            continue
        pos = prows[-1].position
        grp = GROUP_OF.get(pos)
        if grp is None:
            continue
        info = charts[grp].get(pid)
        rank = info["rank"] if info else None
        slot_first = bool(info["slot_first"]) if info else False
        desig = data.designation_of(pid, season, week)
        if grp == "QB":
            pi = qb_pi(rank, desig, rank_desig[grp])
        else:
            pi = skill_pi(rank, slot_first, desig)
        if pi is None:
            pi = 0.05
        state = role_state_of(pi)
        games = [r for r in data.player_games_before(pid, season, week)
                 if r.team == team and int(r.season) == season][-8:]
        pairs = []
        for g in games:
            s, w = int(g.season), int(g.week)
            tv = data.team_stat_total.get((team, s, w, stat), 0.0)
            if tv <= 0:
                continue
            cls = data.game_role_class(pid, pos, s, w)
            r_mult = _similarity(state, cls)
            ago = data.weeks_between(team, s, w, season, week)
            q = Q_DESIGNATION if data.designation_of(pid, s, w) in (
                "Questionable", "Doubtful") else 1.0
            pairs.append((getattr(g, stat) / tv,
                          RECENCY_BASE ** ago * r_mult * q))
        if not pairs:
            shares[pid] = 0.0
        else:
            wts = np.array([w for _, w in pairs])
            vals = np.array([v for v, _ in pairs])
            shares[pid] = float(np.average(vals, weights=wts)) \
                if wts.sum() > 0 else float(np.mean(vals))
        diag[pid] = {"pi": float(pi), "n_games": len(pairs)}
    total = sum(shares.values())
    overclaim = total if total > 1.0 else None
    if total > 1.0:
        shares = {k: v / total for k, v in shares.items()}
    return shares, {"overclaim_raw_sum": overclaim,
                    "raw_sum": total, "diag": diag}


def simulate_baseline(data, season, week, team, stat, volume_mean,
                      rng, n_sims, universe=None):
    """Incumbent allocation: DM(kappa=60) over a CONSTANT total."""
    shares, info = incumbent_shares(data, season, week, team, stat,
                                    universe=universe)
    names = [pid for pid, s in shares.items() if s > 0]
    resid = max(0.0, 1.0 - sum(shares.values()))
    alpha = np.maximum(
        np.array([shares[n] for n in names] + [resid])
        * DIRICHLET_KAPPA, 1e-6)
    p_draw = rng.dirichlet(alpha, size=n_sims)
    total = int(round(volume_mean))
    counts = {}
    remaining = np.full(n_sims, float(total))
    p_rem = p_draw.copy()
    cols = []
    for j in range(len(names)):
        pj = p_rem[:, j] / np.maximum(p_rem[:, j:].sum(axis=1), 1e-12)
        draw = rng.binomial(remaining.astype(int), np.clip(pj, 0, 1))
        cols.append(draw.astype(float))
        remaining -= draw
    for j, n in enumerate(names):
        counts[n] = cols[j]
    counts["__residual__"] = remaining
    return counts, {"shares": shares, **info,
                    "team_total_constant": total}
