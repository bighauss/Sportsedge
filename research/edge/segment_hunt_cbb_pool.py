"""CBB graded-pool segment hunt with a sealed time holdout. PAPER / 0u / NON_COUNTED. Exploratory only.

Input: Rocky's graded_pool.csv (Drive 1ikHW0T7CuP2D6MMvDM5cuzPIHs8Z1ywU, #57 c7438426226), sha256 recorded in output.
PROTOCOL (fixed in this file before the first run):
  * Scope: CBB only. Rows whose game names an NBA team are excluded and counted (NBA is out of scope).
  * DISCOVERY = dates <= 2026-11-18 (Gate D era). HOLDOUT = dates >= 2026-11-30 (cards Nov 30 - Dec 3).
  * Cells = market group x one dimension value (see DIMS). Returns are the pool's own `units` (pushes = 0).
    Model-vs-market gap cannot be screened: discovery rows have no market_p. Team-total role (dog/fav)
    cannot be screened: the pool rows carry no spread. Both are stated, not imputed.
  * A cell SURVIVES discovery iff n >= 40, ROI > 0, and the 95% game-clustered bootstrap
    (2000 reps, seed 20261205) lower bound > 0.
  * `discover` writes survivors; that file is committed BEFORE `holdout` runs.
  * HOLDOUT: k survivors; CONFIRMED_FOR_FORWARD_TEST iff ROI > 0 and one-sided (1 - 0.05/k) lower bound > 0.
  * Separately reported (not a test): the market baseline on holdout rows with market_p, i.e. mean Brier of
    model_p vs market_p on the picked side.
"""
import argparse, hashlib, json, random, re
from collections import defaultdict
from pathlib import Path
from statistics import mean

import pandas as pd

SEED, REPS = 20261205, 2000
SPLIT_DISC, SPLIT_HOLD = "2026-11-18", "2026-11-30"
NBA = re.compile(r"\b(?:Bucks|Bulls|Lakers|Celtics|Knicks|Nets|Heat|Warriors|Suns|Nuggets|Clippers|Mavericks|Rockets|"
                 r"Spurs|Thunder|Jazz|Kings|Pelicans|Grizzlies|Timberwolves|Trail Blazers|Hawks|Hornets|Magic|"
                 r"Wizards|Pistons|Cavaliers|Pacers|Raptors|76ers)\b")


def group(f):
    f = {"AWAY_TT": "TEAM_TOTAL", "HOME_TT": "TEAM_TOTAL", "1H_AWAY_TT": "1H_TEAM_TOTAL", "1H_HOME_TT": "1H_TEAM_TOTAL"}.get(f, f)
    return f


def _n(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("state", "st").replace("saint", "st"))


def parse(r):
    pick = re.sub(r"^(1H|1Q) ", "", re.sub(r" \(doubted\)$", "", r.pick))
    fam = group(r.family)
    ou = "over" if " Over " in f" {pick} " else "under" if " Under " in f" {pick} " else None
    away, home = (r.game.split(" @ ") + [""])[:2]
    team = None
    if fam.endswith("TEAM_TOTAL"):
        team = pick.split(" Over ")[0].split(" Under ")[0]
    elif pick.endswith(" ML"):  # also catches an ML pick filed under SPREAD (1 row); role then from price
        team = pick[:-3]
    elif fam.endswith("SPREAD"):
        team = pick.rsplit(" ", 1)[0]
    elif fam.endswith("ML"):
        team = pick[:-3]
    venue = None
    if team:
        t = _n(team)
        venue = "home" if t and (t in _n(home) or _n(home) in t) else "away" if t and (t in _n(away) or _n(away) in t) else "unmatched"
    role = None
    if fam.endswith("SPREAD") and not pick.endswith(" ML"):
        line = float(pick.rsplit(" ", 1)[1])
        role = "dog" if line > 0 else "fav" if line < 0 else "pick"
    elif fam.endswith("ML") or pick.endswith(" ML"):
        role = "dog" if r.price > 0 else "fav"
    mp = r.model_p
    return dict(fam=fam, ou=ou, venue=venue, role=role, price="plus" if r.price > 0 else "minus",
                bucket=r.bucket, model_p=("<.55" if mp < .55 else ".55-.60" if mp < .60 else ".60-.65" if mp < .65 else ">=.65"))


