"""CBB-P1 design screen (TEST_PLAN.md): point-in-time ridge replica, baseline vs P1 pace. PAPER / 0u.

Inputs are private CBBD captures (games/teams box scores and lines) for one season. Output is
metrics and counts only, no prices or lines.

    python research/cbb_pace_p1/screen.py --boxes BOXES.json --lines LINES.json \
        --first-window 2025-11-24 --holdout-start 2026-01-15 --out REPORT.json
"""
import argparse, json, os, sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p1 as P1  # noqa: E402

LAMBDA, STEP_DAYS, MIN_TEAM_GAMES, SEED, N_BOOT = 3.0, 4, 3, 20261221, 2000
DK = "Draft Kings"


def load_games(boxes, lines):
    """One row per game with both team boxes and possessions. Home/away from the lines feed
    when present, else from the box isHome flag; neutral from the box."""
    orient = {g["gameId"]: (g["homeTeamId"], g["awayTeamId"]) for g in lines}
    dk = {}
    for g in lines:
        q = [x for x in g.get("lines") or [] if x.get("provider") == DK]
        if q and q[0].get("spread") is not None and q[0].get("overUnder") is not None:
            dk[g["gameId"]] = (float(q[0]["spread"]), float(q[0]["overUnder"]))
    by = defaultdict(list)
    for b in boxes:
        by[b["gameId"]].append(b)
    out = []
    for gid, bs in by.items():
        if len(bs) != 2 or {b["teamId"] for b in bs} != {bs[0]["teamId"], bs[1]["teamId"]}:
            continue
        bb = {b["teamId"]: b for b in bs}
        if gid in orient and set(orient[gid]) == set(bb):
            h, a = orient[gid]
        else:
            homes = [t for t, b in bb.items() if b.get("isHome")]
            if len(homes) != 1:
                continue
            h = homes[0]; a = next(t for t in bb if t != h)
        try:
            ph, pa = (float(bb[t]["teamStats"]["possessions"]) for t in (h, a))
            hp, ap = (int(bb[t]["teamStats"]["points"]["total"]) for t in (h, a))
        except (KeyError, TypeError, ValueError):
            continue
        if not (40 <= (ph + pa) / 2 <= 110):
            continue
        tip = bb[h]["startDate"].replace(".000Z", "Z")
        out.append({"id": gid, "tip": tip, "day": tip[:10], "h": h, "a": a, "hp": hp, "ap": ap,
                    "poss": (ph + pa) / 2, "neutral": bool(bb[h].get("neutralSite")), "dk": dk.get(gid)})
    return sorted(out, key=lambda g: (g["tip"], g["id"]))


def fit_ratings(train, lam=LAMBDA):
    teams = sorted({t for g in train for t in (g["h"], g["a"])})
    ix = {t: i for i, t in enumerate(teams)}; T = len(teams)
    X = np.zeros((2 * len(train), 2 * T + 2)); y = np.zeros(2 * len(train))
    for k, g in enumerate(train):
        for j, (o, d, pts, sgn) in enumerate(((g["h"], g["a"], g["hp"], 1), (g["a"], g["h"], g["ap"], -1))):
            r = 2 * k + j
            X[r, ix[o]] = 1; X[r, T + ix[d]] = 1; X[r, 2 * T] = 1
            X[r, 2 * T + 1] = 0 if g["neutral"] else sgn * 0.5
            y[r] = pts / g["poss"] * 100
    R = np.eye(2 * T + 2) * lam; R[2 * T, 2 * T] = R[2 * T + 1, 2 * T + 1] = 0
    beta = np.linalg.solve(X.T @ X + R, X.T @ y)
    return ix, T, beta


def project_window(train, test, freeze_iso):
    ix, T, beta = fit_ratings(train)
    pace = defaultdict(list)
    for g in train:
        pace[g["h"]].append(g["poss"]); pace[g["a"]].append(g["poss"])
    lp = float(np.mean([g["poss"] for g in train]))
    prior = [{"possessions": g["poss"], "tipoff_utc": g["tip"], "final_captured_utc": g["tip"]} for g in train]
    recent = P1.recent_league_pace(prior, freeze_iso)
    rows = []
    for g in test:
        if min(len(pace[g["h"]]), len(pace[g["a"]])) < MIN_TEAM_GAMES or g["h"] not in ix or g["a"] not in ix:
            continue
        poss = np.mean(pace[g["h"]]) * np.mean(pace[g["a"]]) / lp
        hca = 0.0 if g["neutral"] else beta[2 * T + 1] * poss / 100
        eh = beta[ix[g["h"]]] + beta[T + ix[g["a"]]] + beta[2 * T]
        ea = beta[ix[g["a"]]] + beta[T + ix[g["h"]]] + beta[2 * T]
        base = {"home_points": eh * poss / 100 + hca / 2, "away_points": ea * poss / 100 - hca / 2,
                "possessions": poss, "hca_applied": hca}
        base.update(margin=base["home_points"] - base["away_points"], total=base["home_points"] + base["away_points"])
        p1 = P1.rescale(base, lp, recent) if recent else None
        rows.append({"g": g, "base": base, "p1": p1})
    return rows


