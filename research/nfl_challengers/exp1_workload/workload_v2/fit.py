"""Fit the challenger's parameters on 2018-2024 (REG), per the
audit's pre-registered design (fit 2018-2024, validate untouched
2025). Everything fitted here is a measured quantity from the fit
window; design values (starter-pi table, recency base) live in
inputs.py and are labeled there.

Fitted objects:
  * per group (RB/WR/TE): role-state share priors by eff_rank
    (Dirichlet mean vector over ranks 1..5 + residual, and a
    method-of-moments concentration), conditional on the realized
    role state {lead, committee, out};
  * P(role state | depth-RB1's pre-game designation bucket);
  * A_cap: the effective-concentration cap encoding genuine
    week-to-week share volatility (variance decomposition);
  * per stat (carries/attempts/targets): team-volume NB dispersion
    phi (var = phi * mean, ratio estimator vs trailing-8 mean) and
    the game-script coefficient beta (volume deviation per point of
    final margin);
  * QB: starter share-of-attempts Beta, cameo lambdas by rank;
  * margin residual SD around the closing spread.
"""
from __future__ import annotations

import json
from collections import defaultdict

import numpy as np

from .data import PRIMARY_STAT
from .inputs import skill_pi

FIT_SEASONS = range(2018, 2025)
LEAD_GAP = {"RB": 0.12, "WR": 0.05, "TE": 0.08}
NRANK = 5


def _group_of(position):
    if position in ("RB", "FB"):
        return "RB"
    if position in ("QB", "WR", "TE"):
        return position
    return None


def _dirichlet_mom(vectors):
    """Mean vector + MoM concentration for a list of share vectors."""
    X = np.array(vectors, dtype=float)
    m = X.mean(axis=0)
    var = X.var(axis=0, ddof=1) if len(X) > 2 else np.full_like(m, 0.01)
    with np.errstate(divide="ignore", invalid="ignore"):
        a_i = m * (1 - m) / np.maximum(var, 1e-4) - 1.0
    a_i = a_i[(m > 0.01) & np.isfinite(a_i)]
    A = float(np.median(a_i)) if len(a_i) else 20.0
    return m.tolist(), float(np.clip(A, 2.0, 400.0))


PBP_DIR = None  # resolved lazily in fit_volume_pbp


def fit_volume_pbp(data):
    """Volume dispersion/script fits around PBP-construction means.

    Loads play_by_play_{2020..2024} from the nfl_first_td staging
    dir (the years on disk), pools each team's PBP strictly before
    the target week (the incumbent PbpFeatures construction), and
    fits phi / script beta for carries and attempts against the
    realized team totals in the stats panel."""
    from pathlib import Path
    import pandas as pd
    base = Path.home() / "workspace/nfl_first_td_20261028/data"
    frames = []
    for s in range(2020, 2025):
        p = base / f"play_by_play_{s}.csv.gz"
        if p.exists():
            frames.append(pd.read_csv(
                p, low_memory=False,
                usecols=lambda c: c in {"season", "week", "posteam",
                                        "play_type", "sack"}))
    if not frames:
        return {}
    pbp = pd.concat(frames, ignore_index=True)
    pbp = pbp[pbp.play_type.isin(["pass", "run"])]
    agg = pbp.groupby(["season", "week", "posteam"]).agg(
        plays=("play_type", "size"),
        passes=("play_type", lambda x: (x == "pass").sum()),
        sacks=("sack", "sum")).reset_index()
    agg["rushes"] = agg.plays - agg.passes
    agg = agg.sort_values(["season", "week"])
    pool = {}                       # team -> cumulative dict
    rows = {"carries": [], "attempts": []}
    game_margin = {}
    for gid, g in data.games.items():
        if g["game_type"] != "REG" or g.get("home_score") in (None, ""):
            continue
        for team in (g["away_team"], g["home_team"]):
            game_margin[(int(g["_season"]), int(g["_week"]), team)] = \
                data.margin(g, team)
    for r in agg.itertuples(index=False):
        team = r.posteam
        key = (int(r.season), int(r.week), team)
        cum = pool.get(team)
        if cum is not None and cum["games"] >= 3:
            pace = cum["plays"] / cum["games"]
            mu_c = pace * (cum["rushes"] / cum["plays"])
            mu_a = pace * (cum["passes"] / cum["plays"]) * (
                1 - cum["sacks"] / max(cum["passes"], 1))
            m = game_margin.get(key)
            if m is not None:
                v_c = data.team_stat_total.get(
                    (team, int(r.season), int(r.week), "carries"), 0.0)
                v_a = data.team_stat_total.get(
                    (team, int(r.season), int(r.week), "attempts"), 0.0)
                rows["carries"].append((mu_c, v_c, m))
                rows["attempts"].append((mu_a, v_a, m))
        cum = pool.setdefault(team, {"plays": 0, "passes": 0,
                                     "rushes": 0, "sacks": 0.0,
                                     "games": 0})
        cum["plays"] += int(r.plays)
        cum["passes"] += int(r.passes)
        cum["rushes"] += int(r.rushes)
        cum["sacks"] += float(r.sacks)
        cum["games"] += 1
    out = {}
    for stat, rr in rows.items():
        arr = np.array(rr)
        mu, v, m = arr[:, 0], arr[:, 1], arr[:, 2]
        ok = mu > 0
        beta = float(np.sum(m * (v - mu)) / np.sum(m * m))
        # phi on script-REMOVED residuals: the simulator adds the
        # script term itself (beta x simulated margin), so the NB
        # dispersion must not already contain it (no double count)
        resid = v - mu - beta * m
        phi = float(np.sum(resid[ok] ** 2) / np.sum(mu[ok]))
        out[stat] = {"phi": max(phi, 1.0), "script_beta": beta,
                     "n": int(ok.sum()), "basis": "pbp_2020_2024"}
    return out


