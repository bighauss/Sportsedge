"""CBB-R2 screen (TEST_PLAN.md): ridge ratings with a conference level. PAPER / 0u. Metrics only, no lines.

    python research/cbb_ratings_r2/r2.py --boxes BOXES.json --lines LINES.json --out REPORT.json
"""
import argparse, itertools, json, os, sys
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "cbb_pace_p1"))
import p1 as P1  # noqa: E402
import screen as S  # noqa: E402

LAM_TEAM, LAM_CONF = (3.0, 6.0, 12.0, 25.0, 50.0), (0.3, 1.0, 3.0, 10.0)
FIRST_WINDOW, HOLDOUT = date(2025, 11, 24), date(2026, 1, 15)


def conferences(boxes):
    """team id -> conference label; a team without one is its own group."""
    out = {}
    for b in boxes:
        out.setdefault(b["teamId"], b.get("conference") or f"team:{b['teamId']}")
    return out


def normal_equations(train, conf):
    """X'X, X'y and the column index for: team off, team def, conf off, conf def, mu, hca."""
    teams = sorted({t for g in train for t in (g["h"], g["a"])})
    groups = sorted({conf[t] for t in teams}); T, C = len(teams), len(groups)
    ix = {t: i for i, t in enumerate(teams)}; cx = {c: 2 * T + i for i, c in enumerate(groups)}
    n = 2 * T + 2 * C + 2; X = np.zeros((2 * len(train), n)); y = np.zeros(2 * len(train))
    for k, g in enumerate(train):
        for j, (o, d, pts, sgn) in enumerate(((g["h"], g["a"], g["hp"], .5), (g["a"], g["h"], g["ap"], -.5))):
            r = 2 * k + j
            X[r, ix[o]] = X[r, T + ix[d]] = X[r, cx[conf[o]]] = X[r, C + cx[conf[d]]] = X[r, n - 2] = 1
            X[r, n - 1] = 0 if g["neutral"] else sgn
            y[r] = pts / g["poss"] * 100
    return X.T @ X, X.T @ y, ix, cx, T, C


def solve(eq, lam_team, lam_conf):
    """team -> (offence, defence) per 100 with the conference part added, plus mu and hca."""
    A, b, ix, cx, T, C = eq
    beta = np.linalg.solve(A + np.diag([lam_team] * (2 * T) + [lam_conf] * (2 * C) + [0, 0]), b)
    return beta


def project(eq, beta, conf, g, poss):
    _, _, ix, cx, T, C = eq
    off = lambda t: beta[ix[t]] + beta[cx[conf[t]]]
    dfn = lambda t: beta[T + ix[t]] + beta[C + cx[conf[t]]]
    hca = 0.0 if g["neutral"] else beta[-1] * poss / 100
    h = (beta[-2] + off(g["h"]) + dfn(g["a"])) * poss / 100 + hca / 2
    a = (beta[-2] + off(g["a"]) + dfn(g["h"])) * poss / 100 - hca / 2
    return {"home_points": h, "away_points": a, "possessions": poss, "hca_applied": hca, "margin": h - a, "total": h + a}


def run(games, conf, first=FIRST_WINDOW):
    """Rows of S.project_window (same games, same p1 arm) with one extra arm per grid pair."""
    rows, d, last = [], first, date.fromisoformat(max(g["day"] for g in games))
    while d <= last:
        end = d + timedelta(days=S.STEP_DAYS)
        train = [g for g in games if g["day"] < d.isoformat()]
        test = [g for g in games if d.isoformat() <= g["day"] < end.isoformat()]
        if train and test:
            iso = d.isoformat() + "T00:00:00Z"
            new = [r for r in S.project_window(train, test, iso) if r["p1"]]
            eq = normal_equations(train, conf); lp = float(np.mean([g["poss"] for g in train]))
            recent = P1.recent_league_pace([{"possessions": g["poss"], "tipoff_utc": g["tip"],
                                             "final_captured_utc": g["tip"]} for g in train], iso)
            for pair in itertools.product(LAM_TEAM, LAM_CONF):
                beta = solve(eq, *pair)
                for r in new:
                    r[pair] = P1.rescale(project(eq, beta, conf, r["g"], r["base"]["possessions"]), lp, recent)
            rows += new
        d = end
    return rows


