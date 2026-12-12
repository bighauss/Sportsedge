"""Historical validation: fit 2018-2024, validate on UNTOUCHED 2025
(REG, weeks 2-18), per the audit's pre-registered design (sec. 4.3).

Walk-forward: every input for a 2025 game is PIT (depth chart of
that week / latest pre-kickoff ESPN snapshot, injury designations,
windows over prior games only, PBP team rates cut before the week,
closing spread for margin draws). The challenger was fitted on
2018-2024 only; 2025 was never touched by any fit in this package.

Benchmarks: the incumbent-replica workload estimator (baseline.py)
receives the SAME team volume means and the SAME player universe;
the comparison isolates the workload layer. DK comparison is only
possible where captures exist (the Dec 7 2026 fixture — see
project.py); there is no DK line panel for 2025 on disk, and none
is fabricated.

Estimands (audit 4.3): (i) workload distribution calibration per
family — PIT uniformity, interval coverage, tail rates; (ii) paired
log score of the predictive distribution, challenger vs incumbent
replica, per player-game; (iii) ordering accuracy — predicted
P(RB2 out-carries RB1) vs realized frequency (Brier); (iv) tail
calibration — realized rate beyond the model's own 10/90 quantiles.
Test unit: player-game clustered by game; N, K, largest-cluster
share and ESS(rho=1) reported per family.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .baseline import simulate_baseline
from .data import ChainData
from .inputs import build_team_inputs
from .model import draw_margins, simulate_group, simulate_qb
from .pbp import PbpRates

HERE = Path(__file__).resolve().parent.parent
N_SIMS = 2000
SEASON = 2025


def _logscore(counts_arr, realized):
    """Smoothed empirical log score of the realized count."""
    n = len(counts_arr)
    eq = int(np.sum(counts_arr == realized))
    support = int(max(counts_arr.max(), realized)) + 10
    return float(np.log((eq + 0.25) / (n + 0.25 * support)))


def _pit(counts_arr, realized):
    less = np.sum(counts_arr < realized)
    eq = np.sum(counts_arr == realized)
    return float((less + 0.5 * eq) / len(counts_arr))


def _score_player(rows, game_id, group, pid, name, realized,
                  ch_counts, b_counts):
    rec = {"game": game_id, "group": group, "pid": pid, "name": name,
           "realized": float(realized)}
    for tag, counts in (("ch", ch_counts), ("b", b_counts)):
        arr = counts.get(pid) if counts is not None else None
        if arr is None:
            arr = np.zeros(N_SIMS)
        rec[f"pit_{tag}"] = _pit(arr, realized)
        rec[f"log_{tag}"] = _logscore(arr, realized)
        q = np.percentile(arr, [2.5, 10, 25, 75, 90, 97.5])
        rec[f"cov50_{tag}"] = bool(q[2] <= realized <= q[3])
        rec[f"cov80_{tag}"] = bool(q[1] <= realized <= q[4])
        rec[f"cov95_{tag}"] = bool(q[0] <= realized <= q[5])
        rec[f"above90_{tag}"] = bool(realized > q[4])
        rec[f"below10_{tag}"] = bool(realized < q[1])
        rec[f"mean_{tag}"] = float(arr.mean())
    rows.append(rec)


def _baseline_qb(data, ti, volume_mean, params, rng, n_sims):
    """Incumbent-shape QB mixture: per-sim starter draw by pi,
    starter attempts NB around the (constant) team mean with a
    partially pooled phi, backups Poisson cameo. No conservation,
    no script conditioning — the incumbent's construction."""
    players = [p for p in ti["players"] if p["pi"] > 0]
    players.sort(key=lambda p: p["eff_rank"])
    if not players:
        return {}
    pis = np.array([p["pi"] for p in players])
    resid_p = max(0.0, 1.0 - pis.sum())
    if pis.sum() > 1.0:
        pis = pis / pis.sum()
        resid_p = 0.0
    probs = np.concatenate([pis, [resid_p]])
    probs = probs / probs.sum()
    starter_idx = rng.choice(len(players) + 1, size=n_sims, p=probs)
    phi = params["volume"]["attempts"]["phi"]
    counts = {}
    for i, p in enumerate(players):
        mean = max(volume_mean, 0.01)
        shape = mean / (phi - 1.0)
        starter_draws = rng.poisson(rng.gamma(shape, phi - 1.0,
                                              n_sims)).astype(float)
        lam = float(params["QB"]["cameo_lambda"].get(
            str(min(p["rank"] or 3, 3)), 0.3))
        cameo = rng.poisson(lam, n_sims).astype(float)
        counts[p["pid"]] = np.where(starter_idx == i, starter_draws,
                                    cameo)
    return counts