def run(games, first_window, holdout_start, last_day):
    rows, d = [], first_window
    while d <= last_day:
        end = d + timedelta(days=STEP_DAYS)
        train = [g for g in games if g["day"] < d.isoformat()]
        test = [g for g in games if d.isoformat() <= g["day"] < end.isoformat()]
        if train and test:
            rows += project_window(train, test, d.isoformat() + "T00:00:00Z")
        d = end
    rows = [r for r in rows if r["p1"] is not None]
    fit = [r for r in rows if r["g"]["day"] < holdout_start.isoformat()]
    hold = [r for r in rows if r["g"]["day"] >= holdout_start.isoformat()]
    return fit, hold


def _slope(x, y, rng):
    b = float(np.polyfit(x, y, 1)[0]); bs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(x), len(x)); bs.append(np.polyfit(x[i], y[i], 1)[0])
    return {"slope": round(b, 4), "ci95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)]}


def sds(rows, arm):
    m = [r["g"]["hp"] - r["g"]["ap"] - r[arm]["margin"] for r in rows]
    t = [r["g"]["hp"] + r["g"]["ap"] - r[arm]["total"] for r in rows]
    tm = [r["g"]["hp"] - r[arm]["home_points"] for r in rows] + [r["g"]["ap"] - r[arm]["away_points"] for r in rows]
    return {"margin": round(float(np.std(m, ddof=1)), 3), "total": round(float(np.std(t, ddof=1)), 3),
            "team": round(float(np.std(tm, ddof=1)), 3), "n": len(rows)}


def reads(hold):
    rng = np.random.default_rng(SEED)
    out = {"n_games": len(hold)}
    for arm in ("base", "p1"):
        dp = [r["g"]["poss"] - r[arm]["possessions"] for r in hold]
        dt = [r["g"]["hp"] + r["g"]["ap"] - r[arm]["total"] for r in hold]
        out[arm] = {"poss_bias": round(float(np.mean(dp)), 3), "poss_mae": round(float(np.mean(np.abs(dp))), 3),
                    "total_bias": round(float(np.mean(dt)), 3), "total_mae": round(float(np.mean(np.abs(dt))), 3)}
    q = [r for r in hold if r["g"]["dk"]]
    out["with_dk_close"] = len(q)
    act_t = np.array([r["g"]["hp"] + r["g"]["ap"] for r in q], float)
    act_m = np.array([r["g"]["hp"] - r["g"]["ap"] for r in q], float)
    dk_t = np.array([r["g"]["dk"][1] for r in q]); dk_m = np.array([-r["g"]["dk"][0] for r in q])
    out["dk"] = {"total_mae": round(float(np.mean(np.abs(act_t - dk_t))), 3),
                 "margin_mae": round(float(np.mean(np.abs(act_m - dk_m))), 3),
                 "total_bias": round(float(np.mean(act_t - dk_t)), 3)}
    for arm in ("base", "p1"):
        mt = np.array([r[arm]["total"] for r in q]); mm = np.array([r[arm]["margin"] for r in q])
        out[arm].update(total_mae_dk_games=round(float(np.mean(np.abs(act_t - mt))), 3),
                        margin_mae_dk_games=round(float(np.mean(np.abs(act_m - mm))), 3),
                        model_minus_dk_total=round(float(np.mean(mt - dk_t)), 3),
                        signal_total=_slope(mt - dk_t, act_t - dk_t, rng),
                        signal_margin=_slope(mm - dk_m, act_m - dk_m, rng))
    return out


def verdict(r):
    b, p = r["base"], r["p1"]
    ok = abs(p["poss_bias"]) <= 0.5 and abs(p["poss_bias"]) < abs(b["poss_bias"]) and p["total_mae"] <= b["total_mae"]
    return "SURVIVES_TO_FORWARD_WINDOW" if ok else "KILLED"


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--boxes", required=True); a.add_argument("--lines", required=True)
    a.add_argument("--first-window", required=True); a.add_argument("--holdout-start", required=True)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    games = load_games(json.load(open(x.boxes)), json.load(open(x.lines)))
    last = date.fromisoformat(max(g["day"] for g in games))
    fit, hold = run(games, date.fromisoformat(x.first_window), date.fromisoformat(x.holdout_start), last)
    rep = {"label": "CBB_P1_DESIGN_SCREEN_PAPER_0U", "games_loaded": len(games),
           "fit_split": {"n_games": len(fit), "sd_p1": sds(fit, "p1"), "sd_base": sds(fit, "base")},
           "holdout": reads(hold), "holdout_sd_p1": sds(hold, "p1"),
           "frozen_fixed_sd": {"margin": 12.5, "total": 17.0},
           "params": {"lambda": LAMBDA, "step_days": STEP_DAYS, "recent_days": P1.RECENT_DAYS,
                      "min_recent_games": P1.MIN_RECENT_GAMES, "seed": SEED, "n_boot": N_BOOT},
           "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    rep["verdict"] = verdict(rep["holdout"])
    with open(x.out, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    print(rep["verdict"])


if __name__ == "__main__":
    main()
