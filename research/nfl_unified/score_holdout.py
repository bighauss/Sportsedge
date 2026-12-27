"""Turn `run_eval` rows into the preregistered tables (PREREG.md). PAPER / 0u. Aggregates only.

    python -m research.nfl_unified.score_holdout --rows DIR --dev _v3 --hold _hold --truth truth_games.parquet --out holdout_report.json
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import holm

from . import summary as S
from .run_eval import crps

PERIODS = {"FG": ("1Q", "2Q", "3Q", "4Q", "OT"), "1H": ("1Q", "2Q"), "2H": ("3Q", "4Q", "OT"), **{q: (q,) for q in S.QUARTER}}


def period_table(g, past):
    """CRPS of margin and total by period against the pooled distribution of earlier seasons."""
    rows = []
    for per, q in PERIODS.items():
        h, a = (sum(past[f"{s}_{x}"] for x in q).to_numpy() for s in ("HOME", "AWAY"))
        for k, ref in (("m", h - a), ("t", h + a)):
            b = np.array([crps(ref, y) for y in g[f"{per}_{k}_y"]])
            r = S.diff(g, g[f"{per}_{k}_crps"] - b)
            rows.append(dict(period=per, what={"m": "margin", "t": "total"}[k], n=len(g), sim=g[f"{per}_{k}"].mean(), actual=g[f"{per}_{k}_y"].mean(),
                             crps=g[f"{per}_{k}_crps"].mean(), crps_base=b.mean(), diff=r["mean"], lo=r["ci95"][0], hi=r["ci95"][1],
                             **S.coverage(g[f"{per}_{k}_lo"], g[f"{per}_{k}_hi"])))
    return pd.DataFrame(rows)


def consensus_table(g):
    """Against games.csv consensus lines (NOT DraftKings, not timed)."""
    out = {}
    for name, m, y in (("margin", g.FG_m, g.FG_m_y), ("total", g.FG_t, g.FG_t_y)):
        line = g.spread_line if name == "margin" else g.total_line
        d = (m - y).abs() - (line - y).abs()
        r = S.diff(g, d)
        out[name] = dict(n=len(g), mae_model=(m - y).abs().mean(), mae_consensus=(line - y).abs().mean(), diff=r["mean"], ci=r["ci95"])
    w = g[g.FG_m_y != 0]
    p = (w.FG_p_home / (1 - w.FG_p_tie)).to_numpy()
    y = (w.FG_m_y > 0).to_numpy()
    r = S.diff(w, S._ll(p, y) - S._ll(np.full(len(w), 0.55), y))
    out["win_log_loss"] = dict(n=len(w), model=S._ll(p, y).mean(), home_55pct=S._ll(np.full(len(w), .55), y).mean(), diff=r["mean"], ci=r["ci95"])
    return out


def verdicts(t):
    """Pass = whole 95% CI below 0 and Holm-adjusted p < .05 over all player stats."""
    se = (t.hi - t.lo) / 3.92
    p = [math.erfc(abs(m / s) / math.sqrt(2)) if s > 0 else 1.0 for m, s in zip(t.ll_diff, se)]
    t["p_holm"] = holm(p)
    t["beats_naive"] = (t.hi < 0) & (t.p_holm < .05)
    return t


def main():
    a = argparse.ArgumentParser(description=__doc__)
    for k in ("rows", "dev", "hold", "truth", "out"):
        a.add_argument("--" + k, required=True)
    a = a.parse_args()
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.precision", 3)
    r = Path(a.rows)
    dev, (g, p, q) = pd.read_parquet(r / f"player{a.dev}.parquet"), (pd.read_parquet(r / f"{k}{a.hold}.parquet") for k in ("game", "player", "pair"))
    past = pd.read_parquet(a.truth)
    past = past[(past.season >= 2019) & (past.season <= 2024)]
    if dev.season.max() > 2024 or p.season.min() < dev.season.max():
        raise ValueError("DEV_AND_HOLDOUT_OVERLAP")
    base = S.fit_k(dev)
    per, pl, (_, st), pr = period_table(g, past), verdicts(S.players(p, base)), S.games(g), S.pairs(q)
    out = {"status": "PAPER / 0u, unvalidated", "games": len(g), "seasons": sorted(int(s) for s in g.season.unique()), "periods": per.to_dict("records"),
           "structure": st.to_dict("index"), "consensus": consensus_table(g), "players": pl.to_dict("records"), "pairs": pr.to_dict("records"),
           "naive_shrink": base[1]}
    Path(a.out).write_text(json.dumps(out, indent=1, default=float) + "\n")
    print(per.to_string(), st.to_string(), json.dumps(out["consensus"], default=float), pl.to_string(), pr.to_string(), sep="\n")


if __name__ == "__main__":
    main()
