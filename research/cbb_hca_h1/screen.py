"""CBB-H1 design screen (TEST_PLAN.md): venue-blind ridge replica, baseline (in-sample HCA) vs H1
(out-of-sample HCA). PAPER / 0u.

Inputs are private CBBD captures (games/teams box scores and lines) for one season. Output is
aggregate metrics and counts only, no prices or lines.

    python research/cbb_hca_h1/screen.py --boxes BOXES.json --lines LINES.json \
        --first-window 2025-11-24 --holdout-start 2026-01-15 --out REPORT.json
"""
import argparse, importlib.util, json, math, os, sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h1 as H1  # noqa: E402

# cbb_pace_p1/screen.py (load_games), loaded under its own name: both files are called screen.py.
_spec = importlib.util.spec_from_file_location(
    "cbb_pace_p1_screen", os.path.join(os.path.dirname(HERE), "cbb_pace_p1", "screen.py"))
P1S = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(P1S)

LAMBDA, STEP_DAYS, MIN_TEAM_GAMES, SEED, N_BOOT, MARGIN_SD = 3.0, 4, 3, 20261221, 2000, 12.5
DK = "Draft Kings"


def fit_venue_blind(train, lam=LAMBDA):
    """Ridge replica, points per 100 = mu + O_team + D_opp (no HCA column)."""
    teams = sorted({t for g in train for t in (g["h"], g["a"])})
    ix = {t: i for i, t in enumerate(teams)}; T = len(teams)
    X = np.zeros((2 * len(train), 2 * T + 1)); y = np.zeros(2 * len(train))
    for k, g in enumerate(train):
        for j, (o, d, pts) in enumerate(((g["h"], g["a"], g["hp"]), (g["a"], g["h"], g["ap"]))):
            r = 2 * k + j
            X[r, ix[o]] = 1; X[r, T + ix[d]] = 1; X[r, 2 * T] = 1
            y[r] = pts / g["poss"] * 100
    R = np.eye(2 * T + 1) * lam; R[2 * T, 2 * T] = 0
    return ix, T, np.linalg.solve(X.T @ X + R, X.T @ y)


def neutral_margin(model, g, poss):
    ix, T, b = model
    if g["h"] not in ix or g["a"] not in ix:
        return None
    eh = b[ix[g["h"]]] + b[T + ix[g["a"]]]; ea = b[ix[g["a"]]] + b[T + ix[g["h"]]]
    return float((eh - ea) * poss / 100)


def ml_lines(lines):
    out = {}
    for g in lines:
        q = [x for x in g.get("lines") or [] if x.get("provider") == DK]
        if q and q[0].get("homeMoneyline") is not None and q[0].get("awayMoneyline") is not None:
            out[g["gameId"]] = (q[0]["homeMoneyline"], q[0]["awayMoneyline"])
    return out


