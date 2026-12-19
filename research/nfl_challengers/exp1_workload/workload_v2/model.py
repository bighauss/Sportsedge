"""The challenger simulator.

Per team-game and position group, one joint simulation:

  1. Team volume is a DRAW, not a constant: negative-binomial around
     the input mean with fitted dispersion phi, with the mean shifted
     per sim by the fitted game-script coefficient x the sim's own
     margin draw (margin draws are an input — the team layer's in
     production, the closing-spread distribution in validation).
  2. A role STATE is drawn per sim from fitted P(state | the top
     player's pre-game designation bucket): {lead, committee, out}.
  3. Shares come from a Dirichlet posterior: fitted state x rank
     prior + the player's CONTEMPORANEOUS window counts for that
     state (base window for lead/committee; spot-start window for
     out). Concentration is capped at the fitted A_cap so genuine
     week-to-week share volatility is not averaged away.
  4. Allocation is multinomial over the sim's team volume with an
     explicit residual category: player volumes + residual == team
     volume in EVERY sim (exact conservation).
  5. Over-claim HALT: if the state-matched empirical window shares
     of the listed players sum above the fitted tolerance, the run
     raises OverclaimHalt instead of silently rescaling (the
     incumbent's D3 failure). The Dirichlet prior structure makes
     the posterior itself coherent; the halt guards the INPUTS.

QB attempts port the incumbent's starter/backup mixture pattern with
two repairs: the starter is drawn per sim from the pi vector, and
attempts conserve exactly (starter share ~ fitted Beta of team
attempts; the remainder is split across backups by fitted cameo
lambdas instead of being drawn independently).
"""
from __future__ import annotations

import numpy as np

OVERCLAIM_TOL = 1.05


class OverclaimHalt(RuntimeError):
    def __init__(self, team, group, state, total, detail):
        super().__init__(
            f"OVERCLAIM HALT {team} {group} state={state}: "
            f"state-matched empirical shares sum to {total:.3f} "
            f"(> {OVERCLAIM_TOL}); refusing to rescale silently. "
            f"Detail: {detail}")
        self.total = total


def _negbin_draws(rng, means, phi):
    """NB with var = phi * mean, per-sim means (gamma-Poisson)."""
    means = np.maximum(means, 0.01)
    if phi <= 1.001:
        return rng.poisson(means).astype(float)
    shape = means / (phi - 1.0)
    lam = rng.gamma(shape, phi - 1.0)
    return rng.poisson(lam).astype(float)


def _multinomial_rows(rng, totals, probs):
    """Sequential-binomial multinomial; totals int array (n,),
    probs (n, k) rows summing to 1. Returns (n, k) counts."""
    n, k = probs.shape
    counts = np.zeros((n, k))
    remaining = totals.astype(float).copy()
    p_rem = probs.copy()
    for j in range(k - 1):
        denom = np.maximum(p_rem[:, j:].sum(axis=1), 1e-12)
        pj = np.clip(p_rem[:, j] / denom, 0, 1)
        draw = rng.binomial(remaining.astype(int), pj)
        counts[:, j] = draw
        remaining -= draw
    counts[:, k - 1] = remaining
    return counts


