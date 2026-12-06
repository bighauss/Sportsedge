"""MC1: DK cross-market consistency (PREREG_nfl_mc1.md + amendment A1). PAPER / 0u.

fitmap : spread -> no-vig home-ML mapping from nflverse 2018-22 closing lines (A1; NFLVERSE_NOT_DRAFTKINGS).
flag   : one DK capture file -> flags (LOCAL, with prices) + public counts (no prices).
score  : LOCAL flags + nflverse games.csv results -> per-family mean(y - p_novig), game-clustered bootstrap.
Capture convention: Spread/Moneyline over_price = HOME, under_price = AWAY; Spread line = HOME spread.
"""
import argparse
import csv
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nfl_leans"))
from leans import abbr, devig_power, implied  # frozen L1 helpers (27868628), read-only use

TT_TOL, ML_TOL, LADDER_TOL = 1.5, 0.04, 0.04
FAMILIES = ("TT_SUM", "ML_SPREAD", "LADDER")


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ A1 mapping
def cmd_fitmap(a):
    rows = [r for r in csv.DictReader(open(a.games)) if r["game_type"] == "REG" and 2018 <= int(r["season"]) <= 2022
            and r["home_moneyline"] and r["away_moneyline"] and r["spread_line"]]
    by = defaultdict(list)
    xs, ys = [], []
    for r in rows:
        s = -float(r["spread_line"])  # DK home spread
        p = devig_power(implied(r["home_moneyline"]), implied(r["away_moneyline"]))
        by[s].append(p); xs.append(s); ys.append(p)
    # logistic fallback: logit p = b0 + b1 s + b2 s^3 (least squares on logits)
    import numpy as np
    X = np.array(xs); Y = np.array(ys)
    A = np.c_[np.ones_like(X), X, X ** 3]
    c, *_ = np.linalg.lstsq(A, np.log(Y / (1 - Y)), rcond=None)
    table = {str(k): round(sum(v) / len(v), 4) for k, v in sorted(by.items()) if len(v) >= a.min_n}
    out = dict(source="nflverse games.csv closing lines 2018-2022 REG (NFLVERSE_NOT_DRAFTKINGS)", n=len(rows),
               min_n=a.min_n, table=table, logistic=[float(x) for x in c])
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(dict(n=len(rows), table_points=len(table), logistic=out["logistic"])))


def map_p(M, s):
    k = str(float(s))
    if k in M["table"]:
        return M["table"][k], "TABLE"
    b0, b1, b2 = M["logistic"]
    return 1 / (1 + math.exp(-(b0 + b1 * s + b2 * s ** 3))), "LOGISTIC"


# ------------------------------------------------------------------ flag
def two_sided(r):
    o, u = r.get("over_price"), r.get("under_price")
    if not o or not u:
        return None
    return devig_power(implied(o), implied(u))


def side_team(token, home, away):
    t = abbr(token)
    if t in (home, away):
        return t
    hits = [x for x in (home, away) if x.startswith(token.strip().upper())]
    return hits[0] if len(hits) == 1 else None


