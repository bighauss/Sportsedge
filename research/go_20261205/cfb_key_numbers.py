"""CFB key numbers 3 and 7 backtest (owner GO Dec 5 2026). PAPER / 0u / NON_COUNTED. Research only.

Follows research/go_20261205/PREREGISTRATION.md item 2. Inputs: free public cfbfastR-data schedules and
betting parquet (paths on the command line, SHA-256 recorded). No production runner, SD, rating, HFA,
rest or blend change. The frozen engine is imported read-only for POWER_V1 de-vig.
"""
import argparse, hashlib, json, math, random, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, pstdev

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied  # noqa: E402  (frozen, read-only)

TRAIN = range(2018, 2023)
TEST = range(2023, 2026)
W_GRID = [round(0.05 * i, 2) for i in range(31)]
NEAR_KEY = {2.5, 3.0, 3.5, 6.5, 7.0, 7.5}
SPAN = 120
SEED = 20261205
BOOK_PREF = ("DraftKings",)


def ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def pmf(mu, sd, w3=0.0, w7=0.0):
    """Integer margin pmf on [-SPAN, SPAN]; zero bin removed (CFB has no ties); |m|=3,7 boosted."""
    p = {}
    for m in range(-SPAN, SPAN + 1):
        if m == 0:
            continue
        v = ncdf((m + 0.5 - mu) / sd) - ncdf((m - 0.5 - mu) / sd)
        if abs(m) == 3:
            v *= 1 + w3
        elif abs(m) == 7:
            v *= 1 + w7
        p[m] = v
    z = sum(p.values())
    return {m: v / z for m, v in p.items()}


def cover_prob(dist, home_spread):
    """P(home covers | no push) where home covers iff margin + spread > 0."""
    win = sum(v for m, v in dist.items() if m + home_spread > 0)
    push = sum(v for m, v in dist.items() if m + home_spread == 0)
    return win / (1 - push) if push < 1 else 0.5


def win_prob(dist):
    return sum(v for m, v in dist.items() if m > 0)


def cluster_bootstrap(by, reps=2000, seed=SEED, level=0.95):
    keys = sorted(by)
    if len(keys) < 5:
        raise ValueError("FEWER_THAN_5_CLUSTERS")
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        s = c = 0
        for _k in keys:
            v = by[keys[rng.randrange(len(keys))]]
            s += sum(v); c += len(v)
        stats.append(s / c)
    stats.sort()
    tot = sum(sum(v) for v in by.values()); cnt = sum(len(v) for v in by.values())
    return dict(mean=round(tot / cnt, 6), lo=round(stats[int((1 - level) / 2 * reps)], 6),
                hi=round(stats[int((1 + level) / 2 * reps) - 1], 6), level=level, clusters=len(keys), n=cnt)


def ols(x, y):
    """y = a + b*x1 + c*x2 by normal equations (two regressors)."""
    n = len(y)
    s = [[0.0] * 3 for _ in range(3)]; t = [0.0] * 3
    for (x1, x2), yy in zip(x, y):
        v = (1.0, x1, x2)
        for i in range(3):
            t[i] += v[i] * yy
            for j in range(3):
                s[i][j] += v[i] * v[j]
    # Gaussian elimination
    for i in range(3):
        piv = s[i][i]
        if abs(piv) < 1e-12:
            raise ValueError("SINGULAR")
        for j in range(i + 1, 3):
            f = s[j][i] / piv
            for k in range(3):
                s[j][k] -= f * s[i][k]
            t[j] -= f * t[i]
    beta = [0.0] * 3
    for i in (2, 1, 0):
        beta[i] = (t[i] - sum(s[i][k] * beta[k] for k in range(i + 1, 3))) / s[i][i]
    return beta


