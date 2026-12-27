"""Fit every constant of the simulator on seasons 2022-2025 only and write params.json. PAPER / 0u.

python calibrate.py --data DIR --out params.json      (after build.py)

1. League constants from play-by-play (fit_constants.py).
2. Scoring anchor: points per possession on the direct rating and the component rating (2023-2025).
3. Random effects, matched to the pregame residuals of well-measured 2023-2025 games: pace, shared
   shooting, whistle, and the lean back toward the expected margin (`chase`), which is what makes the
   second-half margin run against the first-half margin. Then the extra variance of games early in the
   season and of mismatches.
"""
from __future__ import annotations

import argparse
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

import extract as X
import fit_constants as F
import matchup as MU
import sim as S

TUNE = (2023, 2025)


def load(data):
    g = pd.read_parquet(os.path.join(data, "g_aligned.parquet"))
    z = np.load(os.path.join(data, "rates_pre.npz"))
    return g, {k: z[k] for k in z.files}


GP_EDGES = [0, 1, 3, 6, 11, 16]


def moments(h1, reg, poss, fta):
    """Second moments of residuals. h1, reg, fta: (..., 2) home and away; poss: (...)."""
    m1, t1 = h1[..., 0] - h1[..., 1], h1.sum(-1)
    m, t = reg[..., 0] - reg[..., 1], reg.sum(-1)
    return {"var_total": (t ** 2).mean(), "var_margin": (m ** 2).mean(), "cov_margin": (m1 * (m - m1)).mean(),
            "cov_total": (t1 * (t - t1)).mean(), "var_poss": (poss ** 2).mean(), "cov_fta": (fta[..., 0] * fta[..., 1]).mean()}


def resid(y, x):
    A = np.c_[np.ones(len(x)), x]
    return y - A @ np.linalg.lstsq(A, y, rcond=None)[0]


def simulate_all(inp, idx, const, n, seed, chunk=200):
    """Within-game moments and per-game means for the games in idx."""
    mom, mean = [], []
    for s in range(0, len(idx), chunk):
        o = MU.run(inp, idx[s:s + chunk], const, n, seed + s)
        p = o["PTS"].astype(float)
        c0 = lambda x: x - x.mean(1, keepdims=True)
        mom.append({k: v * p.shape[0] for k, v in moments(c0(p[..., 0]), c0(p[..., :2].sum(-1)), c0(o["POSS"].mean(2)),
                                                          c0(o["FTA"].astype(float))).items()})
        mean.append(np.c_[p[..., :2].sum(-1).mean(1), o["POSS"].mean((1, 2)), p[..., 0].mean(1)])
    return {k: sum(x[k] for x in mom) / len(idx) * n / (n - 1) for k in mom[0]}, np.concatenate(mean)