def flag_file(path, M):
    games = defaultdict(list)
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if not r.get("player"):
                games[r["game"]].append(r)
    flags, census = [], Counter()
    for game, rows in games.items():
        if " @ " not in game:
            census["UNPARSEABLE_GAME"] += 1
            continue
        aw, hm = game.split(" @ ")
        home, away = abbr(hm), abbr(aw)
        mk = defaultdict(list)
        for r in rows:
            mk[r["market"]].append(r)
        tot = mk.get("Total", [None])[0]
        spr = mk.get("Spread", [None])[0]
        ml = mk.get("Moneyline", [None])[0]
        # TT_SUM
        tts = {}
        for r in mk.get("Team Total", []):
            t = side_team(r["team"], home, away)
            if t and f(r["line"]) is not None:
                tts[t] = f(r["line"])
        if tot and f(tot["line"]) is not None and len(tts) == 2:
            gap = tts[home] + tts[away] - f(tot["line"])
            census["TT_SUM_EVALUATED"] += 1
            p_over = two_sided(tot)
            if abs(gap) >= TT_TOL and p_over is not None:
                side = "OVER" if gap > 0 else "UNDER"
                flags.append(dict(family="TT_SUM", game=game, home=home, away=away, market="Total",
                                  line=f(tot["line"]), side=side, gap=round(gap, 2),
                                  p_novig=round(p_over if side == "OVER" else 1 - p_over, 4),
                                  price=tot["over_price"] if side == "OVER" else tot["under_price"]))
        else:
            census["TT_SUM_NO_DATA"] += 1
        # ML_SPREAD
        if ml and spr and f(spr["line"]) is not None and two_sided(ml) is not None:
            p_ml = two_sided(ml)
            p_map, how = map_p(M, f(spr["line"]))
            census["ML_SPREAD_EVALUATED"] += 1
            census["ML_SPREAD_MAP_" + how] += 1
            d = p_ml - p_map
            if abs(d) >= ML_TOL:
                side = "AWAY" if d > 0 else "HOME"  # the ML side priced cheap relative to the spread
                flags.append(dict(family="ML_SPREAD", game=game, home=home, away=away, market="Moneyline",
                                  home_spread=f(spr["line"]), side=side, diff=round(d, 4), map=how,
                                  p_novig=round(p_ml if side == "HOME" else 1 - p_ml, 4),
                                  price=ml["over_price"] if side == "HOME" else ml["under_price"]))
        else:
            census["ML_SPREAD_NO_DATA"] += 1
        # LADDER (alternate spreads / totals)
        alts = [m for m in mk if m.lower().startswith("alt") and ("spread" in m.lower() or m.lower().endswith("total"))
                and "team" not in m.lower()]
        if not alts:
            census["LADDER_NO_DATA"] += 1
        for m in alts:
            rungs = sorted(((f(r["line"]), r) for r in mk[m] if f(r["line"]) is not None), key=lambda x: x[0])
            census["LADDER_EVALUATED_MARKETS"] += 1
            ps = [(ln, two_sided(r), r) for ln, r in rungs]
            ps = [x for x in ps if x[1] is not None]
            # over/home side should get less likely as the line rises (totals) or as home spread falls (spreads):
            # P(home covers line L) increases with L; P(over L) decreases with L.
            sign = 1 if "spread" in m.lower() else -1
            for (l1, p1, r1), (l2, p2, r2) in zip(ps, ps[1:]):
                if sign * (p2 - p1) < 0:
                    flags.append(dict(family="LADDER", kind="MONOTONICITY", game=game, home=home, away=away,
                                      market=m, line=l2, side="OVER/HOME", p_novig=round(p2, 4),
                                      price=r2["over_price"]))
            main = spr if "spread" in m.lower() else tot
            if main and f(main["line"]) is not None and two_sided(main) is not None:
                L0 = f(main["line"])
                lo = [x for x in ps if x[0] < L0]
                hi = [x for x in ps if x[0] > L0]
                if lo and hi:
                    (la, pa, _), (lb, pb, _) = lo[-1], hi[0]
                    interp = pa + (pb - pa) * (L0 - la) / (lb - la)
                    pm = two_sided(main)
                    if abs(pm - interp) >= LADDER_TOL:
                        side = "UNDER/AWAY" if pm > interp else "OVER/HOME"
                        flags.append(dict(family="LADDER", kind="MAIN_OFF_LADDER", game=game, home=home,
                                          away=away, market=main["market"], line=L0, side=side,
                                          p_novig=round(pm if side == "OVER/HOME" else 1 - pm, 4),
                                          price=main["over_price"] if side == "OVER/HOME" else main["under_price"]))
    return flags, census


