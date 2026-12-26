"""TT-K test (PREREG_ttk.md): key-weighted team-score PMF vs normal baseline, FG and 1H. PAPER/0u.

usage: python3 ttk_test.py GAMES_CSV ESPN_HALVES_JSON OUT_JSON
"""
import datetime as dt
import hashlib
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from statistics import NormalDist

HERE = Path(__file__).resolve().parent
NFL = HERE.parents[1] / "models" / "nfl"
sys.path[:0] = [str(NFL / "game_model_r2"), str(NFL)]
import nfl_game_model as G  # noqa: E402
from runit_nfl import R2_CFG  # noqa: E402

N = NormalDist()
DIST = json.loads((NFL / "game_model_r2" / "dist.json").read_text())
SD_FG = math.sqrt((DIST["sd_margin_fit_2016_2020"] ** 2 + DIST["sd_total_fit_2016_2020"] ** 2) / 4)
SD_H1 = 9.5 / math.sqrt(2)
KMAX, MIN_COUNT, REPS, SEED = 70, 20, 2000, 20261220
BAND = {"FG": 4, "1H": 3}
ESPN_ALIAS = {"WSH": "WAS", "LAR": "LA"}


def walk_forward(games_csv, seasons):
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
                out.append(dict(season=s, away=g["away_team"], home=g["home_team"], ph=max(0.0, p["home"]),
                                pa=max(0.0, p["away"]), ah=g["home_score"], aa=g["away_score"]))
    return out


def base_pmf(mu, sd):
    c = [N.cdf((k + .5 - mu) / sd) for k in range(KMAX + 1)]
    p = [c[0]] + [c[k] - c[k - 1] for k in range(1, KMAX + 1)]
    p[-1] += 1 - c[-1]
    return p


def fit_weights(samples, sd):
    cnt, exp = Counter(), [0.0] * (KMAX + 1)
    for mu, y in samples:
        cnt[min(y, KMAX)] += 1
        for k, v in enumerate(base_pmf(mu, sd)):
            exp[k] += v
    return [cnt[k] / exp[k] if cnt[k] >= MIN_COUNT and exp[k] > 0 else 1.0 for k in range(KMAX + 1)]


def k_pmf(mu, sd, w):
    p = [a * b for a, b in zip(base_pmf(mu, sd), w)]
    t = sum(p)
    return [x / t for x in p]


def game_scores(pmf_fn, mu, y, band):
    """(brier sum, line count, -log p(y)) for one team-game."""
    p = pmf_fn(mu)
    tail = [0.0] * (KMAX + 2)
    for k in range(KMAX, -1, -1):
        tail[k] = tail[k + 1] + p[k]
    b = n = 0
    for L in (x + .5 for x in range(0, KMAX)):
        if abs(L - mu) <= band:
            q = tail[int(L + .5)]          # P(score > L) = P(score >= L + 0.5)
            b += (q - (y > L)) ** 2
            n += 1
    return b, n, -math.log(max(p[min(y, KMAX)], 1e-12))


def evaluate(test_games, sd, w, band):
    per = []
    for team_pairs in test_games:          # one entry per game: [(mu, y), (mu, y)]
        acc = [0.0] * 6
        for mu, y in team_pairs:
            b0, n0, l0 = game_scores(lambda m: base_pmf(m, sd), mu, y, band)
            b1, _, l1 = game_scores(lambda m: k_pmf(m, sd, w), mu, y, band)
            for i, v in enumerate((b0, b1, n0, l0, l1, 1)):
                acc[i] += v
        if acc[2]:
            per.append(acc)
    tot = [sum(a[i] for a in per) for i in range(6)]
    gain = (tot[0] - tot[1]) / tot[2]
    rng = random.Random(SEED)
    boots = []
    for _ in range(REPS):
        s = [per[rng.randrange(len(per))] for _ in per]
        boots.append((sum(a[0] for a in s) - sum(a[1] for a in s)) / sum(a[2] for a in s))
    boots.sort()
    lo, hi = boots[int(.025 * REPS)], boots[int(.975 * REPS) - 1]
    return dict(n_games=len(per), n_line_evals=int(tot[2]), brier_baseline=tot[0] / tot[2], brier_ttk=tot[1] / tot[2],
                brier_gain=gain, ci95=[lo, hi], verdict="PASS" if lo > 0 else "FAIL",
                logloss_baseline=tot[3] / tot[5], logloss_ttk=tot[4] / tot[5])


def main(games_csv, halves_json, out):
    wf = walk_forward(games_csv, set(range(2016, 2027)))
    halves = {}
    for e in json.loads(Path(halves_json).read_text()):
        key = (e["season"], ESPN_ALIAS.get(e["away"], e["away"]), ESPN_ALIAS.get(e["home"], e["home"]), e["fa"], e["fh"])
        halves.setdefault(key, e)
    fg = {"dev": [], "test": []}
    h1 = {"dev": [], "test": []}
    for r in wf:
        part = "dev" if r["season"] <= 2021 else "test"
        fg[part].append([(r["ph"], r["ah"]), (r["pa"], r["aa"])])
        e = halves.get((r["season"], r["away"], r["home"], r["aa"], r["ah"]))
        if e and r["season"] >= 2018:
            h1[part].append([(.5 * r["ph"], e["h1h"]), (.5 * r["pa"], e["h1a"])])
    res = {"status": "RESEARCH_ONLY_PAPER_0U", "prereg": "research/nfl_team_totals/PREREG_ttk.md",
           "inputs": {"games_csv_sha256": hashlib.sha256(Path(games_csv).read_bytes()).hexdigest(),
                      "espn_halves_sha256": hashlib.sha256(Path(halves_json).read_bytes()).hexdigest()},
           "sd": {"FG": SD_FG, "1H": SD_H1}}
    for name, d, sd in (("FG", fg, SD_FG), ("1H", h1, SD_H1)):
        w = fit_weights([t for g in d["dev"] for t in g], sd)
        res[name] = dict(n_dev_games=len(d["dev"]),
                         weights={k: round(v, 4) for k, v in enumerate(w) if v != 1.0},
                         test=evaluate(d["test"], sd, w, BAND[name]))
    Path(out).write_text(json.dumps(res, indent=1))
    for name in ("FG", "1H"):
        t = res[name]["test"]
        print(name, res[name]["n_dev_games"], "dev games |", {k: (round(v, 5) if isinstance(v, float) else v) for k, v in t.items()})


if __name__ == "__main__":
    main(*sys.argv[1:4])