def implied(odds):
    o = float(odds)
    if abs(o) < 100:
        raise ValueError("invalid American odds")
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def run(games, first_window, holdout_start, last_day, mls=None):
    mls = mls or {}
    cache = {}
    res = H1.oos_residuals(games, fit_venue_blind, neutral_margin, anchor=first_window,
                           step=STEP_DAYS, cache=cache)
    rows, hcas, thin, d = [], [], 0, first_window
    while d <= last_day:
        di = d.isoformat(); end = (d + timedelta(days=STEP_DAYS)).isoformat()
        train = [g for g in games if g["day"] < di]
        test = [g for g in games if di <= g["day"] < end]
        if train and test:
            m = cache.get(di) or fit_venue_blind(train)
            cache[di] = m
            ins = [(g["hp"] - g["ap"]) - neutral_margin(m, g, g["poss"]) for g in train if g["neutral"] is False]
            h_base = float(np.mean(ins)) if len(ins) >= H1.MIN_HCA_GAMES else None
            h_h1 = H1.hca_h1(res, d)
            hcas.append({"freeze": di, "base": h_base, "h1": h_h1})
            pace = defaultdict(list)
            for g in train:
                pace[g["h"]].append(g["poss"]); pace[g["a"]].append(g["poss"])
            lp = float(np.mean([g["poss"] for g in train]))
            for g in test:
                if min(len(pace[g["h"]]), len(pace[g["a"]])) < MIN_TEAM_GAMES:
                    continue
                poss = np.mean(pace[g["h"]]) * np.mean(pace[g["a"]]) / lp
                nm = neutral_margin(m, g, poss)
                if nm is None:
                    continue
                if g["neutral"] is False and (h_base is None or h_h1 is None):
                    thin += 1
                    continue
                hb, hh = (0.0, 0.0) if g["neutral"] else (h_base, h_h1)
                rows.append({"g": g, "base": nm + hb, "h1": nm + hh, "ml": mls.get(g["id"])})
        d += timedelta(days=STEP_DAYS)
    fit = [r for r in rows if r["g"]["day"] < holdout_start.isoformat()]
    hold = [r for r in rows if r["g"]["day"] >= holdout_start.isoformat()]
    return fit, hold, hcas, thin, len(res)


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _ll(p, y):
    p = min(max(p, 1e-12), 1 - 1e-12)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def _slope(x, y, rng):
    b = float(np.polyfit(x, y, 1)[0]); bs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(x), len(x)); bs.append(np.polyfit(x[i], y[i], 1)[0])
    return {"slope": round(b, 4), "ci95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)]}


def reads(rows):
    rng = np.random.default_rng(SEED)
    nn = [r for r in rows if r["g"]["neutral"] is False]
    act = np.array([r["g"]["hp"] - r["g"]["ap"] for r in nn], float)
    out = {"n_non_neutral": len(nn)}
    for arm in ("base", "h1"):
        p = np.array([r[arm] for r in nn])
        out[arm] = {"home_margin_bias": round(float(np.mean(act - p)), 3),
                    "margin_mae": round(float(np.mean(np.abs(act - p))), 3)}
    q = [r for r in nn if r["g"]["dk"]]
    a = np.array([r["g"]["hp"] - r["g"]["ap"] for r in q], float)
    sp = np.array([r["g"]["dk"][0] for r in q], float); dkm = -sp
    out["with_dk_spread"] = len(q)
    out["dk"] = {"home_margin_bias": round(float(np.mean(a - dkm)), 3), "margin_mae": round(float(np.mean(np.abs(a - dkm))), 3)}
    cov = a + sp != 0
    yc = (a + sp > 0)[cov].astype(float)
    out["cover"] = {"n_no_push": int(cov.sum()), "dk_reference": "NO_PRICE:SPREAD_VIG_ASSUMED_SYMMETRIC",
                    "dk_logloss": round(math.log(2), 4), "dk_brier": 0.25}
    for arm in ("base", "h1"):
        m = np.array([r[arm] for r in q])
        pc = [_phi(x / MARGIN_SD) for x in (m + sp)[cov]]
        out[arm].update(margin_mae_dk_games=round(float(np.mean(np.abs(a - m))), 3),
                        home_margin_bias_dk_games=round(float(np.mean(a - m)), 3),
                        model_minus_dk_margin=round(float(np.mean(m - dkm)), 3),
                        cover_logloss=round(float(np.mean([_ll(p, y) for p, y in zip(pc, yc)])), 4),
                        cover_brier=round(float(np.mean([(p - y) ** 2 for p, y in zip(pc, yc)])), 4),
                        signal_margin=_slope(m - dkm, a - dkm, rng))
    w = [r for r in nn if r["ml"] and r["g"]["hp"] != r["g"]["ap"]]
    yw = [1.0 if r["g"]["hp"] > r["g"]["ap"] else 0.0 for r in w]
    pdk = []
    for r in w:
        ih, ia = implied(r["ml"][0]), implied(r["ml"][1]); pdk.append(ih / (ih + ia))
    out["moneyline"] = {"n": len(w), "dk_novig_logloss": round(float(np.mean([_ll(p, y) for p, y in zip(pdk, yw)])), 4),
                        "dk_novig_brier": round(float(np.mean([(p - y) ** 2 for p, y in zip(pdk, yw)])), 4)}
    for arm in ("base", "h1"):
        pm = [_phi(r[arm] / MARGIN_SD) for r in w]
        out["moneyline"][arm] = {"logloss": round(float(np.mean([_ll(p, y) for p, y in zip(pm, yw)])), 4),
                                 "brier": round(float(np.mean([(p - y) ** 2 for p, y in zip(pm, yw)])), 4)}
    return out


def verdict(r):
    b, h = r["base"], r["h1"]
    ok = abs(h["home_margin_bias"]) <= 0.5 and h["margin_mae"] <= b["margin_mae"]
    return "SURVIVES_TO_FORWARD_WINDOW" if ok else "KILLED"


def _hca_summary(hcas, lo, hi):
    out = {}
    for arm in ("base", "h1"):
        v = [h[arm] for h in hcas if lo <= h["freeze"] < hi and h[arm] is not None]
        out[arm] = {"n_freezes": len(v), "mean": round(float(np.mean(v)), 3) if v else None,
                    "first": round(v[0], 3) if v else None, "last": round(v[-1], 3) if v else None,
                    "min": round(min(v), 3) if v else None, "max": round(max(v), 3) if v else None}
    return out


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--boxes", required=True); a.add_argument("--lines", required=True)
    a.add_argument("--first-window", required=True); a.add_argument("--holdout-start", required=True)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    lines = json.load(open(x.lines))
    games = P1S.load_games(json.load(open(x.boxes)), lines)
    last = date.fromisoformat(max(g["day"] for g in games))
    fw, hs = date.fromisoformat(x.first_window), date.fromisoformat(x.holdout_start)
    fit, hold, hcas, thin, n_res = run(games, fw, hs, last, ml_lines(lines))
    rep = {"label": "CBB_H1_DESIGN_SCREEN_PAPER_0U", "games_loaded": len(games), "oos_residuals": n_res,
           "skipped_hca_thin": thin,
           "fit_split": reads(fit), "holdout": reads(hold),
           "hca_by_freeze_fit": _hca_summary(hcas, "", hs.isoformat()),
           "hca_by_freeze_holdout": _hca_summary(hcas, hs.isoformat(), "9999"),
           "params": {"lambda": LAMBDA, "step_days": STEP_DAYS, "min_hca_games": H1.MIN_HCA_GAMES,
                      "min_team_games": MIN_TEAM_GAMES, "margin_sd": MARGIN_SD, "seed": SEED, "n_boot": N_BOOT},
           "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    rep["verdict"] = verdict(rep["holdout"])
    with open(x.out, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    print(rep["verdict"])


if __name__ == "__main__":
    main()