def cmd_flag(a):
    M = json.load(open(a.map))
    flags, census = flag_file(a.capture, M)
    rec = json.load(open(a.receipt)) if a.receipt else {}
    meta = dict(capture=os.path.basename(a.capture), receipt=rec, status="PAPER_0U_MC1")
    json.dump(dict(meta, flags=flags, census=census), open(a.out_local, "w"), indent=1)
    pub = [{k: v for k, v in x.items() if k not in ("price", "p_novig", "diff")} for x in flags]
    json.dump(dict(meta, flag_counts=Counter(x["family"] for x in flags), census=census, flags=pub),
              open(a.out_public, "w"), indent=1)
    print(json.dumps(dict(flag_counts=Counter(x["family"] for x in flags), census=census)))


# ------------------------------------------------------------------ score
def outcome(fl, g):
    hs, as_ = f(g["home_score"]), f(g["away_score"])
    if hs is None or as_ is None:
        return None
    if fl["market"] == "Total" or "total" in fl["market"].lower():
        t = hs + as_
        if t == fl["line"]:
            return "PUSH"
        return int((t > fl["line"]) == fl["side"].startswith("OVER"))
    if fl["market"] == "Moneyline":
        if hs == as_:
            return "PUSH"
        return int((hs > as_) == (fl["side"] == "HOME"))
    m = hs - as_ + fl["line"]  # home covers if margin + home spread > 0
    if m == 0:
        return "PUSH"
    return int((m > 0) == fl["side"].endswith("HOME"))


def cmd_score(a):
    G = {}
    for r in csv.DictReader(open(a.games)):
        if r["season"] == str(a.season):
            G[(abbr(r["home_team"]), abbr(r["away_team"]), r["week"])] = r
    rows = []
    for p in a.flags:
        for fl in json.load(open(p))["flags"]:
            g = G.get((fl["home"], fl["away"], str(a.week)))
            y = outcome(fl, g) if g else None
            rows.append(dict(fl, y=y))
    out = dict(status="MC1_SCORE_PAPER_0U", season=a.season, week=a.week, alpha=round(0.05 / 3, 5), families={})
    for fam in FAMILIES:
        fr = [r for r in rows if r["family"] == fam]
        ok = [r for r in fr if r["y"] in (0, 1)]
        res = dict(n_flagged=len(fr), n_scored=len(ok), n_push=sum(r["y"] == "PUSH" for r in fr),
                   n_unsettled=sum(r["y"] is None for r in fr))
        if ok:
            byg = defaultdict(list)
            for r in ok:
                byg[r["game"]].append(r["y"] - r["p_novig"])
            keys = list(byg)
            mean = sum(sum(v) for v in byg.values()) / len(ok)
            rnd = random.Random(20261206); boots = []
            for _ in range(2000):
                s = [rnd.choice(keys) for _ in keys]
                vals = [x for k in s for x in byg[k]]
                boots.append(sum(vals) / len(vals))
            res.update(mean_y_minus_p=round(mean, 4), p_one_sided=round(sum(b <= 0 for b in boots) / 2000, 4),
                       underpowered=len(ok) < 100)
        out["families"][fam] = res
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(); s = p.add_subparsers(dest="cmd", required=True)
    m = s.add_parser("fitmap"); m.add_argument("--games", required=True); m.add_argument("--min-n", type=int, default=20)
    m.add_argument("--out", required=True)
    fl = s.add_parser("flag"); fl.add_argument("--capture", required=True); fl.add_argument("--receipt")
    fl.add_argument("--map", required=True); fl.add_argument("--out-local", required=True)
    fl.add_argument("--out-public", required=True)
    sc = s.add_parser("score"); sc.add_argument("--flags", nargs="+", required=True)
    sc.add_argument("--games", required=True); sc.add_argument("--season", type=int, required=True)
    sc.add_argument("--week", type=int, required=True); sc.add_argument("--out", required=True)
    a = p.parse_args(argv)
    {"fitmap": cmd_fitmap, "flag": cmd_flag, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
