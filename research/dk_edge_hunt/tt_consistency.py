"""Outcome-free check: does DK's team total agree with its own game total and spread?
Implied home TT = (total - home_spread)/2; away = (total + home_spread)/2. DK capture rows list the spread for the
HOME team (verified: big home favourites carry negative lines). PAPER / 0u. Reads local captures; writes counts only."""
import argparse, csv, hashlib, json, os, sys
from collections import Counter, defaultdict

TOL = 1.5


def classify(path):
    g = defaultdict(dict)
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            g[r["game"]][(r["market"], r["team"])] = r
    c, swapped_games = Counter(), 0
    for game, d in g.items():
        if ("Total", "") not in d or ("Spread", "") not in d or " @ " not in game:
            continue
        a, h = game.split(" @ ")
        try:
            T, hs = float(d[("Total", "")]["line"]), float(d[("Spread", "")]["line"])
        except ValueError:
            c["UNPARSEABLE"] += 1
            continue
        imp = {h: (T - hs) / 2, a: (T + hs) / 2}
        sw = 0
        for t, o in ((a, h), (h, a)):
            if ("Team Total", t) not in d:
                continue
            v = float(d[("Team Total", t)]["line"])
            if abs(v - imp[t]) < TOL:
                c["CONSISTENT"] += 1
            elif abs(v - imp[o]) < TOL:
                c["TT_FITS_OTHER_SIDE"] += 1
                sw += 1
            else:
                c["INCONSISTENT"] += 1
        swapped_games += sw > 0
    c["GAMES_WITH_SWAP"] = swapped_games
    return dict(c)


def spread_sign_flips(morning, close):
    """Games in both captures with |spread| >= 3 in each: same sign vs flipped. A flip of a 3+ point line between two
    same-day captures means the two files record Spread/Moneyline from different sides (no side column exists)."""
    def load(p):
        out = {}
        with open(p, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["market"] == "Spread" and r["team"] == "":
                    try:
                        out[r["game"]] = float(r["line"])
                    except ValueError:
                        pass
        return out
    m, c = load(morning), load(close)
    k = Counter()
    for g in set(m) & set(c):
        if abs(m[g]) >= 3 and abs(c[g]) >= 3:
            k["SAME_SIGN" if m[g] * c[g] > 0 else "FLIPPED"] += 1
    return dict(k)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("captures", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res, seen = {}, set()
    for p in sorted(a.captures):
        b = os.path.basename(p)
        if b in seen:
            continue
        seen.add(b)
        res[b] = dict(sha256=hashlib.sha256(open(p, "rb").read()).hexdigest(), **classify(p))
    paths = {os.path.basename(p): p for p in a.captures}
    flips = {}
    for b, p in sorted(paths.items()):
        if b.endswith("_close.csv") and b.replace("_close", "_morning") in paths:
            flips[b] = spread_sign_flips(paths[b.replace("_close", "_morning")], p)
    tot = Counter()
    for v in res.values():
        tot.update({k: x for k, x in v.items() if k != "sha256"})
    with open(a.out, "w") as fh:
        json.dump(dict(schema="dk-tt-consistency-v1", tolerance_pts=TOL, outcome_free=True, paper_only=True,
                       totals=dict(tot), files=res, spread_sign_morning_vs_close=flips,
                       note="TT_FITS_OTHER_SIDE in cbb_lines_20261202_close.csv: TT labels match the morning capture; "
                            "the Spread line and Moneyline price columns in that file are recorded from the AWAY side "
                            "(sign flipped vs morning). Capture-convention defect, not a DK pricing inconsistency."), fh, indent=1)


if __name__ == "__main__":
    sys.exit(main())
