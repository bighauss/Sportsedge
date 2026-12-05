"""NFL segment hunt with a sealed time holdout. PAPER / 0u / NON_COUNTED. Exploratory, not adoption.

Data: nflverse games.csv (closing spread/total with both-side prices; book chain not individually verified).
PROTOCOL (fixed in this file before any holdout row is read):
  1. Cell family = CELLS below: one bet side x one condition. Pushes return 0 and count in n.
  2. DISCOVERY = seasons 2006-2018. A cell SURVIVES discovery iff n >= 150, ROI > 0 and the 95% CI
     (season-week clustered bootstrap, 2000 reps, seed 20261205) has lower bound > 0.
  3. `discover` writes the survivor list; it is committed BEFORE `holdout` is run.
  4. HOLDOUT = seasons 2019-2025, survivors only. With k survivors, a cell is CONFIRMED-FOR-FORWARD-TEST iff
     holdout ROI > 0 and the one-sided (1 - 0.05/k) clustered-bootstrap lower bound > 0.
     Anything else is reported as DID_NOT_REPLICATE. Confirmed cells become preregistered forward tests on 2026+.
"""
import argparse, json, random, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import payout  # noqa: E402 (frozen, read-only)

DISCOVERY, HOLDOUT = range(2006, 2019), range(2019, 2026)
SEED, REPS = 20261205, 2000


def bets(g):
    """Expand each graded game into its four bettable sides with outcome return at the captured price."""
    out = []
    for r in g.itertuples(index=False):
        margin, total = r.result, r.total  # nflverse: result = home - away
        hc = margin - r.spread_line  # nflverse: spread_line > 0 = home favoured by that many; home covers if hc > 0
        base = dict(season=r.season, week=r.week, cluster=f"{r.season}-{r.week:02d}", month=r.gameday[5:7],
                    div=bool(r.div_game), roof=r.roof, game_type=r.game_type, weekday=r.weekday,
                    spread=r.spread_line, total_line=r.total_line, rest_diff=(r.home_rest - r.away_rest))
        fav_home = r.spread_line > 0
        for side, won, price in (("home", hc > 0, r.home_spread_odds), ("away", hc < 0, r.away_spread_odds)):
            ret = 0.0 if hc == 0 else (payout(price) if won else -1.0)
            fav = (side == "home") == fav_home if r.spread_line != 0 else None
            out.append(dict(base, market="spread", side=side, fav=fav, ret=ret))
        tc = total - r.total_line
        for side, won, price in (("over", tc > 0, r.over_odds), ("under", tc < 0, r.under_odds)):
            ret = 0.0 if tc == 0 else (payout(price) if won else -1.0)
            out.append(dict(base, market="total", side=side, fav=None, ret=ret))
    return out


def _abs_bucket(x):
    a = abs(x)
    return "0-3" if a <= 3 else "3.5-7" if a <= 7 else "7.5-10" if a <= 10 else "10.5+"


def _tot_bucket(x):
    return "<41" if x < 41 else "41-47" if x <= 47 else ">47"


CONDITIONS = {
    "all": lambda b: "all",
    "line_size": lambda b: _abs_bucket(b["spread"]),
    "total_size": lambda b: _tot_bucket(b["total_line"]),
    "month": lambda b: {"09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec", "01": "Jan", "02": "Jan"}.get(b["month"], "other"),
    "division": lambda b: "div" if b["div"] else "nondiv",
    "roof": lambda b: "indoor" if b["roof"] in ("dome", "closed") else "outdoor" if b["roof"] == "outdoors" else "retractable_open",
    "playoff": lambda b: "regular" if b["game_type"] == "REG" else "playoff",
    "primetime": lambda b: "sunday" if b["weekday"] == "Sunday" else "non_sunday",
    "rest_edge": lambda b: "home_more_rest" if b["rest_diff"] >= 3 else "away_more_rest" if b["rest_diff"] <= -3 else "even",
}
SIDES = {
    "spread_home": lambda b: b["market"] == "spread" and b["side"] == "home",
    "spread_away": lambda b: b["market"] == "spread" and b["side"] == "away",
    "spread_fav": lambda b: b["market"] == "spread" and b["fav"] is True,
    "spread_dog": lambda b: b["market"] == "spread" and b["fav"] is False,
    "spread_home_dog": lambda b: b["market"] == "spread" and b["side"] == "home" and b["fav"] is False,
    "spread_away_dog": lambda b: b["market"] == "spread" and b["side"] == "away" and b["fav"] is False,
    "total_over": lambda b: b["market"] == "total" and b["side"] == "over",
    "total_under": lambda b: b["market"] == "total" and b["side"] == "under",
}


def cells(rows):
    out = defaultdict(list)
    for b in rows:
        for s, sf in SIDES.items():
            if not sf(b):
                continue
            for c, cf in CONDITIONS.items():
                out[f"{s}|{c}={cf(b)}"].append(b)
    return out


def boot_lb(rows, q):
    by = defaultdict(list)
    for b in rows:
        by[b["cluster"]].append(b["ret"])
    keys = sorted(by)
    rng = random.Random(SEED)
    stats = []
    for _ in range(REPS):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        stats.append(mean(pool))
    stats.sort()
    return stats[int(q * REPS)], stats[min(REPS - 1, int((1 - q) * REPS))]


def summarize(rows):
    w = sum(1 for b in rows if b["ret"] > 0); l = sum(1 for b in rows if b["ret"] < 0)
    return dict(n=len(rows), record=f"{w}-{l}-{len(rows) - w - l}", roi=round(mean(b["ret"] for b in rows), 4))


def load(path):
    g = pd.read_csv(path)
    need = ["result", "total", "spread_line", "total_line", "home_spread_odds", "away_spread_odds", "over_odds", "under_odds"]
    g = g.dropna(subset=need)
    return g


def discover(path):
    g = load(path)
    rows = bets(g[g.season.isin(DISCOVERY)])
    res, survivors = {}, []
    for name, rs in sorted(cells(rows).items()):
        s = summarize(rs)
        if s["n"] >= 150:
            lo, hi = boot_lb(rs, 0.025)
            s["ci95"] = [round(lo, 4), round(hi, 4)]
            if s["roi"] > 0 and lo > 0:
                survivors.append(name)
        res[name] = s
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="DISCOVERY_2006_2018", n_bets=len(rows),
                cells_tested=sum(1 for v in res.values() if "ci95" in v), survivors=survivors, cells=res)


def holdout(path, survivors):
    g = load(path)
    rows = bets(g[g.season.isin(HOLDOUT)])
    allc = cells(rows)
    k = max(1, len(survivors))
    out = {}
    for name in survivors:
        rs = allc.get(name, [])
        s = summarize(rs) if rs else dict(n=0)
        if rs:
            lo, _ = boot_lb(rs, 0.05 / k)
            s["one_sided_lb"] = round(lo, 4)
            s["verdict"] = "CONFIRMED_FOR_FORWARD_TEST" if s["roi"] > 0 and lo > 0 else "DID_NOT_REPLICATE"
        out[name] = s
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="HOLDOUT_2019_2025", k=k, alpha_each=0.05 / k, cells=out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=["discover", "holdout"])
    ap.add_argument("--games", required=True)
    ap.add_argument("--survivors")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = discover(a.games) if a.phase == "discover" else holdout(a.games, json.loads(Path(a.survivors).read_text())["survivors"])
    Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "cells"}, indent=1))
