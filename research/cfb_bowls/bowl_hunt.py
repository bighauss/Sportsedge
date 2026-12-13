"""CFB bowl-season market test with a sealed time holdout. PAPER / 0u, research only, not adoption.

Data (free, public):
  * cfbfastR-data betting/parquet/cfb_line_odds.parquet: closing `lines` per book. Book priority per game:
    PINNACLE > DraftKings/Draft Kings > ESPN Bet > Bovada > consensus. The book used is recorded per game.
  * ESPN scoreboard, seasontype=3 week=1 groups=80 (FBS postseason: bowls + CFP), finals.
  Games are joined on (season, {home id, away id}); CFBD team ids are ESPN ids.

PROTOCOL (fixed in this file before any outcome is read):
  * Sample: every completed FBS postseason game 2006-2025 with a resolvable closing spread (cells 1-6)
    or total (cells 7-10). Pricing exclusions (Tennessee; Illinois college teams) are dropped and counted.
  * Each cell is one bet side at the closing line, graded ATS/OU; pushes are dropped and counted.
    Breakeven is 52.38% (assumed -110 on both sides; the file has no prices for 2020+). This is a stated
    assumption, not a recorded price.
  * CELLS (k = 10): dog_all, fav_all, dog_7plus (|spread| >= 7), dog_under7, fav_14plus, dog_14plus,
    over_all, under_all, under_total_60plus, under_total_below50.
  * DISCOVERY = seasons 2006-2015. SURVIVES iff n >= 100, cover > 0.5238, and the 95% season-clustered
    bootstrap (5000 reps, seed 20261217) lower bound on cover > 0.5238.
  * Survivors are committed BEFORE `holdout` runs. HOLDOUT = 2016-2025. CONFIRMED_FOR_FORWARD_TEST iff
    cover > 0.5238 and the one-sided (1 - 0.05/k) bootstrap lower bound > 0.5238; else DID_NOT_REPLICATE.
  * Output: aggregates only (counts, cover rates, bounds). No prices are written.

  python3 -I bowl_hunt.py discovery|holdout LINES.parquet ESPN_BOWLS_DIR OUT.json [SURVIVORS.json]
"""
import glob, json, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

DISCOVERY, HOLDOUT = range(2006, 2016), range(2016, 2026)
SEED, REPS, BE, K = 20261217, 5000, 0.5238, 10
PRI = {"PINNACLE": 0, "DraftKings": 1, "Draft Kings": 1, "ESPN Bet": 2, "Bovada": 3, "BOVADA & bodog": 3, "consensus": 4}
EXCL = re.compile(r"^tennessee volunteers$|\billinois\b|northwestern|northern illinois|southern illinois|"
                  r"western illinois|eastern illinois|chicago state|loyola chicago", re.I)


def bowls(espn_dir):
    out = {}
    for f in sorted(glob.glob(f"{espn_dir}/bowls_*.json")):
        season = int(re.search(r"(\d{4})", Path(f).name).group(1))
        for e in json.load(open(f))["events"]:
            c = e["competitions"][0]
            if not c["status"]["type"].get("completed"):
                continue
            side = {x["homeAway"]: x for x in c["competitors"]}
            h, a = side["home"], side["away"]
            out[(season, frozenset((int(h["team"]["id"]), int(a["team"]["id"]))))] = dict(
                season=season, hid=int(h["team"]["id"]), aid=int(a["team"]["id"]), hs=float(h["score"]), as_=float(a["score"]),
                names=(h["team"]["displayName"], a["team"]["displayName"]))
    return out


