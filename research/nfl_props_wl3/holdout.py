"""WL3 vs WL2 box-score holdout (no prices): model accuracy at neutral synthetic lines.

python -m research.nfl_props_wl3.holdout --nflverse DIR --season 2026 --weeks 1-15 [--outs-mode oracle|none]
       [--wl3-params params.json] [--wl2-params ../nfl_props_wl2/params.json] [--out report.json]

Line for a (player, market) = floor(median of his last <= 5 played games this season, >= 3 games) + 0.5;
it uses neither model, so both models face the same lines. Starter = nflverse games.csv starting QB.
Delta = mean log loss WL3 - WL2 (negative favours WL3); 95% game-clustered bootstrap, 10,000 resamples,
seed 20261226. This measures box-score accuracy only; it is not a market test and not evidence of an edge.
"""
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from research.nfl_props_wl2 import model as M2
from research.nfl_props_wl3 import fit as F
from research.nfl_props_wl3 import model as M
from research.nfl_usage_props.opportunity_pool import PoolError

SEED, BOOT = 20261226, 10000
LINE_MIN = {"Receptions": 1.5, "Receiving Yards": 10.5, "Rushing Yards": 10.5, "Rush + Rec Yards": 15.5,
            "Passing Yards": 100.5, "Pass Attempts": 15.5, "Completions": 10.5, "Passing TDs": 0.5,
            M.QB_RUSH: 0.5}


def ll(p, y):
    p = min(max(p, 1e-15), 1 - 1e-15)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def neutral_line(D, pid, target, mk):
    games = sorted((r for r in D.by_pid[target[0], pid] if r["week"] < target[1]), key=lambda r: -r["week"])[:5]
    if len(games) < 3:
        return None
    line = math.floor(median(F.STAT[mk](r) for r in games)) + 0.5
    return line if line >= LINE_MIN[mk] else None


def compare(rows, sched, season, weeks, p3, p2, outs_mode="oracle"):
    D = M.Data(rows)
    bt, bs = M2.index(rows)
    out, counts = [], defaultdict(int)
    for (s, t, w) in sorted(D.tg):
        if s != season or w not in weeks:
            continue
        sc = sched.get((s, w, t))
        if not sc or not sc["starter"]:
            counts["no_starter"] += 1
            continue
        if len(D.team_weeks(t, (s, w))) < M.MIN_TEAM_GAMES:
            counts["fewer_than_4"] += 1
            continue
        actual = {r["pid"]: r for r in D.by_team[s, t][w]}
        outs = F.roster(D, t, (s, w), actual)[1] if outs_mode == "oracle" else set()
        try:
            a2, _ = M2.project(bt, bs, t, (s, w), sc["starter"], outs=outs, params=p2)
            a3, _ = M.project(D, t, (s, w), sc["starter"], outs=outs, params=p3, opp=sc["opp"])
        except PoolError as e:
            counts["pool_" + str(e)] += 1
            continue
        counts["team_games"] += 1
        for pid in sorted(set(a2) & set(a3)):
            if pid not in actual:
                continue
            starter = pid == sc["starter"]
            if a3[pid]["role"] == "QB" and not starter:
                continue
            mks = [(m, m) for m in M.QB_MARKETS] + [("Rushing Yards", M.QB_RUSH)] if starter else \
                  [(m, m) for m in M.PRIMARY]
            for m2, m3 in mks:
                if m2 not in a2[pid]["means"] or m3 not in a3[pid]["means"]:
                    counts["market_missing"] += 1
                    continue
                line = neutral_line(D, pid, (s, w), m3)
                if line is None:
                    continue
                x = F.STAT[m3](actual[pid])
                mu2, mu3 = a2[pid]["means"][m2], a3[pid]["means"][m3]
                game = D.tg[s, t, w]["game"].rsplit("-", 1)[0]  # cluster = the nflverse game (both teams)
                out.append(dict(game=game, week=w, set="QB_RUSH" if m3 == M.QB_RUSH else
                                "QB_PASS" if starter else "PRIMARY", market=m3, line=line, x=x, y=float(x > line),
                                mu2=mu2, mu3=mu3, p2=M2.p_over(m2, mu2, line, p2), p3=M.p_over(m3, mu3, line, p3)))
    return out, dict(counts)


def boot(rows, f):
    games = sorted({r["game"] for r in rows})
    gi = {g: i for i, g in enumerate(games)}
    d, n = np.zeros(len(games)), np.zeros(len(games))
    for r in rows:
        d[gi[r["game"]]] += f(r); n[gi[r["game"]]] += 1
    idx = np.random.default_rng(SEED).integers(0, len(games), (BOOT, len(games)))
    b = d[idx].sum(1) / n[idx].sum(1)
    lo, hi = np.quantile(b, [.025, .975])
    return dict(delta=round(float(d.sum() / n.sum()), 5), ci95=[round(float(lo), 5), round(float(hi), 5)],
                n=len(rows), n_games=len(games))


def summarize(rows):
    res = {}
    groups = defaultdict(list)
    for r in rows:
        groups["set:" + r["set"]].append(r); groups["market:" + r["set"] + ":" + r["market"]].append(r)
    for name, sub in sorted(groups.items()):
        mean = lambda k: round(sum(r[k] for r in sub) / len(sub), 4)
        res[name] = dict(
            logloss_wl3_minus_wl2=boot(sub, lambda r: ll(r["p3"], r["y"]) - ll(r["p2"], r["y"])),
            sq_err_mean_wl3_minus_wl2=boot(sub, lambda r: (r["mu3"] - r["x"]) ** 2 - (r["mu2"] - r["x"]) ** 2),
            logloss=dict(wl2=round(sum(ll(r["p2"], r["y"]) for r in sub) / len(sub), 4),
                         wl3=round(sum(ll(r["p3"], r["y"]) for r in sub) / len(sub), 4)),
            calibration=dict(mean_p_over_wl2=mean("p2"), mean_p_over_wl3=mean("p3"), freq_over=mean("y"),
                             mean_mu_wl2=mean("mu2"), mean_mu_wl3=mean("mu3"), mean_actual=mean("x")))
    return res


def main(argv=None):
    import argparse
    here = Path(__file__).parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--nflverse", required=True); ap.add_argument("--season", type=int, default=2026)
    ap.add_argument("--weeks", default="1-15"); ap.add_argument("--outs-mode", default="oracle", choices=("oracle", "none"))
    ap.add_argument("--wl3-params", default=str(here / "params.json"))
    ap.add_argument("--wl2-params", default=str(here.parent / "nfl_props_wl2" / "params.json"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    lo, hi = (int(x) for x in a.weeks.split("-"))
    nv = Path(a.nflverse)
    rows = M.load([nv / f"stats_player_week_{a.season}.csv"])
    sched = F.schedule(nv / "games.csv")
    p3, p2 = (json.loads(Path(p).read_text()) for p in (a.wl3_params, a.wl2_params))
    out, counts = compare(rows, sched, a.season, set(range(lo, hi + 1)), p3, p2, a.outs_mode)
    res = dict(label=f"WL3_vs_WL2_BOXSCORE_HOLDOUT_{a.season}_W{a.weeks}_outs-{a.outs_mode}_NO_PRICES_PAPER_0U",
               counts=counts, results=summarize(out))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    main()