def run(season=SEASON, weeks=range(2, 19), n_sims=N_SIMS, seed=99):
    params = json.loads((HERE / "params.json").read_text())
    data = ChainData()
    pbp = PbpRates(seasons=(2025, 2026))
    rng = np.random.default_rng(seed)
    rows, ordering, teamvol = [], [], []
    games = [g for g in data.games.values()
             if int(g["_season"]) == season and g["game_type"] == "REG"
             and int(g["_week"]) in weeks]
    games.sort(key=lambda g: (int(g["_week"]), g["game_id"]))
    halts = []
    for g in games:
        week = int(g["_week"])
        gid = g["game_id"]
        for team in (g["away_team"], g["home_team"]):
            spread_m = data.closing_spread_margin(g, team)
            margins = draw_margins(rng, n_sims, spread_m,
                                   params["margin_sd"])
            tis = {}
            universe = set()
            for grp in ("RB", "WR", "TE", "QB"):
                ti = build_team_inputs(data, season, week, team, grp)
                tis[grp] = ti
                universe |= {p["pid"] for p in ti["players"]}
            fb = {"carries": tis["RB"]["volume_mean"],
                  "attempts": tis["QB"]["volume_mean"]}
            means = pbp.volume_means(season, week, team, fb)
            # baseline allocations (constant totals, incumbent shape)
            b_carries, _ = simulate_baseline(
                data, season, week, team, "carries", means["carries"],
                rng, n_sims, universe=universe)
            b_targets, _ = simulate_baseline(
                data, season, week, team, "targets",
                tis["WR"]["volume_mean"], rng, n_sims,
                universe=universe)
            b_qb = _baseline_qb(data, tis["QB"], means["attempts"],
                                params, rng, n_sims)
            base_by_group = {"RB": b_carries, "WR": b_targets,
                             "TE": b_targets, "QB": b_qb}
            for grp in ("RB", "WR", "TE", "QB"):
                ti = tis[grp]
                if grp == "RB":
                    ti["volume_mean"] = means["carries"]
                elif grp == "QB":
                    ti["volume_mean"] = means["attempts"]
                try:
                    if grp == "QB":
                        counts, _mf = simulate_qb(ti, params, rng,
                                                  n_sims, margins)
                    else:
                        counts, _mf = simulate_group(ti, params, rng,
                                                     n_sims, margins)
                except Exception as e:      # OverclaimHalt or other
                    halts.append({"game": gid, "team": team,
                                  "group": grp, "error": str(e)[:200]})
                    continue
                stat = ti["stat"]
                scored = [p for p in ti["players"]
                          if p["eff_rank"] <= 3 and p["pi"] > 0]
                for p in scored:
                    row = data.player_row(p["pid"], season, week)
                    realized = (float(getattr(row, stat))
                                if row is not None and row.team == team
                                else 0.0)
                    _score_player(rows, gid, grp, p["pid"], p["name"],
                                  realized, counts,
                                  base_by_group[grp])
                if grp == "RB":
                    av = [p for p in ti["players"] if p["pi"] > 0]
                    av.sort(key=lambda p: p["eff_rank"])
                    if len(av) >= 2:
                        a, b = av[0], av[1]
                        ra = data.player_row(a["pid"], season, week)
                        rb = data.player_row(b["pid"], season, week)
                        va = (float(ra.carries) if ra is not None
                              and ra.team == team else 0.0)
                        vb = (float(rb.carries) if rb is not None
                              and rb.team == team else 0.0)
                        ordering.append({
                            "game": gid,
                            "p_ch": float(np.mean(
                                counts[b["pid"]] > counts[a["pid"]])),
                            "p_b": float(np.mean(
                                b_carries.get(b["pid"], 0)
                                > b_carries.get(a["pid"], 0))),
                            "realized": float(vb > va)})
                    tv_draws = np.sum([v for v in counts.values()],
                                      axis=0)
                    realized_tv = data.team_stat_total.get(
                        (team, season, week, "carries"), 0.0)
                    teamvol.append({"game": gid,
                                    "pit": _pit(tv_draws, realized_tv),
                                    "realized": float(realized_tv),
                                    "mean": float(tv_draws.mean()),
                                    "sd": float(tv_draws.std())})
    return rows, ordering, teamvol, halts