def _state_shares(ti, params_g, state):
    """Posterior share vector for one role state + diagnostics.

    Each player's posterior MEAN share blends the fitted state x
    rank prior with his state-matched window share, weighted by
    window exposure; the whole vector then takes the fitted
    concentration A_cap (the measured week-to-week share volatility)
    as its Dirichlet total. Returns (players, alpha, emp_sum) with
    alpha ordered as players + [residual]."""
    prior = params_g["priors"].get(state) or params_g["priors"]["any"]
    mean_vec, A_prior = prior["mean"], prior["A"]
    players = [p for p in ti["players"] if p["pi"] > 0]
    means, emp_sum = [], 0.0
    for p in players:
        r = min(p["eff_rank"], len(mean_vec) - 1)
        prior_mean = mean_vec[r - 1] if r >= 1 else mean_vec[-1]
        if (state in ("lead", "committee") and p["eff_rank"] == 2
                and p.get("proven_spot")
                and "rank2_proven_mean" in prior):
            # a No.2 who has already carried a starter load this
            # season is not a generic backup: fitted conditional mean
            prior_mean = prior["rank2_proven_mean"]
        if state == "out" and p["eff_rank"] == 1:
            # The top player IS the out/limited man in this state:
            # prior only (his base counts describe the states where
            # he plays; the fitted 'out' prior describes his tail).
            counts = 0.0
            tv = 0.0
        elif state == "out" and p["eff_rank"] >= 2 and p["spot_games"] > 0:
            counts = p["spot_counts"]
            tv = p["spot_team_volume"]
        elif state == "lead":
            counts = p["lead_counts"]
            tv = p["lead_team_volume"]
        elif state == "committee":
            counts = p["comm_counts"]
            tv = p["comm_team_volume"]
        else:
            counts = p["base_counts"]
            tv = p["base_team_volume"]
        emp = (counts / tv) if tv > 0 else None
        if emp is not None:
            emp_sum += emp
        mean_i = ((A_prior * prior_mean + counts) / (A_prior + tv)
                  if tv > 0 else prior_mean)
        if (p["eff_rank"] == 1 and state == "lead"
                and p["trend_share"] is not None):
            mean_i = p["trend_share"]     # ramp projection (audit 4.1.5)
        means.append(float(mean_i))
    s = float(np.sum(means))
    if s > 1.02:
        raise OverclaimHalt(
            ti["team"], ti["group"], state, s,
            "posterior mean shares exceed 1.02 even after "
            "contemporaneous windowing — inputs are contaminated")
    resid = max(1.0 - s, 0.005)
    vec = np.array(means + [resid], dtype=float)
    vec = vec / vec.sum()
    cap = params_g.get("A_cap_by_state", {}).get(state,
                                                 params_g["A_cap"])
    return players, cap * vec, emp_sum


def simulate_group(ti, params, rng, n_sims, margin_draws):
    """ti: build_team_inputs output (its volume_mean may be overridden
    by the caller before the call). Returns (counts, manifest) with
    counts {pid: float array}; the residual category is under
    '__residual__'."""
    grp = ti["group"]
    params_g = params["groups"][grp]
    stat = ti["stat"]
    volp = params["volume"][stat]
    phi, beta = volp["phi"], volp["script_beta"]

    mean_adj = np.maximum(ti["volume_mean"] + beta * margin_draws, 1.0)
    volume = _negbin_draws(rng, mean_adj, phi)

    top = next((p for p in ti["players"] if p["pi"] > 0
                and p["eff_rank"] == min(q["eff_rank"]
                                         for q in ti["players"]
                                         if q["pi"] > 0)), None)
    bucket = "None"
    if top is not None and top["designation"] in ("Out", "Doubtful",
                                                  "Questionable"):
        bucket = top["designation"]
    probs_d = None
    prev = ti.get("prev_state")
    trans = params_g.get("state_trans", {}).get(bucket, {})
    if prev is not None and prev in trans:
        probs_d = trans[prev]
    if probs_d is None:
        probs_d = params_g["state_probs"].get(bucket) \
            or params_g["state_probs"].get("None")
    states = ["lead", "committee", "out"]
    p_state = np.array([probs_d[s] for s in states])
    p_state = p_state / p_state.sum()
    state_draw = rng.choice(3, size=n_sims, p=p_state)

    players_all = [p for p in ti["players"] if p["pi"] > 0]
    counts = {p["pid"]: np.zeros(n_sims) for p in players_all}
    counts["__residual__"] = np.zeros(n_sims)
    for si, state in enumerate(states):
        mask = state_draw == si
        n_s = int(mask.sum())
        if n_s == 0:
            continue
        players, alpha, emp_sum = _state_shares(ti, params_g, state)
        if emp_sum > OVERCLAIM_TOL:
            detail = {p["name"]: round(
                (p["spot_counts"] / p["spot_team_volume"])
                if (state == "out" and p["eff_rank"] >= 2
                    and p["spot_games"] > 0 and p["spot_team_volume"] > 0)
                else (p["base_counts"] / p["base_team_volume"])
                if p["base_team_volume"] > 0 else 0.0, 3)
                for p in players}
            raise OverclaimHalt(ti["team"], grp, state, emp_sum, detail)
        shares = rng.dirichlet(alpha, size=n_s)
        alloc = _multinomial_rows(rng, volume[mask].astype(int), shares)
        for j, p in enumerate(players):
            counts[p["pid"]][mask] = alloc[:, j]
        counts["__residual__"][mask] = alloc[:, -1]

    total_check = np.sum([v for v in counts.values()], axis=0)
    manifest = {
        "team": ti["team"], "group": grp,
        "volume_mean_input": ti["volume_mean"],
        "volume_sim_mean": float(volume.mean()),
        "volume_sim_sd": float(volume.std()),
        "state_probs": {states[i]: float(p_state[i]) for i in range(3)},
        "conservation_max_err": float(np.abs(total_check - volume).max()),
        "gates": _gates(ti, counts),
    }
    return counts, manifest