def errors(rows, arm, key):
    act = lambda g: g["hp"] - g["ap"] if key == "margin" else g["hp"] + g["ap"]
    return np.array([act(r["g"]) - r[arm][key] for r in rows])


def choose(fit):
    return min(itertools.product(LAM_TEAM, LAM_CONF), key=lambda p: float(np.mean(np.abs(errors(fit, p, "margin")))))


def read(rows, arm, rng):
    q = [r for r in rows if r["g"]["dk"]]; out = {"n": len(rows), "n_dk": len(q)}
    for key, dk in (("margin", lambda g: -g["dk"][0]), ("total", lambda g: g["dk"][1])):
        e, eq = errors(rows, arm, key), errors(q, arm, key)
        line = np.array([dk(r["g"]) for r in q]); model = np.array([r[arm][key] for r in q])
        out[key] = {"bias": round(float(e.mean()), 3), "mae": round(float(np.abs(e).mean()), 3),
                    "mae_dk_games": round(float(np.abs(eq).mean()), 3),
                    "dk_mae": round(float(np.abs(eq + model - line).mean()), 3),
                    "signal": S._slope(model - line, eq + model - line, rng)}
    return out


def paired_ci(rows, arm, base, key, rng):
    d = np.abs(errors(rows, arm, key)) - np.abs(errors(rows, base, key)); days = defaultdict(list)
    for r, x in zip(rows, d):
        days[r["g"]["day"]].append(x)
    s = np.array([[sum(v), len(v)] for v in days.values()], float)
    b = [s[rng.integers(0, len(s), len(s))].sum(0) for _ in range(S.N_BOOT)]
    b = [x / n for x, n in b]
    return {"mean": round(float(d.mean()), 3), "ci95": [round(float(np.percentile(b, p)), 3) for p in (2.5, 97.5)]}


def verdict(p1, r2, paired):
    ok = (r2["margin"]["mae"] <= p1["margin"]["mae"] - 0.20 and paired["ci95"][1] < 0
          and r2["total"]["mae"] <= p1["total"]["mae"] + 0.05)
    return "SURVIVES_TO_FORWARD_WINDOW" if ok else "KILLED"


def main(argv=None):
    a = argparse.ArgumentParser()
    for f in ("--boxes", "--lines", "--out"):
        a.add_argument(f, required=True)
    x = a.parse_args(argv); boxes = json.load(open(x.boxes))
    rows = run(S.load_games(boxes, json.load(open(x.lines))), conferences(boxes))
    fit = [r for r in rows if r["g"]["day"] < HOLDOUT.isoformat()]
    hold = [r for r in rows if r["g"]["day"] >= HOLDOUT.isoformat()]
    pair = choose(fit); rng = np.random.default_rng(S.SEED)
    rep = {"label": "CBB_R2_SCREEN_PAPER_0U", "lam_team": pair[0], "lam_conf": pair[1], "n_fit": len(fit),
           "fit_margin_mae": {"p1": round(float(np.abs(errors(fit, "p1", "margin")).mean()), 3),
                              **{f"{p[0]:g}/{p[1]:g}": round(float(np.abs(errors(fit, p, "margin")).mean()), 3)
                                 for p in itertools.product(LAM_TEAM, LAM_CONF)}},
           "holdout": {"p1": read(hold, "p1", rng), "r2": read(hold, pair, rng),
                       "paired_margin": paired_ci(hold, pair, "p1", "margin", rng),
                       "paired_total": paired_ci(hold, pair, "p1", "total", rng)}}
    h = rep["holdout"]; rep["verdict"] = verdict(h["p1"], h["r2"], h["paired_margin"])
    with open(x.out, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
