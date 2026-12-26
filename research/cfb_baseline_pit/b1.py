#!/usr/bin/env python3
"""CFB-B1: point-in-time league scoring baseline (RESEARCH ONLY, PAPER / 0u).

The frozen model adds a fixed league mean `LG_PPG = 28.0` points per team to every projection
(`models/cfb/sportsedge_cfb_model.py`, both the matchup and the ratings path). B1 replaces it with
the mean points per team of completed **FBS-vs-FBS** games that kicked off in the `days` before
the prediction time. Fallbacks, in order: season to date (FBS-vs-FBS, before the prediction) when
the window has fewer than `min_games`; the previous season's regular-season FBS-vs-FBS mean (only
from a games file whose rows all precede the prediction); otherwise refuse (B1Refused). It never
falls back to 28.

Scope: this module is the baseline component only. Full B1 projections need point-in-time CFBD
advanced stats (endWeek = W - 1), which are not on disk and may not be fetched (CFBD calls are
barred), so the evaluation in `evaluate()` measures the bias of the baseline term `2 * LG` against
realised totals, not the full model. C431-A (`research/cfb_bias`) is untouched and still governs
CFB totals; B1 is a separate, research-only challenger.
"""
import argparse, datetime as dt, hashlib, json, math, os, re, sys
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

FIXED_LG = 28.0
GRID_DAYS = (14, 21, 28, 35, None)       # None = season to date
MIN_GAMES = 100
SCORE_WEEKS = (4, 12)                    # the C431-A diagnosis window (CI run 44938348354)
SEED, N_BOOT = 20261226, 10000


class B1Refused(ValueError):
    pass


def _utc(v):
    t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise B1Refused("B1_TIMESTAMP_REQUIRES_OFFSET")
    return t.astimezone(dt.timezone.utc)


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def fbs_completed(games):
    """FBS-vs-FBS completed games with finite scores, one per id. Duplicate ids or a completed
    game without a finite score refuse; nothing is dropped silently."""
    out = {}
    for g in games:
        if g.get("homeClassification") != "fbs" or g.get("awayClassification") != "fbs" or not g.get("completed"):
            continue
        gid = g.get("id")
        if gid in (None, "") or str(gid) in out:
            raise B1Refused("B1_GAME_ID_MISSING_OR_DUPLICATE")
        if not (_finite(g.get("homePoints")) and _finite(g.get("awayPoints"))):
            raise B1Refused(f"B1_COMPLETED_GAME_WITHOUT_SCORE:{gid}")
        if g["homePoints"] < 0 or g["awayPoints"] < 0:
            raise B1Refused(f"B1_NEGATIVE_SCORE:{gid}")
        out[str(gid)] = g
    return list(out.values())


def league_ppg(games, prediction_utc, season, days, prev_season_games=None, min_games=MIN_GAMES):
    """(points per team, provenance). Only games that kicked off strictly before the prediction."""
    cut = _utc(prediction_utc)
    cur = [g for g in fbs_completed(games) if g.get("season") == season and _utc(g["startDate"]) < cut]
    if days is not None:
        lo = cut - dt.timedelta(days=days)
        win = [g for g in cur if _utc(g["startDate"]) >= lo]
        if len(win) >= min_games:
            return mean((g["homePoints"] + g["awayPoints"]) / 2 for g in win), {"source": f"last_{days}d", "n": len(win)}
    if len(cur) >= min_games:
        return mean((g["homePoints"] + g["awayPoints"]) / 2 for g in cur), {"source": "season_to_date", "n": len(cur)}
    if prev_season_games:
        prev = [g for g in fbs_completed(prev_season_games) if g.get("season") == season - 1
                and g.get("seasonType") == "regular"]
        if any(_utc(g["startDate"]) >= cut for g in prev):
            raise B1Refused("B1_PREVIOUS_SEASON_ROW_AFTER_PREDICTION")
        if len(prev) >= min_games:
            return mean((g["homePoints"] + g["awayPoints"]) / 2 for g in prev), {"source": "previous_season", "n": len(prev)}
    raise B1Refused("B1_HISTORY_SHORT")


def apply_to_projection(proj, lg_new, lg_old=FIXED_LG):
    """Shift a frozen projection's team points by (lg_new - lg_old) each. Exact for the matchup-only
    path; on the ratings path the ratings share is also scaled by tempo (tempo_scale), so this is
    the first-order shift. Margin and spread are unchanged."""
    if not (_finite(lg_new) and 5.0 <= lg_new <= 60.0):
        raise B1Refused("B1_LEAGUE_PPG_OUT_OF_RANGE")
    d = lg_new - lg_old
    ph, pa = max(proj["pts_home"] + d, 3.0), max(proj["pts_away"] + d, 3.0)
    return {**proj, "pts_home": ph, "pts_away": pa, "total": ph + pa, "margin": ph - pa,
            "b1_league_ppg": lg_new, "b1_shift_per_team": d}


# ---------------------------------------------------------------- component evaluation
def kickoff_groups(season_games):
    """Per (season, week) of regular-season FBS-vs-FBS games: prediction time = first kickoff of the week."""
    wk = defaultdict(list)
    for g in fbs_completed(season_games):
        if g.get("seasonType") == "regular" and g.get("week") is not None:
            wk[int(g["week"])].append(g)
    return {w: (min(_utc(g["startDate"]) for g in gs), gs) for w, gs in sorted(wk.items())}