def summarize(rows, ordering, teamvol):
    out = {}
    for grp in ("RB", "WR", "TE", "QB", "ALL"):
        rr = rows if grp == "ALL" else [r for r in rows
                                        if r["group"] == grp]
        if not rr:
            continue
        by_game = defaultdict(int)
        for r in rr:
            by_game[r["game"]] += 1
        W = np.array(list(by_game.values()), dtype=float)
        ess = float(W.sum() ** 2 / np.sum(W ** 2))
        diffs = np.array([r["log_ch"] - r["log_b"] for r in rr])
        # cluster bootstrap over games
        games = sorted(by_game)
        idx = {gm: [i for i, r in enumerate(rr) if r["game"] == gm]
               for gm in games}
        rng = np.random.default_rng(5)
        boots = []
        for _ in range(1000):
            pick = rng.choice(games, size=len(games), replace=True)
            sel = np.concatenate([idx[gm] for gm in pick])
            boots.append(float(np.mean(diffs[sel])))
        boots = np.array(boots)
        s = {"n_player_games": len(rr), "K_games": len(games),
             "largest_cluster_share": float(W.max() / W.sum()),
             "ESS_rho1": ess,
             "mean_log_ch": float(np.mean([r["log_ch"] for r in rr])),
             "mean_log_b": float(np.mean([r["log_b"] for r in rr])),
             "paired_log_diff": float(np.mean(diffs)),
             "paired_log_diff_ci95": [float(np.percentile(boots, 2.5)),
                                      float(np.percentile(boots, 97.5))]}
        for tag in ("ch", "b"):
            s[f"pit_mean_{tag}"] = float(np.mean(
                [r[f"pit_{tag}"] for r in rr]))
            s[f"cov50_{tag}"] = float(np.mean(
                [r[f"cov50_{tag}"] for r in rr]))
            s[f"cov80_{tag}"] = float(np.mean(
                [r[f"cov80_{tag}"] for r in rr]))
            s[f"cov95_{tag}"] = float(np.mean(
                [r[f"cov95_{tag}"] for r in rr]))
            s[f"above90_{tag}"] = float(np.mean(
                [r[f"above90_{tag}"] for r in rr]))
            s[f"below10_{tag}"] = float(np.mean(
                [r[f"below10_{tag}"] for r in rr]))
            s[f"mae_{tag}"] = float(np.mean(
                [abs(r[f"mean_{tag}"] - r["realized"]) for r in rr]))
        out[grp] = s
    if ordering:
        pc = np.array([o["p_ch"] for o in ordering])
        pb = np.array([o["p_b"] for o in ordering])
        y = np.array([o["realized"] for o in ordering])
        out["ordering_RB"] = {
            "n_team_games": len(ordering),
            "realized_freq_RB2_gt_RB1": float(y.mean()),
            "mean_p_ch": float(pc.mean()), "mean_p_b": float(pb.mean()),
            "brier_ch": float(np.mean((pc - y) ** 2)),
            "brier_b": float(np.mean((pb - y) ** 2))}
    if teamvol:
        pits = np.array([t["pit"] for t in teamvol])
        out["team_volume_carries"] = {
            "n": len(teamvol), "pit_mean": float(pits.mean()),
            "pit_sd": float(pits.std()),
            "frac_below_0.05": float(np.mean(pits < 0.05)),
            "frac_above_0.95": float(np.mean(pits > 0.95)),
            "mean_sim_sd": float(np.mean([t["sd"] for t in teamvol]))}
    return out


def _part_path(a, b):
    return HERE / "output" / f"val_part_{a}_{b}.json"


def merge_parts():
    rows, ordering, teamvol, halts = [], [], [], []
    for p in sorted((HERE / "output").glob("val_part_*.json")):
        d = json.loads(p.read_text())
        rows += d["rows"]
        ordering += d["ordering"]
        teamvol += d["teamvol"]
        halts += d["halts"]
    summ = summarize(rows, ordering, teamvol)
    (HERE / "output" / "validation_2025.json").write_text(json.dumps(
        {"summary": summ, "halts": halts,
         "n_rows": len(rows)}, indent=1))
    return summ, halts, len(rows)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "merge":
        summ, halts, n = merge_parts()
        print(json.dumps(summ, indent=1))
        print("rows:", n, "halts:", len(halts))
        for h in halts:
            print(" ", h)
    else:
        a = int(sys.argv[1]) if len(sys.argv) > 1 else 2
        b = int(sys.argv[2]) if len(sys.argv) > 2 else 18
        ns = int(sys.argv[3]) if len(sys.argv) > 3 else N_SIMS
        rows, ordering, teamvol, halts = run(weeks=range(a, b + 1),
                                             n_sims=ns)
        _part_path(a, b).write_text(json.dumps(
            {"rows": rows, "ordering": ordering, "teamvol": teamvol,
             "halts": halts}, indent=1))
        print(f"weeks {a}-{b}: rows={len(rows)} halts={len(halts)}")
