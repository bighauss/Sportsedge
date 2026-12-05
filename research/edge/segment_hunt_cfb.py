"""CFB segment hunt with a sealed time holdout. PAPER / 0u / NON_COUNTED. Exploratory, not adoption.

Data: cfbfastR-data `betting/parquet/cfb_line_odds.parquet` (Pinnacle only: one sharp book, both-side prices;
line timing not individually verified) + `schedules/parquet/cfb_schedules_YYYY.parquet` finals.
Prices exist only through 2019 in this file; 2020+ has no spread prices and is EXCLUDED (not assumed -110).
PROTOCOL (fixed in this file before any run):
  * Team side per line row: abbreviation -> team id by majority co-occurrence vote (outcome-free). A game is kept
    only if exactly one Pinnacle row resolves to its home id and one to its away id (spread), and exactly one
    over + one under row exists (total). Every dropped game is counted.
  * Cells = one bet side x one condition (SIDES x CONDITIONS). Pushes return 0 and count in n.
  * DISCOVERY = seasons 2006-2014. SURVIVES iff n >= 150, ROI > 0, 95% (season-week clustered bootstrap,
    2000 reps, seed 20261205) lower bound > 0.
  * Survivors are committed BEFORE `holdout` runs. HOLDOUT = 2015-2019. CONFIRMED_FOR_FORWARD_TEST iff ROI > 0
    and one-sided (1 - 0.05/k) lower bound > 0; else DID_NOT_REPLICATE.
  * Pricing exclusions (Tennessee Volunteers, all Illinois college teams, Hawai'i @ Northern Illinois) are
    excluded from cells and counted.
"""
import argparse, glob, json, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import payout  # noqa: E402 (frozen, read-only)

DISCOVERY, HOLDOUT = range(2006, 2015), range(2015, 2020)
SEED, REPS = 20261205, 2000
EXCL = re.compile(r"^tennessee$|\billinois\b|northwestern|^illinois state$|northern illinois|southern illinois|"
                  r"western illinois|eastern illinois|chicago state|loyola chicago", re.I)
P5 = {"ACC", "Big 12", "Big Ten", "Pac-12", "SEC"}


def load(lines_path, sched_dir):
    o = pd.read_parquet(lines_path)
    o = o[o.season.between(2006, 2019) & o.home_team_id.notna()]
    votes = defaultdict(Counter)
    for _, g in o.groupby("game_id"):
        ids = (int(g.home_team_id.iloc[0]), int(g.away_team_id.iloc[0]))
        for ab in set(g.abbr):
            for i in ids:
                votes[ab][i] += 1
    amap = {}
    for ab, c in votes.items():
        top = c.most_common(2)
        if ab and ab not in ("over", "under") and (len(top) == 1 or top[0][1] > top[1][1]):
            amap[ab] = top[0][0]
    pin = o[o.book == "PINNACLE"]
    sc = pd.concat([pd.read_parquet(f) for f in glob.glob(f"{sched_dir}/cfb_schedules_20*.parquet")]).drop_duplicates("game_id")
    sc = sc[sc.home_points.notna() & sc.season.between(2006, 2019)].set_index("game_id")
    games, dropped = {}, Counter()
    for gid, g in pin.groupby("game_id"):
        if gid not in sc.index:
            dropped["NO_FINAL"] += 1; continue
        s = sc.loc[gid]
        h, a = int(g.home_team_id.iloc[0]), int(g.away_team_id.iloc[0])
        sp = g[g.market_type == "spread"]
        hr, ar = sp[sp.abbr.map(amap) == h], sp[sp.abbr.map(amap) == a]
        to = g[g.market_type == "total"]
        ov, un = to[to.abbr == "over"], to[to.abbr == "under"]
        rec = dict(season=int(s.season), week=int(s.week), cluster=f"{int(s.season)}-{int(s.week):02d}",
                   margin=float(s.home_points - s.away_points), total=float(s.home_points + s.away_points),
                   neutral=bool(s.neutral_site), conf_game=bool(s.conference_game), month=str(s.start_date)[5:7],
                   season_type=s.season_type, home_conf=s.home_conference, away_conf=s.away_conference,
                   excluded=bool(EXCL.search(str(s.home_team)) or EXCL.search(str(s.away_team))))
        if len(hr) == 1 and len(ar) == 1 and pd.notna(hr.odds.iloc[0]) and pd.notna(ar.odds.iloc[0]):
            rec.update(home_line=float(hr.lines.iloc[0]), home_odds=float(hr.odds.iloc[0]), away_odds=float(ar.odds.iloc[0]))
        else:
            dropped["SPREAD_UNRESOLVED"] += 1
        if len(ov) == 1 and len(un) == 1 and pd.notna(ov.odds.iloc[0]) and pd.notna(un.odds.iloc[0]):
            rec.update(total_line=float(ov.lines.iloc[0]), over_odds=float(ov.odds.iloc[0]), under_odds=float(un.odds.iloc[0]))
        else:
            dropped["TOTAL_UNRESOLVED"] += 1
        games[gid] = rec
    return games, dict(dropped)