def main(data, out, n_games=1200, n=200):
    chances, off = [], 0
    for y in range(2022, 2026):
        path = os.path.join(data, f"chance_{y}.parquet")
        c = pd.read_parquet(path) if os.path.exists(path) else X.possessions(
            pd.read_parquet(os.path.join(data, f"play_by_play_{y}.parquet"), columns=X.COLUMNS), True)
        c = c.drop(columns=["home", "away", "off", "def"])
        c = c.astype({x: "int16" for x in c.columns if x not in ("game_id", "poss_id")})
        c["poss_id"] += off
        off = int(c.poss_id.max()) + 1
        chances.append(c)
    chances = pd.concat(chances, ignore_index=True)
    d = pd.read_parquet(os.path.join(data, "design.parquet"))
    dt = d[d.season <= TUNE[1]]
    league = {k: np.full((1, 2), dt[k + "_n"].sum() / dt[k + "_d"].sum()) for k in S.RATE_NAMES}
    const = F.fit_halves(F.fit(chances), chances, league)
    del chances

    g, rates = load(data)
    keep = g.season.between(*TUNE).to_numpy()
    g = g[keep].reset_index(drop=True)
    rates = {k: v[keep] for k, v in rates.items()}
    fta = d.set_index(["game_id", "is_home"]).ft_pct_d
    fta = np.c_[fta.reindex([(i, True) for i in g.game_id]), fta.reindex([(i, False) for i in g.game_id])]
    reg, h1 = g[["home_reg", "away_reg"]].to_numpy(float), g[["home_1h", "away_1h"]].to_numpy(float)
    poss, pace = g.poss.to_numpy(), rates["pace"].mean(1)
    pace_a = float((poss - pace).mean())

    r = MU.clip_rates(rates)
    comp = MU.analytic_ppp(r, const)
    W = np.sqrt(np.repeat(poss, 2))
    A = np.c_[np.ones(2 * len(g)), rates["ppp"].ravel(), comp.ravel(),
              (np.where(g.neutral, 0., 1.)[:, None] * [.5, -.5]).ravel()]
    a, w, w_comp, site = np.linalg.lstsq(A * W[:, None], (reg / poss[:, None]).ravel() * W, rcond=None)[0]
    cal = {"ppp_a": float(a), "w": float(w), "w_comp": float(w_comp), "site": float(site), "pace_a": pace_a, "analytic_gap": 0., "stretch": 1.,
           "gp_edges": GP_EDGES, "var_common": [0.] * 6, "var_edge": [0.] * 6, "var_common_mismatch": 0., "var_edge_mismatch": 0.}
    gp = g[["gp_home", "gp_away"]].min(axis=1).to_numpy()
    mean = (cal["ppp_a"] + cal["w"] * rates["ppp"] + cal["w_comp"] * comp
            + site * np.where(g.neutral, 0., 1.)[:, None] * [.5, -.5]) * (pace + pace_a)[:, None]
    mar, tot = mean[:, :1] - mean[:, 1:], mean.sum(1, keepdims=True)
    e_reg, e_h1 = (np.c_[resid(y[:, 0], np.c_[mar, tot]), resid(y[:, 1], np.c_[mar, tot])] for y in (reg, h1))
    xf = np.c_[mar, tot, rates["dfoul"]]
    e_fta = np.c_[resid(fta[:, 0], xf), resid(fta[:, 1], xf)]
    e_poss = resid(poss, pace[:, None]) * .967                 # agreement of the possession count with the box score

    # Reference games: both teams well measured, no mismatch. Every other game adds rating uncertainty.
    ref = np.flatnonzero((gp >= GP_EDGES[-1]) & (np.abs(mar[:, 0]) < 12))
    want = {k: float(v) for k, v in moments(e_h1[ref], e_reg[ref], e_poss[ref], e_fta[ref]).items()}
    pick = np.random.default_rng(2).choice(ref, min(n_games, len(ref)), replace=False)
    # starting values only (they save iterations); the moment match below decides
    const["sd"], const["chase"], base, log = {"tempo": .0348, "foul": .149}, .0096, .0134, []
    for it in range(4):
        cal["tempo"] = MU.fit_tempo(MU.clip_rates({k: v[pick] for k, v in rates.items()}), const, n=60)
        inp = MU.inputs(rates, const, cal, gp, g.neutral)
        inp["sd_common"] = np.full(len(g), np.sqrt(base))
        got, m = simulate_all(inp, pick, const, n, 100)
        gap_t, gap_p = float((reg[pick] - m[:, :2]).sum(1).mean()), float((poss[pick] - m[:, 2]).mean())
        log.append({"it": it, "gap_total": gap_t, "gap_poss": gap_p, "gap_1h": float((h1[pick] - m[:, 3:]).sum(1).mean()),
                    "margin_slope": float(np.polyfit(m[:, 0] - m[:, 1], reg[pick, 0] - reg[pick, 1], 1)[0]),
                    **{k: [float(got[k]), want[k]] for k in want}, "var_common": base, "chase": const["chase"], **const["sd"]})
        print(json.dumps({k: np.round(v, 4).tolist() for k, v in log[-1].items()}), flush=True)
        if it == 3:
            break
        cal["analytic_gap"] += gap_t / 2 / 67.7
        cal["pace_a"] += gap_p
        sd = const["sd"]
        sd["tempo"] = float(np.sqrt(max(sd["tempo"] ** 2 + (want["var_poss"] - got["var_poss"]) / 67.7 ** 2, 0)))
        sd["foul"] = float(np.sqrt(max(sd["foul"] ** 2 + .7 * (want["cov_fta"] - got["cov_fta"]) / 17. ** 2, 0)))
        base = max(base + .8 * (want["var_total"] - got["var_total"]) / 3600., 0.)
        const["chase"] = float(max(const["chase"] + .8 * (got["var_margin"] - want["var_margin"]) / 11000., 0.))

    # How much variance a make shift adds, then what each group of games needs.
    test, unit = dict(inp), .15 ** 2
    test["sd_edge"] = np.full(len(g), .15)
    per_edge = (simulate_all(test, pick, const, n, 100)[0]["var_margin"] - got["var_margin"]) / unit
    test = dict(inp, sd_common=np.full(len(g), np.sqrt(base + unit)))
    per_common = (simulate_all(test, pick, const, n, 100)[0]["var_total"] - got["var_total"]) / unit
    b = np.searchsorted(GP_EDGES, gp, side="right") - 1
    A = np.c_[(b[:, None] == np.arange(6)).astype(float), np.maximum(np.abs(mar[:, 0]) - 12, 0)]
    for name, y, per, r0, floor in (("var_edge", e_reg[:, 0] - e_reg[:, 1], per_edge, got["var_margin"], 0.),
                                    ("var_common", e_reg.sum(1), per_common, got["var_total"], base)):
        q = np.linalg.lstsq(A, y ** 2, rcond=None)[0]
        cal[name] = [float(max(floor + (v - r0) / per, 0.)) for v in q[:6]]
        cal[name + "_mismatch"] = float(max(q[6] / per, 0.))
    # level check over all tuning games; the pace and scoring offsets are set there
    pick = np.random.default_rng(3).choice(len(g), min(4 * n_games, len(g)), replace=False)
    for _ in range(3):
        got, m = simulate_all(MU.inputs(rates, const, cal, gp, g.neutral), pick, const, n // 2, 900)
        gap_t, gap_p = float((reg[pick] - m[:, :2]).sum(1).mean()), float((poss[pick] - m[:, 2]).mean())
        e = moments(e_h1[pick], e_reg[pick], e_poss[pick], e_fta[pick])
        log.append({"it": "all", "gap_total": gap_t, "gap_poss": gap_p, "gap_1h": float((h1[pick] - m[:, 3:]).sum(1).mean()),
                    "margin_slope": float(np.polyfit(m[:, 0] - m[:, 1], reg[pick, 0] - reg[pick, 1], 1)[0]),
                    "gap_margin": float((reg[pick, 0] - reg[pick, 1] - m[:, 0] + m[:, 1]).mean()),
                    **{k: [float(got[k]), float(e[k])] for k in want}})
        print(json.dumps({k: np.round(v, 4).tolist() if k != "it" else v for k, v in log[-1].items()}), flush=True)
        cal["analytic_gap"] += gap_t / 2 / 67.7
        cal["pace_a"] += gap_p
        cal["stretch"] *= log[-1]["margin_slope"]
        cal["site"] += log[-1]["gap_margin"] / (1 - g.neutral[pick].mean()) / 67.7
    print(json.dumps({k: v for k, v in cal.items()}))
    const["cal"] = cal
    const["_note"] = "PAPER / 0u. Fitted on seasons 2022-2025 only (calibrate.py)."
    with open(out, "w") as f:
        json.dump(const, f)
    with open(out.replace(".json", "_fit_log.json"), "w") as f:
        json.dump(log, f, indent=0)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--data", required=True)
    a.add_argument("--out", required=True)
    b = a.parse_args()
    main(b.data, b.out)
