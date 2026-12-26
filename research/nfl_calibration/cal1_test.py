"""CAL-1 test (PREREG_cal1.md): linear recalibration of R2 margin and total. PAPER/0u.

usage: python3 cal1_test.py GAMES_CSV OUT_JSON
Closing lines (nflverse spread_line / total_line) are evaluation targets only, never inputs.
"""
import datetime as dt
import hashlib
import json
import math
import random
import sys
from pathlib import Path
from statistics import NormalDist, mean

HERE = Path(__file__).resolve().parent
NFL = HERE.parents[1] / "models" / "nfl"
sys.path[:0] = [str(NFL / "game_model_r2"), str(NFL)]
import nfl_game_model as G  # noqa: E402
from runit_nfl import R2_CFG  # noqa: E402

N = NormalDist()
DIST = json.loads((NFL / "game_model_r2" / "dist.json").read_text())
SD_M, SD_T = DIST["sd_margin_fit_2016_2020"], DIST["sd_total_fit_2016_2020"]
REPS, SEED = 2000, 20261220


def walk_forward(games_csv, seasons):
    """Same refit rule as research/nfl_team_totals/ttk_test.py, keeping closing lines for evaluation."""
    hist = G.qb_change_flags(G.load(games_csv))
    for g in hist:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    out = []
    for s, w in sorted({(g["season"], g["week"]) for g in hist if g["season"] in seasons}):
        wk = [g for g in hist if g["season"] == s and g["week"] == w]
        cut = min(g["day"] for g in wk)
        train = [g for g in hist if g["day"] < cut]
        last = max(g["season"] for g in train)
        m = G.Model(R2_CFG).fit([g for g in train if g["season"] >= last - 3], cut)
        for g in wk:
            p = m.project(g)
            if p is not None:
                hp, ap = max(0.0, p["home"]), max(0.0, p["away"])
                out.append(dict(game_id=g["game_id"], season=s, M=hp - ap, T=hp + ap,
                                yM=g["home_score"] - g["away_score"], yT=g["home_score"] + g["away_score"],
                                close_sp=g["spread_line"], close_tot=g["total_line"]))
    return out


def fit(rows, x, y):
    mx, my = mean(r[x] for r in rows), mean(r[y] for r in rows)
    b = sum((r[x] - mx) * (r[y] - my) for r in rows) / sum((r[x] - mx) ** 2 for r in rows)
    return dict(mean_x=mx, mean_y=my, slope=b)


def apply(c, v):
    return c["mean_y"] + c["slope"] * (v - c["mean_x"])


def boot_mae_gain(base_err, new_err):
    n = len(base_err)
    d = [a - b for a, b in zip(base_err, new_err)]
    rng = random.Random(SEED)
    bs = sorted(mean(d[rng.randrange(n)] for _ in range(n)) for _ in range(REPS))
    return mean(d), [bs[int(.025 * REPS)], bs[int(.975 * REPS) - 1]]


def vs_close(rows, proj_key, y_key, close_key, sd, sign_close):
    """Descriptive: hit rate and log loss against the closing line where |proj - close| >= 2.
    sign_close converts the nflverse line to the projection's scale (spread_line = expected home margin)."""
    hits, n, ll = 0, 0, []
    for r in rows:
        c = r[close_key]
        if c is None:
            continue
        c = sign_close * c
        y = r[y_key]
        if y == c:
            continue
        over = y > c
        p = 1 - N.cdf((c - r[proj_key]) / sd)
        ll.append(-math.log(p if over else 1 - p))
        if abs(r[proj_key] - c) >= 2:
            n += 1
            hits += (r[proj_key] > c) == over
    return dict(n_diff_ge2=n, hit_rate_diff_ge2=hits / n if n else None, logloss_all=mean(ll), n_all=len(ll))


def main(games_csv, out):
    wf = walk_forward(games_csv, set(range(2016, 2027)))
    dev = [r for r in wf if r["season"] <= 2021]
    test = [r for r in wf if r["season"] >= 2022]
    cm, ct = fit(dev, "M", "yM"), fit(dev, "T", "yT")
    for r in test:
        r["M1"], r["T1"] = apply(cm, r["M"]), apply(ct, r["T"])
    res = {"status": "RESEARCH_ONLY_PAPER_0U", "prereg": "research/nfl_calibration/PREREG_cal1.md",
           "games_csv_sha256": hashlib.sha256(Path(games_csv).read_bytes()).hexdigest(),
           "n_dev": len(dev), "n_test": len(test), "fit_margin": cm, "fit_total": ct}
    for name, p0, p1, y in (("margin", "M", "M1", "yM"), ("total", "T", "T1", "yT")):
        e0 = [abs(r[y] - r[p0]) for r in test]
        e1 = [abs(r[y] - r[p1]) for r in test]
        g, ci = boot_mae_gain(e0, e1)
        res[name] = dict(mae_baseline=mean(e0), mae_cal1=mean(e1), mae_gain=g, ci95=ci,
                         verdict="PASS" if ci[0] > 0 else "FAIL")
    # nflverse spread_line: positive = home favoured = expected home margin
    res["vs_close"] = {
        "spread_baseline": vs_close(test, "M", "yM", "close_sp", SD_M, 1),
        "spread_cal1": vs_close(test, "M1", "yM", "close_sp", SD_M, 1),
        "total_baseline": vs_close(test, "T", "yT", "close_tot", SD_T, 1),
        "total_cal1": vs_close(test, "T1", "yT", "close_tot", SD_T, 1),
        "note": "descriptive; consensus closing line from nflverse schedules, not DK, not timestamped"}
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("n_dev", "n_test", "fit_margin", "fit_total", "margin", "total", "vs_close")}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