def load(cfbr):
    import pandas as pd
    games = {}
    for s in list(TRAIN) + list(TEST):
        d = pd.read_parquet(Path(cfbr) / "schedules" / "parquet" / f"cfb_schedules_{s}.parquet")
        for r in d.itertuples():
            if r.home_division != "fbs" or r.away_division != "fbs" or not r.completed:
                continue
            if any(v is None or v != v for v in (r.home_points, r.away_points, r.home_pregame_elo, r.away_pregame_elo)):
                continue
            if r.home_points == r.away_points:
                continue
            games[int(r.game_id)] = dict(id=int(r.game_id), season=s, week=f"{s}-{r.season_type}-{int(r.week)}",
                                         neutral=bool(r.neutral_site), home=r.home_team, away=r.away_team,
                                         margin=int(r.home_points - r.away_points),
                                         elo_diff=float(r.home_pregame_elo - r.away_pregame_elo))
    b = pd.read_parquet(Path(cfbr) / "betting" / "parquet" / "cfb_line_odds.parquet")
    b = b[b.game_id.isin(list(games)) & b.market_type.isin(["spread", "money_line"])]
    spreads = defaultdict(lambda: defaultdict(dict)); mls = defaultdict(lambda: defaultdict(dict))
    for r in b.itertuples():
        g = games[int(r.game_id)]
        side = "home" if r.abbr == g["home"] else "away" if r.abbr == g["away"] else None
        if side is None:
            continue
        if r.market_type == "spread" and r.lines == r.lines:
            spreads[g["id"]][r.book][side] = float(r.lines)
        elif r.market_type == "money_line" and r.odds == r.odds:
            mls[g["id"]][r.book][side] = int(r.odds)
    rows, census = [], defaultdict(int)
    for gid, g in games.items():
        books = {bk: v for bk, v in spreads.get(gid, {}).items()
                 if set(v) == {"home", "away"} and math.isclose(v["home"], -v["away"])}
        if not books:
            census["no_two_sided_spread"] += 1
            continue
        pref = [bk for bk in BOOK_PREF if bk in books]
        g = dict(g, spread=books[pref[0]]["home"] if pref else median(v["home"] for v in books.values()),
                 spread_source=pref[0] if pref else "median_of_books")
        mb = {bk: v for bk, v in mls.get(gid, {}).items() if set(v) == {"home", "away"}
              and all(abs(o) >= 100 for o in v.values())}
        if mb:
            bk = next((x for x in BOOK_PREF if x in mb), sorted(mb)[0])
            ph, _ = devig_power(implied(mb[bk]["home"]), implied(mb[bk]["away"]))
            g["ml_market_p_home"], g["ml_book"] = ph, bk
        rows.append(g)
    census["games_with_spread"] = len(rows)
    return rows, dict(census)


def fit_centers(train):
    beta = ols([(r["elo_diff"], 0.0 if r["neutral"] else 1.0) for r in train], [r["margin"] for r in train])
    res_elo = [r["margin"] - (beta[0] + beta[1] * r["elo_diff"] + beta[2] * (0 if r["neutral"] else 1)) for r in train]
    res_mkt = [r["margin"] + r["spread"] for r in train]
    return dict(elo_beta=beta, sd_elo=pstdev(res_elo), sd_mkt=pstdev(res_mkt))


def center(r, arm, f):
    if arm == "elo":
        b = f["elo_beta"]
        return b[0] + b[1] * r["elo_diff"] + b[2] * (0 if r["neutral"] else 1), f["sd_elo"]
    return -r["spread"], f["sd_mkt"]


def fit_w(train, arm, f):
    """Exact MLE over the grid. With base pmf b (zero bin removed), the boosted pmf is
    b(m)(1 + w3[|m|=3] + w7[|m|=7]) / (1 + w3*P3 + w7*P7), so three numbers per game suffice."""
    pre = []
    for r in train:
        mu, sd = center(r, arm, f)
        d = pmf(mu, sd)
        pre.append((math.log(max(1e-300, d.get(r["margin"], 0.0))), abs(r["margin"]),
                    d[3] + d[-3], d[7] + d[-7]))
    best = None
    for w3 in W_GRID:
        for w7 in W_GRID:
            ll = sum(lb + math.log(1 + (w3 if am == 3 else w7 if am == 7 else 0.0)) - math.log(1 + w3 * p3 + w7 * p7)
                     for lb, am, p3, p7 in pre)
            if best is None or ll > best[0] + 1e-9:
                best = (ll, w3, w7)
    return dict(w3=best[1], w7=best[2], train_loglik=round(best[0], 2))