def component_rows(season, games, prev_games, days, weeks=SCORE_WEEKS):
    """One row per scored game: realised total and 2*LG for fixed 28 and B1(days); week cluster."""
    rows = []
    for w, (first_ko, gs) in kickoff_groups(games).items():
        if not (weeks[0] <= w <= weeks[1]):
            continue
        lg, prov = league_ppg(games, first_ko.isoformat(), season, days, prev_games)
        for g in gs:
            rows.append({"season": season, "week": w, "id": str(g["id"]), "actual": g["homePoints"] + g["awayPoints"],
                         "fixed": 2 * FIXED_LG, "b1": 2 * lg, "source": prov["source"]})
    return rows


def cluster_boot(rows, f, reps=N_BOOT, seed=SEED):
    by = defaultdict(list)
    for r in rows:
        by[(r["season"], r["week"])].append(f(r))
    keys = sorted(by); s = np.array([sum(by[k]) for k in keys]); n = np.array([len(by[k]) for k in keys])
    rng = np.random.default_rng(seed); idx = rng.integers(0, len(keys), (reps, len(keys)))
    bs = s[idx].sum(1) / n[idx].sum(1)
    return {"mean": round(float(s.sum() / n.sum()), 3), "ci95": [round(float(np.percentile(bs, 2.5)), 3),
            round(float(np.percentile(bs, 97.5)), 3)], "n": int(n.sum()), "clusters": len(keys)}


def week_mse(rows, key):
    by = defaultdict(list)
    for r in rows:
        by[(r["season"], r["week"])].append(r)
    return float(np.mean([(np.mean([r[key] for r in v]) - np.mean([r["actual"] for r in v])) ** 2 for v in by.values()]))


def choose_days(fit_rows_by_days):
    """Smallest mean squared weekly error of 2*LG vs the week's mean realised total; ties to the longer window."""
    order = sorted(fit_rows_by_days, key=lambda d: (round(week_mse(fit_rows_by_days[d], "b1"), 9), -(d or 10 ** 6)))
    return order[0]


def dk_total_bias(rows, lines):
    """Mean (DK total - actual) on the same rows, aggregate only (no price or line is written)."""
    dk = {}
    for l in lines:
        q = [x for x in l.get("lines") or [] if x.get("provider") == "DraftKings" and _finite(x.get("overUnder"))]
        if q:
            dk[str(l["id"])] = float(q[0]["overUnder"])
    q = [r for r in rows if r["id"] in dk]
    return cluster_boot(q, lambda r: dk[r["id"]] - r["actual"]) if q else {"n": 0, "status": "NO_PRICE"}


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("cmd", choices=["fit", "score"])
    a.add_argument("--games-dir", required=True)
    a.add_argument("--fit-seasons", nargs="+", type=int, default=[2023, 2024, 2025])
    a.add_argument("--holdout-season", type=int, default=2026)
    a.add_argument("--prereg"); a.add_argument("--params"); a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    load = lambda kind, y: json.load(open(os.path.join(x.games_dir, f"{kind}_{y}.json")))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if x.cmd == "fit":
        if x.holdout_season in x.fit_seasons:
            raise SystemExit("LEAKAGE: hold-out season in fit seasons")
        byd = {d: [r for y in x.fit_seasons for r in component_rows(y, load("games", y), load("games", y - 1)
                                                                    if os.path.exists(os.path.join(x.games_dir, f"games_{y-1}.json")) else None, d)]
               for d in GRID_DAYS}
        best = choose_days(byd)
        res = {"label": "CFB_B1_FIT_PAPER_0U", "generated_utc": stamp, "fit_seasons": x.fit_seasons, "days": best,
               "grid_week_mse": {str(d): round(week_mse(v, "b1"), 4) for d, v in byd.items()},
               "fixed_week_mse": round(week_mse(byd[best], "fixed"), 4),
               "fit_bias_b1_minus_actual": cluster_boot(byd[best], lambda r: r["b1"] - r["actual"]),
               "fit_bias_fixed_minus_actual": cluster_boot(byd[best], lambda r: r["fixed"] - r["actual"]),
               "sources_sha256": {f"games_{y}.json": sha(os.path.join(x.games_dir, f"games_{y}.json"))
                                  for y in sorted(set(x.fit_seasons) | {min(x.fit_seasons) - 1})
                                  if os.path.exists(os.path.join(x.games_dir, f"games_{y}.json"))}}
    else:
        m = re.search(r"params sha256: `([0-9a-f]{64})`", open(x.prereg).read())
        if not m or m.group(1) != sha(x.params):
            raise SystemExit("PARAMS_NOT_PREREGISTERED")
        p = json.load(open(x.params)); y = x.holdout_season
        rows = component_rows(y, load("games", y), load("games", y - 1), p["days"])
        res = {"label": "CFB_B1_HOLDOUT_BASELINE_COMPONENT_ONLY_PAPER_0U", "generated_utc": stamp, "season": y,
               "days": p["days"], "params_sha256": sha(x.params),
               "games_sha256": sha(os.path.join(x.games_dir, f"games_{y}.json")),
               "bias_b1_minus_actual": cluster_boot(rows, lambda r: r["b1"] - r["actual"]),
               "bias_fixed_minus_actual": cluster_boot(rows, lambda r: r["fixed"] - r["actual"]),
               "paired_b1_minus_fixed": cluster_boot(rows, lambda r: r["b1"] - r["fixed"]),
               "dk_total_minus_actual": dk_total_bias(rows, load("lines", y)),
               "sources": dict(Counter(r["source"] for r in rows))}
        res["abs_bias_reduction_fixed_minus_b1"] = round(abs(res["bias_fixed_minus_actual"]["mean"]) - abs(res["bias_b1_minus_actual"]["mean"]), 3)
    json.dump(res, open(x.out, "w"), indent=1, sort_keys=True)
    print(x.out)


if __name__ == "__main__":
    main()