DIMS = ("all", "ou", "venue", "role", "price", "bucket", "model_p", "venue_x_ou")


def cells(df):
    out = defaultdict(list)
    for r in df.itertuples(index=False):
        p = parse(r)
        rec = dict(ret=float(r.units), cluster=f"{r.date}|{r.game}", outcome=r.outcome)
        for d in DIMS:
            if d == "all":
                v = "all"
            elif d == "venue_x_ou":
                v = f"{p['venue']}_{p['ou']}" if p["venue"] and p["ou"] else None
            else:
                v = p[d]
            if v is not None:
                out[f"{p['fam']}|{d}={v}"].append(rec)
                out[f"ANY|{d}={v}"].append(rec)
    return out


def boot(rows, q):
    by = defaultdict(list)
    for b in rows:
        by[b["cluster"]].append(b["ret"])
    keys = sorted(by)
    rng = random.Random(SEED)
    st = sorted(mean([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]) for _ in range(REPS))
    return st[int(q * REPS)], st[min(REPS - 1, int((1 - q) * REPS))]


def summ(rows):
    w = sum(b["outcome"] == "WIN" for b in rows); l = sum(b["outcome"] == "LOSS" for b in rows)
    return dict(n=len(rows), record=f"{w}-{l}-{len(rows) - w - l}", roi=round(mean(b["ret"] for b in rows), 4))


def load(path):
    df = pd.read_csv(path)
    nba = df.game.str.contains(NBA)
    return df[~nba], int(nba.sum()), hashlib.sha256(Path(path).read_bytes()).hexdigest()


def discover(path):
    df, nba, sha = load(path)
    d = df[df.date <= SPLIT_DISC]
    res, surv = {}, []
    for k, rs in sorted(cells(d).items()):
        s = summ(rs)
        if s["n"] >= 40:
            lo, hi = boot(rs, 0.025)
            s["ci95"] = [round(lo, 4), round(hi, 4)]
            if s["roi"] > 0 and lo > 0:
                surv.append(k)
        res[k] = s
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="DISCOVERY_<=2026-11-18", pool_sha256=sha, nba_rows_excluded=nba,
                n_rows=len(d), cells_tested=sum("ci95" in v for v in res.values()), survivors=surv, cells=res)


def holdout(path, surv):
    df, nba, sha = load(path)
    h = df[df.date >= SPLIT_HOLD]
    allc = cells(h)
    k = max(1, len(surv))
    out = {}
    for name in surv:
        rs = allc.get(name, [])
        s = summ(rs) if rs else dict(n=0, verdict="NO_HOLDOUT_ROWS")
        if rs:
            lo, _ = boot(rs, 0.05 / k)
            s["one_sided_lb"] = round(lo, 4)
            s["verdict"] = "CONFIRMED_FOR_FORWARD_TEST" if s["roi"] > 0 and lo > 0 else "DID_NOT_REPLICATE"
        out[name] = s
    m = h.dropna(subset=["market_p"])
    y = (m.outcome == "WIN").astype(float)
    base = dict(n=len(m), brier_model=round(float(((m.model_p - y) ** 2).mean()), 4),
                brier_market=round(float(((m.market_p - y) ** 2).mean()), 4), excluded_no_market_p=int(h.market_p.isna().sum()))
    return dict(status="RESEARCH_ONLY_PAPER_0U", phase="HOLDOUT_>=2026-11-30", pool_sha256=sha, nba_rows_excluded=nba,
                n_rows=len(h), k=k, alpha_each=0.05 / k, cells=out, market_baseline_holdout=base,
                holdout_all=summ(cells(h)["ANY|all=all"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=["discover", "holdout"]); ap.add_argument("--pool", required=True)
    ap.add_argument("--survivors"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = discover(a.pool) if a.phase == "discover" else holdout(a.pool, json.loads(Path(a.survivors).read_text())["survivors"])
    Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "cells"}, indent=1))