def evaluate(test, arm, f, w):
    out = defaultdict(lambda: defaultdict(list))
    for r in test:
        mu, sd = center(r, arm, f)
        d0, d1 = pmf(mu, sd), pmf(mu, sd, w["w3"], w["w7"])
        near = abs(r["spread"]) in NEAR_KEY
        if r["margin"] + r["spread"] != 0:
            y = 1.0 if r["margin"] + r["spread"] > 0 else 0.0
            p0, p1 = cover_prob(d0, r["spread"]), cover_prob(d1, r["spread"])
            for scope in (("cover_full",) + (("cover_near_key",) if near else ())):
                out[scope]["current"].append(((p0 - y) ** 2, r["week"]))
                out[scope]["key37"].append(((p1 - y) ** 2, r["week"]))
                out[scope]["market_half"].append(((0.5 - y) ** 2, r["week"]))
        y = 1.0 if r["margin"] > 0 else 0.0
        p0, p1 = win_prob(d0), win_prob(d1)
        for scope in (("ml_full",) + (("ml_near_key",) if near else ())):
            out[scope]["current"].append(((p0 - y) ** 2, r["week"]))
            out[scope]["key37"].append(((p1 - y) ** 2, r["week"]))
            if "ml_market_p_home" in r:
                out[scope]["market_novig"].append(((r["ml_market_p_home"] - y) ** 2, r["week"]))
                out[scope]["current_same_rows"].append(((p0 - y) ** 2, r["week"]))
                out[scope]["key37_same_rows"].append(((p1 - y) ** 2, r["week"]))
    res = {}
    for scope, arms in out.items():
        blk = {a: dict(n=len(v), brier=round(mean(x for x, _ in v), 5)) for a, v in arms.items()}
        by = defaultdict(list)
        for (b1, wk), (b0, _) in zip(arms["key37"], arms["current"]):
            by[wk].append(b1 - b0)
        blk["paired_brier_key37_minus_current"] = cluster_bootstrap(by, level=1 - 0.05 / 4)
        blk["improves_on_current"] = blk["paired_brier_key37_minus_current"]["hi"] < 0
        mk = "market_novig" if scope.startswith("ml") else "market_half"
        cur = "key37_same_rows" if scope.startswith("ml") else "key37"
        blk["beats_market"] = blk[cur]["brier"] < blk[mk]["brier"] if arms.get(mk) else "NO_MARKET_ROWS"
        res[scope] = blk
    return res


def run(cfbr):
    rows, census = load(cfbr)
    train = [r for r in rows if r["season"] in TRAIN]
    test = [r for r in rows if r["season"] in TEST]
    f = fit_centers(train)
    freq = lambda rs, k: round(sum(abs(r["margin"]) == k for r in rs) / len(rs), 4)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="research/go_20261205/PREREGISTRATION.md",
               census=census, n_train=len(train), n_test=len(test),
               centers={k: (round(v, 4) if isinstance(v, float) else [round(x, 5) for x in v]) for k, v in f.items()},
               empirical_margin_freq_train={str(k): freq(train, k) for k in (1, 2, 3, 4, 6, 7, 8, 10, 14)},
               note=("'current' = integer Normal margin pmf on a free public center; the operative CFB blend "
                     "(0.30 fit + 0.20 SP+ + 0.50 market) is NOT rebuildable here (CFBD/SP+ unreachable). "
                     "Spread prices are absent in the source, so the cover market baseline is 0.5 (symmetric -110 "
                     "assumed). Line timing (open/close) in the source is unverified."))
    for arm in ("elo", "market_center"):
        w = fit_w(train, arm, f)
        res[f"arm_{arm}"] = dict(weights_frozen_on_train=w, test=evaluate(test, arm, f, w),
                                 tested=arm == "elo")
    res["inputs_sha256"] = {str(p.relative_to(cfbr)): hashlib.sha256(p.read_bytes()).hexdigest() for p in
                            [Path(cfbr) / "betting/parquet/cfb_line_odds.parquet"] +
                            [Path(cfbr) / f"schedules/parquet/cfb_schedules_{s}.parquet" for s in list(TRAIN) + list(TEST)]}
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cfbr", required=True, help="checkout of sportsdataverse/cfbfastR-data")
    ap.add_argument("--out")
    a = ap.parse_args()
    txt = json.dumps(run(a.cfbr), indent=2, sort_keys=True)
    if a.out:
        Path(a.out).write_text(txt + "\n")
    print(txt)
