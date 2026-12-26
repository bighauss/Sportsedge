"""WL1 scorer (PREREG.md, committed before scoring). PAPER / 0u.

python -m research.nfl_props_wl1.score <player_compact dir> <private nfl_prop_rows.json> [--out result.json]
Prints aggregates only; the per-row output (with prices) is written only when --out is given.
"""
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import NormalDist

from research.nfl_player_check.replay import HASHES, forecast
from research.nfl_usage_props.opportunity_pool import GSIS, PoolError

WEEK = {"nfl_props_20261129_morning.csv": (2026, 12), "nfl_props_20261203_primetime_close.csv": (2026, 13)}
MARKETS = {"Receptions", "Receiving Yards", "Rushing Yards", "Rush + Rec Yards",
           "Passing Yards", "Passing TDs", "Pass Attempts", "Completions"}
CV = {"Receiving Yards": .65, "Rushing Yards": .5, "Rush + Rec Yards": .5, "Passing Yards": .28}  # runit_ledger
K = 20.0
W_BLEND = 0.25
EDGE = 0.08
SEED, BOOT = 20261226, 10000


def load(folder):
    rows = []
    for i, digest in enumerate(HASHES, 1):
        p = Path(folder) / f"part_{i:02}.csv"
        if sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError("ARCHIVE_HASH_MISMATCH")
        with p.open(encoding="utf8", newline="") as f:
            for x in csv.DictReader(f):
                if any(not x[a] for a in ("targets", "attempts", "carries")):
                    continue
                n = lambda a: float(x[a] or 0)
                rows.append(dict(team=x["team"], season=int(x["season"]), week=int(x["week"]),
                                 game_id=f'{x["season"]}-{x["week"]}-{x["team"]}',
                                 pid=x["player_id"] or f"unresolved-{len(rows)}", name=x["player_name"], role=x["position"],
                                 snap=float(x["offense_pct"]), tgt=int(x["targets"]), car=int(x["carries"]),
                                 att=int(x["attempts"]), rec=n("receptions"), recyd=n("receiving_yards"),
                                 rushyd=n("rushing_yards"), comp=n("completions"), passyd=n("passing_yards"),
                                 passtd=n("passing_tds")))
    tot = defaultdict(lambda: [0, 0])  # replay-identical team totals per game
    for r in rows:
        t = tot[r["game_id"]]; t[0] += r["att"]; t[1] += r["car"]
    for r in rows:
        r["t_att"], r["t_car"] = tot[r["game_id"]]
    return rows


def norm(s):
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s.lower())
    return re.sub(r"[^a-z. ]", "", s).strip()


def name_match(prop_name, compact_name):
    a, b = norm(prop_name), norm(compact_name)
    if a.replace(".", "").replace(" ", "") == b.replace(".", "").replace(" ", ""):
        return True
    pa, pb = a.replace(".", ". ").split(), b.replace(".", ". ").split()
    if len(pa) < 2 or len(pb) < 2:
        return False
    first_a, last_a = pa[0].rstrip("."), "".join(pa[1:])
    first_b, last_b = pb[0].rstrip("."), "".join(pb[1:])
    if last_a.replace(".", "") != last_b.replace(".", ""):
        return False
    if len(first_a) == 1 or len(first_b) == 1:
        return first_a[0] == first_b[0]
    return first_a == first_b


def team_inputs(rows, team, target):
    """Replay-identical inputs: prior same-season team games (<= 8), roster proxy last 3, totals mean of 8."""
    games = defaultdict(list)
    for r in rows:
        if r["team"] == team and r["season"] == target[0] and r["week"] < target[1]:
            games[r["week"]].append(r)
    past = [games[w] for w in sorted(games)]
    if len(past) < 4:
        return None
    hist = [r for g in past[-8:] for r in g]
    roles = {r["pid"]: r["role"] for g in past[-3:] for r in g if GSIS.fullmatch(r["pid"])}
    totals = {a: sum(sum(r[a] for r in g) for g in past[-8:]) / len(past[-8:]) for a in ("att", "tgt", "car")}
    return hist, roles, totals


def rates(rows, pid, team, target):
    """Shrunk per-opportunity rates from the player's prior <= 8 team games, toward league position means."""
    season, week = target
    prior = [r for r in rows if r["season"] == season and r["week"] < week]
    me = [r for r in prior if r["pid"] == pid]
    tw = sorted({r["week"] for r in prior if r["team"] == team})[-8:]
    mine = [r for r in me if r["team"] == team and r["week"] in tw]
    role = (mine or me)[-1]["role"] if (mine or me) else None
    lg = [r for r in prior if r["role"] == role]

    def shrunk(num, den):
        L = sum(r[num] for r in lg) / max(sum(r[den] for r in lg), 1e-9)
        return (sum(r[num] for r in mine) + K * L) / (sum(r[den] for r in mine) + K)
    return dict(catch=shrunk("rec", "tgt"), ypt=shrunk("recyd", "tgt"), ypc=shrunk("rushyd", "car"),
                comp=shrunk("comp", "att"), ypa=shrunk("passyd", "att"), tdr=shrunk("passtd", "att"))


def pois_over(mu, line):
    k = math.floor(line)  # P(X > line) = 1 - P(X <= floor(line))
    if mu <= 0:
        return 0.0
    cdf, term = 0.0, math.exp(-mu)
    for i in range(k + 1):
        cdf += term
        term *= mu / (i + 1)
    return 1 - cdf