def _gates(ti, counts):
    avail = [p for p in ti["players"] if p["pi"] > 0]
    avail.sort(key=lambda p: p["eff_rank"])
    means = [(p["name"], float(counts[p["pid"]].mean())) for p in avail]
    ordering_ok = all(means[i][1] >= means[i + 1][1] - 1e-9
                      for i in range(min(2, len(means) - 1)))
    out = {"sim_means_by_eff_rank": means,
           "ordering_top3_matches_depth": bool(ordering_ok)}
    if len(avail) >= 2:
        a, b = avail[0], avail[1]
        out[f"P({b['name']} out-volumes {a['name']})"] = float(
            np.mean(counts[b["pid"]] > counts[a["pid"]]))
        for p in (a, b):
            d = np.percentile(counts[p["pid"]], [5, 25, 50, 75, 95])
            out[f"deciles_{p['name']}"] = [float(x) for x in d]
    return out


def simulate_qb(ti, params, rng, n_sims, margin_draws):
    """QB attempts: per-sim starter draw from the pi vector (the
    incumbent's mixture pattern), exact conservation."""
    volp = params["volume"]["attempts"]
    mean_adj = np.maximum(ti["volume_mean"]
                          + volp["script_beta"] * margin_draws, 1.0)
    volume = _negbin_draws(rng, mean_adj, volp["phi"])
    players = [p for p in ti["players"] if p["pi"] > 0]
    players.sort(key=lambda p: p["eff_rank"])
    pis = np.array([p["pi"] for p in players], dtype=float)
    resid_p = max(0.0, 1.0 - pis.sum())
    if pis.sum() > 1.0:
        pis = pis / pis.sum()
        resid_p = 0.0
    probs = np.concatenate([pis, [resid_p]])
    probs = probs / probs.sum()
    starter_idx = rng.choice(len(players) + 1, size=n_sims, p=probs)
    beta_p = params["QB"]["starter_share_beta"]
    m, conc = beta_p["mean"], beta_p["conc"]
    share_draw = rng.beta(max(m * conc, 0.05),
                          max((1 - m) * conc, 0.05), n_sims)
    counts = {p["pid"]: np.zeros(n_sims) for p in players}
    counts["__residual__"] = np.zeros(n_sims)
    starter_att = rng.binomial(volume.astype(int), share_draw)
    remainder = volume - starter_att
    cameo = params["QB"]["cameo_lambda"]
    for i, p in enumerate(players):
        is_start = starter_idx == i
        counts[p["pid"]][is_start] = starter_att[is_start]
    # remainder split across non-starters by cameo lambda (per sim)
    lam = np.array([float(cameo.get(str(min(p["rank"] or 3, 3)), 0.3))
                    for p in players])
    for s in range(n_sims):
        rem = int(remainder[s])
        if rem <= 0:
            continue
        w = lam.copy()
        if starter_idx[s] < len(players):
            w[starter_idx[s]] = 0.0
        if w.sum() <= 0:
            counts["__residual__"][s] += rem
            continue
        draw = rng.multinomial(rem, w / w.sum())
        for i, p in enumerate(players):
            counts[p["pid"]][s] += draw[i]
    counts["__residual__"] += np.where(
        starter_idx == len(players), starter_att, 0)
    manifest = {"team": ti["team"], "group": "QB",
                "volume_mean_input": ti["volume_mean"],
                "volume_sim_mean": float(volume.mean()),
                "volume_sim_sd": float(volume.std()),
                "gates": _gates(ti, counts)}
    return counts, manifest


def draw_margins(rng, n_sims, mean_margin, sd):
    return rng.normal(mean_margin, sd, n_sims)