def fit_all(data):
    stats = data.stats
    # ---- team-week volume table (all stats) -------------------------
    vol = {}          # (season, week, team, stat) -> total (ALL rows)
    pvol = {}         # (season, week, team, group) -> {pid: volume}
    for r in stats.itertuples(index=False):
        for stat in ("carries", "attempts", "targets"):
            k = (int(r.season), int(r.week), r.team, stat)
            vol[k] = vol.get(k, 0.0) + getattr(r, stat)
        grp = _group_of(r.position)
        if grp is None:
            continue
        stat = PRIMARY_STAT[grp]
        pvol.setdefault((int(r.season), int(r.week), r.team, grp),
                        {})[r.player_id] = getattr(r, stat)

    # chronological list of REG team-games in the fit window
    team_games = []
    for gid, g in data.games.items():
        if int(g["_season"]) not in FIT_SEASONS:
            continue
        for team in (g["away_team"], g["home_team"]):
            team_games.append((int(g["_season"]), int(g["_week"]), team, g))
    team_games.sort(key=lambda t: (t[0], t[1], t[2]))

    trailing_share = defaultdict(float)   # pid -> recent share sum
    trailing_games = defaultdict(list)    # (team, stat) -> [volumes]
    group_rows = {g: defaultdict(list) for g in ("RB", "WR", "TE")}
    group_rows2 = {g: defaultdict(list) for g in ("RB", "WR", "TE")}
    spot_started = {}                     # pid -> bool (this season)
    fit_season = [None]
    state_counts = {g: defaultdict(lambda: np.zeros(3))
                    for g in ("RB", "WR", "TE")}
    state_trans = {g: defaultdict(lambda: np.zeros(3))
                   for g in ("RB", "WR", "TE")}
    last_state = {}                       # (team, season, grp) -> state
    state_names = ["lead", "committee", "out"]
    vol_resid = defaultdict(list)         # stat -> [(mu, v, margin)]
    share_var_rows = {"RB": [], "WR": [], "TE": []}   # (share, teamvol)
    qb_share, qb_cameo = [], defaultdict(list)
    margin_resid = []

    for (season, week, team, g) in team_games:
        if fit_season[0] != season:
            spot_started = {}
            fit_season[0] = season
        margin = data.margin(g, team)
        if g.get("spread_line") not in (None, ""):
            margin_resid.append(
                margin - data.closing_spread_margin(g, team))
        for stat in ("carries", "attempts", "targets"):
            hist = trailing_games[(team, stat)][-8:]
            v = vol.get((season, week, team, stat), 0.0)
            if len(hist) >= 3:
                vol_resid[stat].append((float(np.mean(hist)), v, margin))
            trailing_games[(team, stat)].append(v)

        for grp in ("RB", "WR", "TE"):
            stat = PRIMARY_STAT[grp]
            chart = data.depth_group(team, season, week, grp)
            if not chart:
                continue
            pv = pvol.get((season, week, team, grp), {})
            # shares are of TEAM volume (the simulator allocates team
            # volume among group members + a residual covering every
            # non-group and deep-group carrier/receiver)
            tot = vol.get((season, week, team, stat), 0.0)
            if tot <= 0:
                continue
            # effective ranks: chart rank, ties by trailing share
            ordered = sorted(chart, key=lambda pid: (
                chart[pid]["rank"], -trailing_share.get(pid, 0.0), pid))
            eff = {pid: i + 1 for i, pid in enumerate(ordered)}
            shares = {}
            for pid, v in pv.items():
                shares[pid] = v / tot
            vec = np.zeros(NRANK + 1)
            for pid, sh in shares.items():
                r = eff.get(pid, NRANK + 1)
                vec[min(r, NRANK + 1) - 1] += sh
            vec[NRANK] = max(0.0, 1.0 - vec[:NRANK].sum())

            top = ordered[0]
            top_share = shares.get(top, 0.0)
            top_vol = pv.get(top, 0.0)
            second = max((shares.get(p, 0.0) for p in ordered[1:]),
                         default=0.0)
            top_cls = data.game_role_class(top, grp, season, week)
            if top_vol <= 0 or top_cls in ("cameo", "backup", "inactive"):
                state = "out"
            elif top_share - second >= LEAD_GAP[grp]:
                state = "lead"
            else:
                state = "committee"
            group_rows[grp][state].append(vec.tolist())
            group_rows[grp]["any"].append(vec.tolist())
            if len(ordered) >= 2 and spot_started.get(ordered[1]):
                group_rows2[grp][state].append(vec.tolist())
            if state == "out":
                for pid in ordered[1:]:
                    if shares.get(pid, 0.0) >= 0.30:
                        spot_started[pid] = True
            desig = data.designation_of(top, season, week)
            bucket = desig if desig in ("Out", "Doubtful", "Questionable") \
                else "None"
            state_counts[grp][bucket][state_names.index(state)] += 1
            prev = last_state.get((team, season, grp))
            if prev is not None:
                state_trans[grp][(bucket, prev)][
                    state_names.index(state)] += 1
            last_state[(team, season, grp)] = state
            # share-volatility rows for the top-2, by state (the
            # simulator models states separately, so the cap must
            # reflect WITHIN-state volatility)
            for pid in ordered[:2]:
                share_var_rows[grp].append(
                    (state, eff[pid], shares.get(pid, 0.0), tot))

        # QB fits
        chart_q = data.depth_group(team, season, week, "QB")
        pvq = pvol.get((season, week, team, "QB"), {})
        totq = vol.get((season, week, team, "attempts"), 0.0)
        if chart_q and totq > 0:
            ordered_q = sorted(chart_q,
                               key=lambda pid: chart_q[pid]["rank"])
            starter = max(pvq, key=pvq.get) if pvq else None
            if starter is not None:
                sh = pvq[starter] / totq
                # the Beta describes the drawn starter's share in
                # clean starter games; replacement games belong to
                # the pi mixture, not to this distribution
                if sh >= 0.8:
                    qb_share.append(sh)
                for pid, v in pvq.items():
                    if pid != starter and 0 < v <= 15:
                        r = chart_q.get(pid, {}).get("rank", 3)
                        qb_cameo[min(r, 3)].append(v)

        # update trailing shares AFTER recording (PIT within the fit)
        for grp in ("RB", "WR", "TE"):
            stat = PRIMARY_STAT[grp]
            pv = pvol.get((season, week, team, grp), {})
            tot = sum(pv.values())
            if tot > 0:
                for pid, v in pv.items():
                    trailing_share[pid] = 0.75 * trailing_share.get(pid, 0.0) \
                        + v / tot

    params = {"fit_window": [2018, 2024], "groups": {}, "QB": {}}
    params["margin_sd"] = float(np.std(margin_resid))

    for stat, rows in vol_resid.items():
        arr = np.array(rows)
        mu, v, m = arr[:, 0], arr[:, 1], arr[:, 2]
        ok = mu > 0
        beta = float(np.sum(m * (v - mu)) / np.sum(m * m))
        resid = v - mu - beta * m        # script-removed (see PBP fit)
        phi = float(np.sum(resid[ok] ** 2) / np.sum(mu[ok]))
        params.setdefault("volume", {})[stat] = {
            "phi": max(phi, 1.0), "script_beta": beta, "n": int(ok.sum()),
            "basis": "trailing_stats_2018_2024"}
    # Preferred volume fit for carries/attempts: dispersion around
    # the PBP-construction mean (the mean the models actually
    # receive), fitted on the 2020-2024 PBP files on disk.
    pbp_vol = fit_volume_pbp(data)
    for stat, fitd in pbp_vol.items():
        params["volume"][stat] = fitd

    for grp in ("RB", "WR", "TE"):
        priors = {}
        for state in ("lead", "committee", "out", "any"):
            vecs = group_rows[grp].get(state, [])
            if len(vecs) >= 10:
                m, A = _dirichlet_mom(vecs)
                priors[state] = {"mean": m, "A": A, "n": len(vecs)}
                v2 = group_rows2[grp].get(state, [])
                if len(v2) >= 30:
                    priors[state]["rank2_proven_mean"] = float(
                        np.mean([v[1] for v in v2]))
                    priors[state]["rank2_proven_n"] = len(v2)
        probs = {}
        for bucket, counts in state_counts[grp].items():
            sm = counts + 2.0
            probs[bucket] = {state_names[i]: float(sm[i] / sm.sum())
                             for i in range(3)}
        trans = {}
        for (bucket, prev), counts in state_trans[grp].items():
            if counts.sum() >= 25:
                sm = counts + 2.0
                trans.setdefault(bucket, {})[prev] = {
                    state_names[i]: float(sm[i] / sm.sum())
                    for i in range(3)}
        # A_cap: variance decomposition on top-2 realized shares,
        # within (state, eff_rank) cells; the simulator draws a
        # state per sim, so the cap is fitted per state (median of
        # the rank-1/2 cells), with the pooled value as fallback.
        cells = defaultdict(list)
        for (st, rk, sh, tv) in share_var_rows[grp]:
            cells[(st, rk)].append((sh, tv))

        def _cell_a(rows):
            arr = np.array(rows)
            sh, tv = arr[:, 0], arr[:, 1]
            binom = float(np.mean(sh * (1 - sh) / np.maximum(tv, 1)))
            sig2 = max(float(np.var(sh)) - binom, 1e-4)
            m_bar = float(np.mean(sh))
            if not (0.02 < m_bar < 0.98):
                return None
            return m_bar * (1 - m_bar) / sig2 - 1.0

        a_cells, a_by_state = [], {}
        for (st, rk), rows in cells.items():
            if len(rows) < 100:
                continue
            a = _cell_a(rows)
            if a is not None:
                a_cells.append(a)
                if rk in (1, 2):
                    a_by_state.setdefault(st, []).append(a)
        a_cap = float(np.median(a_cells)) if a_cells else 40.0
        cap_by_state = {st: float(np.clip(np.median(v), 5.0, 120.0))
                        for st, v in a_by_state.items() if v}
        params["groups"][grp] = {
            "stat": PRIMARY_STAT[grp], "priors": priors,
            "state_probs": probs, "state_trans": trans,
            "A_cap": float(np.clip(a_cap, 5.0, 300.0)),
            "A_cap_by_state": cap_by_state,
            "n_team_weeks": int(len(group_rows[grp].get("any", [])))}

    qs = np.array(qb_share)
    if len(qs) > 50:
        m, var = float(qs.mean()), float(qs.var())
        conc = max(m * (1 - m) / max(var, 1e-4) - 1.0, 2.0)
    else:
        m, conc = 0.97, 60.0
    params["QB"] = {
        "starter_share_beta": {"mean": m, "conc": float(min(conc, 500.0))},
        "cameo_lambda": {str(r): float(np.mean(v)) if v else 0.3
                         for r, v in qb_cameo.items()},
        "n_team_weeks": int(len(qs))}
    return params


if __name__ == "__main__":
    import sys
    from pathlib import Path
    from .data import ChainData
    data = ChainData()
    params = fit_all(data)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("params.json")
    out.write_text(json.dumps(params, indent=1))
    print(json.dumps(params, indent=1)[:3000])