def p_over(market, opp, rt, line):
    tgt, car, att = opp["tgt"], opp["car"], opp["att"]
    if market == "Receptions":
        return pois_over(tgt * rt["catch"], line), tgt * rt["catch"]
    if market == "Pass Attempts":
        return pois_over(att, line), att
    if market == "Completions":
        return pois_over(att * rt["comp"], line), att * rt["comp"]
    if market == "Passing TDs":
        return pois_over(att * rt["tdr"], line), att * rt["tdr"]
    mu = {"Receiving Yards": tgt * rt["ypt"], "Rushing Yards": car * rt["ypc"],
          "Rush + Rec Yards": car * rt["ypc"] + tgt * rt["ypt"], "Passing Yards": att * rt["ypa"]}[market]
    if mu <= 0:
        return 0.0, mu
    return 1 - NormalDist(mu, CV[market] * mu).cdf(line), mu


def ll(p, y):
    p = min(max(p, 1e-15), 1 - 1e-15)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def dec(o):
    o = float(o)
    return 1 + (o / 100 if o > 0 else 100 / -o)


def score(compact, props):
    rows = load(compact)
    counts, out, cache = Counter(), [], {}
    for x in props:
        if x.get("status") != "GRADED" or x["market"] not in MARKETS:
            counts["not_in_scope"] += 1
            continue
        target = WEEK.get(x["capture"])
        if target is None:
            counts["UNKNOWN_CAPTURE"] += 1
            continue
        key = (x["team"], target)
        if key not in cache:
            inp = team_inputs(rows, *key)
            res = None
            if inp:
                hist, roles, totals = inp
                try:
                    res = (forecast(hist, x["team"], target, roles, totals, challenger=True, trend=False), roles)
                except PoolError as e:
                    counts["POOL_" + str(e)] += 1
            cache[key] = res
        res = cache[key]
        if res is None:
            counts["NOT_PROJECTED"] += 1
            continue
        fc, roles = res
        names = {r["pid"]: r["name"] for r in rows if r["pid"] in roles}
        hits = [p for p, n in names.items() if name_match(x["player"], n)]
        if len(hits) != 1:
            counts["NO_MATCH"] += 1
            continue
        pid = hits[0]
        need = {"Receptions": "tgt", "Receiving Yards": "tgt", "Rushing Yards": "car", "Rush + Rec Yards": "car",
                "Passing Yards": "att", "Passing TDs": "att", "Pass Attempts": "att", "Completions": "att"}[x["market"]]
        if need not in fc["supported_fields"].get(pid, ()):
            counts["NOT_PROJECTED"] += 1
            continue
        pm, mu = p_over(x["market"], fc["players"][pid], rates(rows, pid, x["team"], target), float(x["line"]))
        pm = min(max(pm, .01), .99)
        q = float(x["p_market"])
        y = 1.0 if float(x["actual"]) > float(x["line"]) else 0.0
        counts["included"] += 1
        out.append(dict(game=x["game"], market=x["market"], player=x["player"], line=float(x["line"]),
                        over=x["over"], under=x["under"], p_model=pm, mu=mu, p_market=q,
                        p_blend=W_BLEND * pm + (1 - W_BLEND) * q, y=y))
    return counts, out


def summarize(out):
    import numpy as np
    games = sorted({r["game"] for r in out})
    gi = {g: i for i, g in enumerate(games)}
    d_bl = np.zeros(len(games)); d_md = np.zeros(len(games)); n = np.zeros(len(games))
    for r in out:
        i = gi[r["game"]]
        d_bl[i] += ll(r["p_blend"], r["y"]) - ll(r["p_market"], r["y"])
        d_md[i] += ll(r["p_model"], r["y"]) - ll(r["p_market"], r["y"])
        n[i] += 1
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, len(games), (BOOT, len(games)))
    boot = d_bl[idx].sum(1) / n[idx].sum(1)
    lo, hi = np.quantile(boot, [.025, .975])
    brier = lambda k: sum((r[k] - r["y"]) ** 2 for r in out) / len(out)
    per = defaultdict(lambda: [0, 0.0, 0.0])
    for r in out:
        p = per[r["market"]]
        p[0] += 1; p[1] += ll(r["p_blend"], r["y"]) - ll(r["p_market"], r["y"]); p[2] += ll(r["p_model"], r["y"]) - ll(r["p_market"], r["y"])
    bets = []
    for r in out:
        g = r["p_model"] - r["p_market"]
        if abs(g) >= EDGE:
            side_over = g > 0
            win = (r["y"] == 1.0) == side_over
            bets.append((dec(r["over"] if side_over else r["under"]) - 1) if win else -1.0)
    return dict(
        n_rows=len(out), n_games=len(games),
        primary=dict(delta_logloss_blend_minus_market=float(d_bl.sum() / n.sum()),
                     ci95=[float(lo), float(hi)], verdict="PASS" if hi < 0 else "FAIL"),
        secondary=dict(delta_logloss_model_minus_market=float(d_md.sum() / n.sum()),
                       brier=dict(market=brier("p_market"), blend=brier("p_blend"), model=brier("p_model")),
                       per_market={m: dict(n=v[0], d_ll_blend=v[1] / v[0], d_ll_model=v[2] / v[0])
                                   for m, v in sorted(per.items())},
                       edge_rule=dict(threshold=EDGE, n=len(bets), wins=sum(b > 0 for b in bets),
                                      units=round(sum(bets), 3),
                                      roi=round(sum(bets) / len(bets), 4) if bets else None)))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("compact"); ap.add_argument("props"); ap.add_argument("--out")
    a = ap.parse_args()
    counts, out = score(a.compact, json.loads(Path(a.props).read_text()))
    res = dict(label="WL1_EXPLORATORY_PAPER_0U", counts=dict(counts), **summarize(out))
    if a.out:
        Path(a.out).write_text(json.dumps(dict(res, rows=out), indent=1))
    print(json.dumps(res, indent=1))