def bets(games, seasons):
    out, excluded = [], 0
    for g in games.values():
        if g["season"] not in seasons:
            continue
        if g["excluded"]:
            excluded += 1; continue
        if "home_line" in g:
            hc = g["margin"] + g["home_line"]  # home covers if > 0
            fav_home = g["home_line"] < 0
            for side, won, price in (("home", hc > 0, g["home_odds"]), ("away", hc < 0, g["away_odds"])):
                fav = None if g["home_line"] == 0 else (side == "home") == fav_home
                out.append(dict(g, market="spread", side=side, fav=fav, ret=0.0 if hc == 0 else (payout(price) if won else -1.0)))
        if "total_line" in g:
            tc = g["total"] - g["total_line"]
            for side, won, price in (("over", tc > 0, g["over_odds"]), ("under", tc < 0, g["under_odds"])):
                out.append(dict(g, market="total", side=side, fav=None, ret=0.0 if tc == 0 else (payout(price) if won else -1.0)))
    return out, excluded


def _size(x):
    a = abs(x)
    return "0-3" if a <= 3 else "3.5-7" if a <= 7 else "7.5-14" if a <= 14 else "14.5-21" if a <= 21 else "21.5+"


CONDITIONS = {
    "all": lambda b: "all",
    "line_size": lambda b: _size(b["home_line"]) if "home_line" in b else None,
    "total_size": lambda b: ("<45" if b["total_line"] < 45 else "45-55" if b["total_line"] <= 55 else "55-65" if b["total_line"] <= 65 else ">65") if "total_line" in b else None,
    "month": lambda b: {"08": "Sep", "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec", "01": "Jan"}.get(b["month"], "other"),
    "conference_game": lambda b: "conf" if b["conf_game"] else "nonconf",
    "neutral": lambda b: "neutral" if b["neutral"] else "campus",
    "postseason": lambda b: "post" if b["season_type"] == "postseason" else "regular",
    "power_matchup": lambda b: {(True, True): "P5vP5", (False, False): "G5vG5"}.get((b["home_conf"] in P5, b["away_conf"] in P5), "P5vG5"),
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
            if sf(b):
                for c, cf in CONDITIONS.items():
                    v = cf(b)
                    if v is not None:
                        out[f"{s}|{c}={v}"].append(b)
    return out


def boot(rows, q):
    by = defaultdict(list)
    for b in rows:
        by[b["cluster"]].append(b["ret"])
    keys = sorted(by); rng = random.Random(SEED)
    st = sorted(mean([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]) for _ in range(REPS))
    return st[int(q * REPS)], st[min(REPS - 1, int((1 - q) * REPS))]


def summ(rows):
    w = sum(b["ret"] > 0 for b in rows); l = sum(b["ret"] < 0 for b in rows)
    return dict(n=len(rows), record=f"{w}-{l}-{len(rows) - w - l}", roi=round(mean(b["ret"] for b in rows), 4))


def discover(lines, sched):
    games, dropped = load(lines, sched)
    rows, excl = bets(games, DISCOVERY)
    res, surv = {}, []
    for k, rs in sorted(cells(rows).items()):
        s = summ(rs)
        if s["n"] >= 150:
            lo, hi = boot(rs, 0.025); s["ci95"] = [round(lo, 4), round(hi, 4)]
            if s["roi"] > 0 and lo > 0:
                surv.append(k)
        res[k] = s
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="DISCOVERY_2006_2014", games_loaded=len(games), dropped=dropped,
                excluded_games=excl, n_bets=len(rows), cells_tested=sum("ci95" in v for v in res.values()),
                survivors=surv, cells=res)


def holdout(lines, sched, surv):
    games, dropped = load(lines, sched)
    rows, excl = bets(games, HOLDOUT)
    allc = cells(rows); k = max(1, len(surv)); out = {}
    for name in surv:
        rs = allc.get(name, [])
        s = summ(rs) if rs else dict(n=0, verdict="NO_HOLDOUT_ROWS")
        if rs:
            lo, _ = boot(rs, 0.05 / k); s["one_sided_lb"] = round(lo, 4)
            s["verdict"] = "CONFIRMED_FOR_FORWARD_TEST" if s["roi"] > 0 and lo > 0 else "DID_NOT_REPLICATE"
        out[name] = s
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="HOLDOUT_2015_2019", excluded_games=excl, n_bets=len(rows),
                k=k, alpha_each=0.05 / k, cells=out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=["discover", "holdout"])
    ap.add_argument("--lines", required=True); ap.add_argument("--schedules", required=True)
    ap.add_argument("--survivors"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = (discover(a.lines, a.schedules) if a.phase == "discover"
         else holdout(a.lines, a.schedules, json.loads(Path(a.survivors).read_text())["survivors"]))
    Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "cells"}, indent=1))