def lines(path, B):
    o = pd.read_parquet(path)
    o = o[o.season.between(2006, 2025) & o.home_team_id.notna() & o.book.isin(PRI) & o.lines.notna()]
    votes = defaultdict(Counter)
    for _, g in o.groupby("game_id"):
        ids = (int(g.home_team_id.iloc[0]), int(g.away_team_id.iloc[0]))
        for ab in set(g.abbr):
            for i in ids:
                votes[ab][i] += 1
    amap = {ab: c.most_common(1)[0][0] for ab, c in votes.items()
            if ab and ab not in ("over", "under") and (len(c) == 1 or c.most_common(2)[0][1] > c.most_common(2)[1][1])}
    games, drop = [], Counter()
    for gid, g in o.groupby("game_id"):
        season = int(g.season.iloc[0]); hid, aid = int(g.home_team_id.iloc[0]), int(g.away_team_id.iloc[0])
        b = B.get((season, frozenset((hid, aid))))
        if b is None:
            continue
        if any(EXCL.search(n) for n in b["names"]):
            drop["OWNER_PRICING_EXCLUSION"] += 1; continue
        rec = dict(season=season)
        for book in sorted(set(g.book), key=PRI.get):
            gb = g[g.book == book]
            sp = gb[gb.market_type == "spread"]
            hrow = sp[sp.abbr.map(amap) == b["hid"]]
            if "spread" not in rec and len(hrow) == 1:
                rec["spread"] = float(hrow.lines.iloc[0]); rec["spread_book"] = book      # line on ESPN home team
            ov = gb[(gb.market_type == "total") & (gb.abbr == "over")]
            if "total" not in rec and len(ov) == 1:
                rec["total"] = float(ov.lines.iloc[0]); rec["total_book"] = book
        if "spread" not in rec and "total" not in rec:
            drop["NO_RESOLVABLE_LINE"] += 1; continue
        rec["margin"] = b["hs"] - b["as_"]; rec["pts"] = b["hs"] + b["as_"]
        games.append(rec)
    return games, drop


def outcome(cell, g):
    """1/0 for a win/loss of the cell's bet, None if the cell does not apply or the bet pushes."""
    if cell.startswith(("dog", "fav")):
        if "spread" not in g or g["spread"] == 0:
            return None
        s = g["spread"]; home_dog = s > 0; size = abs(s)
        if (cell == "dog_7plus" and size < 7) or (cell == "dog_under7" and size >= 7) or \
           (cell in ("fav_14plus", "dog_14plus") and size < 14):
            return None
        cover = g["margin"] + s                       # > 0: home covers
        if cover == 0:
            return None
        home_cov = cover > 0
        dog_cov = home_cov if home_dog else not home_cov
        return float(dog_cov) if cell.startswith("dog") else float(not dog_cov)
    if "total" not in g or g["pts"] == g["total"]:
        return None
    t = g["total"]
    if (cell == "under_total_60plus" and t < 60) or (cell == "under_total_below50" and t >= 50):
        return None
    over = g["pts"] > g["total"]
    return float(over) if cell == "over_all" else float(not over)


CELLS = ["dog_all", "fav_all", "dog_7plus", "dog_under7", "fav_14plus", "dog_14plus",
         "over_all", "under_all", "under_total_60plus", "under_total_below50"]


def score(games, seasons, level):
    by = defaultdict(lambda: defaultdict(list))
    for g in games:
        if g["season"] in seasons:
            for c in CELLS:
                y = outcome(c, g)
                if y is not None:
                    by[c][g["season"]].append(y)
    rng = random.Random(SEED); res = {}
    for c in CELLS:
        ss = sorted(by[c]); ys = [y for s in ss for y in by[c][s]]
        if not ys:
            res[c] = dict(n=0); continue
        boots = []
        for _ in range(REPS):
            pool = [y for s in (rng.choice(ss) for _ in ss) for y in by[c][s]]
            boots.append(sum(pool) / len(pool))
        boots.sort()
        res[c] = dict(n=len(ys), cover=round(sum(ys) / len(ys), 4), lower=round(boots[int((1 - level) * REPS)], 4),
                      roi_at_minus110=round(sum(ys) / len(ys) * (1 + 100 / 110) - 1, 4))
    return res


if __name__ == "__main__":
    phase, lp, ed, out = sys.argv[1:5]
    games, drop = lines(lp, bowls(ed))
    books = Counter(g.get("spread_book") for g in games)
    meta = dict(status="RESEARCH_ONLY_PAPER_0U", phase=phase, games=len(games), dropped=dict(drop), spread_books=dict(books),
                per_season=dict(Counter(g["season"] for g in games)))
    if phase == "discovery":
        r = score(games, DISCOVERY, 0.95)
        meta["cells"] = r
        meta["survivors"] = [c for c, v in r.items() if v.get("n", 0) >= 100 and v["cover"] > BE and v["lower"] > BE]
    else:
        surv = json.load(open(sys.argv[5]))["survivors"]
        r = score(games, HOLDOUT, 1 - 0.05 / K)
        meta["cells"] = r
        meta["verdicts"] = {c: ("CONFIRMED_FOR_FORWARD_TEST" if r[c]["cover"] > BE and r[c]["lower"] > BE else "DID_NOT_REPLICATE")
                            for c in surv}
    Path(out).write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(meta, indent=1))
