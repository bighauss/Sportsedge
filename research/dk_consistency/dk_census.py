"""Descriptive DraftKings market census on captured files (training window; no outcomes).

PAPER / 0u. Measures the market, not a model: no probability here is a forecast, nothing is a play.
Three descriptions, all totals-family first (orientation-free, per DESIGN_main_side_consistency.md):
  A. de-vig sensitivity: how far four standard no-vig methods disagree, by market family;
  B. alternate-total ladders: monotonicity, margin by distance from the main line, and the main line
     vs the ladder interpolated at the main line;
  C. early vs close: share of lines moved between two captures of the same day, and whether team totals
     moved with the game total.
Input: capture CSVs (player,team,game,market,line,over_price,under_price,capture_time_ct).
Output: aggregates only (counts, medians, percentiles). Raw prices stay local.
"""
import argparse, csv, json, math, statistics, sys
from collections import defaultdict

TOTAL_FAMILIES = {"Total", "Team Total", "1H Total", "1H Team Total"}
ALT_TOTAL = {"Alt Total": "Total", "Alternate Total": "Total",
             "Alt Team Total": "Team Total", "Alternate Team Total": "Team Total"}
METHODS = ("multiplicative", "additive", "power", "shin")


def price(s):
    """American odds string -> int, or None if not a valid canonical price."""
    try:
        v = int(str(s).strip().replace("+", ""))
    except ValueError:
        return None
    return v if 100 <= abs(v) <= 100000 else None


def implied(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def devig(p1, p2, method):
    """Two-way no-vig probability of side 1 from raw implied p1, p2 (p1 + p2 > 1)."""
    s = p1 + p2
    if method == "multiplicative":
        return p1 / s
    if method == "additive":
        return p1 - (s - 1) / 2
    if method == "power":                      # find k with p1^k + p2^k = 1
        lo, hi = 1.0, 10.0
        for _ in range(100):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if p1 ** k + p2 ** k > 1 else (lo, k)
        return p1 ** ((lo + hi) / 2)
    if method == "shin":                       # Shin (1993), two outcomes, closed form in z by bisection
        def probs(z):
            return [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in (p1, p2)]
        lo, hi = 0.0, 0.5
        for _ in range(100):
            z = (lo + hi) / 2
            lo, hi = (z, hi) if sum(probs(z)) > 1 else (lo, z)
        return probs((lo + hi) / 2)[0]
    raise ValueError(method)


def rows(path):
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            a, b = price(r.get("over_price")), price(r.get("under_price"))
            try:
                line = float(r["line"]) if r.get("line", "") != "" else None
            except ValueError:
                line = None
            yield dict(game=r["game"].strip(), team=(r.get("team") or "").strip(),
                       player=(r.get("player") or "").strip(), market=r["market"].strip(),
                       line=line, a=a, b=b)


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))
    return xs[i]


def summary(xs, nd=4):
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "median": round(statistics.median(xs), nd), "p90": round(pct(xs, 0.9), nd),
            "max": round(max(xs), nd)}


def family(m):
    if m in TOTAL_FAMILIES or m in ALT_TOTAL:
        return m
    return "PROP" if m not in {"Spread", "Moneyline", "1H Spread", "1H Moneyline", "Alt Spread",
                               "Alternate Spread"} else m


# ---------------------------------------------------------------- A
def devig_sensitivity(files):
    over, spread, bad = defaultdict(list), defaultdict(list), defaultdict(int)
    for p in files:
        for r in rows(p):
            fam = family(r["market"])
            if r["a"] is None or r["b"] is None:
                bad[fam] += 1
                continue
            p1, p2 = implied(r["a"]), implied(r["b"])
            if p1 + p2 <= 1:
                bad[fam] += 1                     # no margin: not a two-way priced pair
                continue
            ps = [devig(p1, p2, m) for m in METHODS]
            over[fam].append(p1 + p2 - 1)
            spread[fam].append(100 * (max(ps) - min(ps)))
    return {fam: {"overround": summary(over[fam]), "method_spread_pp": summary(spread[fam], 2),
                  "unpriced_or_no_margin": bad[fam]} for fam in sorted(set(over) | set(bad))}


# ---------------------------------------------------------------- B
def ladders(files):
    mono_viol, n_lad, gap_main, margin_by_dist = 0, 0, [], defaultdict(list)
    for p in files:
        lad, main = defaultdict(list), {}
        for r in rows(p):
            if r["a"] is None or r["b"] is None or r["line"] is None:
                continue
            p1, p2 = implied(r["a"]), implied(r["b"])
            if r["market"] in ALT_TOTAL:
                lad[(r["game"], ALT_TOTAL[r["market"]], r["team"])].append((r["line"], p1, p2))
            elif r["market"] in ("Total", "Team Total"):
                main[(r["game"], r["market"], r["team"])] = (r["line"], p1, p2)
        for key, pts in lad.items():
            pts = sorted(set(pts))
            if len(pts) < 3 or len({x[0] for x in pts}) != len(pts):
                continue
            n_lad += 1
            nv = [(x[0], devig(x[1], x[2], "multiplicative"), x[1] + x[2] - 1) for x in pts]
            if any(nv[i + 1][1] > nv[i][1] + 1e-9 for i in range(len(nv) - 1)):
                mono_viol += 1                    # P(over) must not rise as the line rises
            m = main.get(key)
            if not m:
                continue
            ml, mp = m[0], devig(m[1], m[2], "multiplicative")
            for line, _, ov in nv:
                margin_by_dist[min(int(abs(line - ml)), 10)].append(ov)
            below = [x for x in nv if x[0] <= ml]
            above = [x for x in nv if x[0] >= ml]
            if below and above:
                (l0, q0, _), (l1, q1, _) = below[-1], above[0]
                q = q0 if l1 == l0 else q0 + (q1 - q0) * (ml - l0) / (l1 - l0)
                gap_main.append(100 * (mp - q))
    return {"ladders": n_lad, "monotonicity_violations": mono_viol,
            "main_minus_ladder_interp_pp": summary([abs(x) for x in gap_main], 2),
            "main_minus_ladder_interp_signed_median_pp": round(statistics.median(gap_main), 2) if gap_main else None,
            "overround_by_points_from_main": {str(k): summary(v) for k, v in sorted(margin_by_dist.items())}}


# ---------------------------------------------------------------- C
def early_close(early, close):
    def index(p):
        d = {}
        for r in rows(p):
            if r["market"] in TOTAL_FAMILIES and r["line"] is not None and r["a"] and r["b"]:
                d[(r["game"], r["market"], r["team"])] = (r["line"], devig(implied(r["a"]), implied(r["b"]),
                                                                         "multiplicative"))
        return d
    e, c = index(early), index(close)
    out = {}
    for fam in sorted(TOTAL_FAMILIES):
        keys = [k for k in e if k in c and k[1] == fam]
        moved = [abs(c[k][0] - e[k][0]) for k in keys if c[k][0] != e[k][0]]
        same = [100 * abs(c[k][1] - e[k][1]) for k in keys if c[k][0] == e[k][0]]
        out[fam] = {"matched": len(keys), "line_moved": len(moved), "abs_line_move": summary(moved, 2),
                    "same_line_abs_nv_prob_move_pp": summary(same, 2)}
    # did the two team totals move with the game total?
    games = {k[0] for k in e if k[1] == "Total" and k in c}
    co = {"game_total_moved": 0, "tt_sum_moved_same_sign": 0, "tt_sum_unchanged": 0, "tt_sum_opposite": 0,
          "no_tt_pair": 0}
    for g in games:
        dt = c[(g, "Total", "")][0] - e[(g, "Total", "")][0]
        if dt == 0:
            continue
        co["game_total_moved"] += 1
        tt = [k for k in e if k[0] == g and k[1] == "Team Total" and k in c]
        if len(tt) != 2:
            co["no_tt_pair"] += 1
            continue
        ds = sum(c[k][0] - e[k][0] for k in tt)
        co["tt_sum_unchanged" if ds == 0 else "tt_sum_moved_same_sign" if ds * dt > 0 else "tt_sum_opposite"] += 1
    out["team_totals_vs_game_total"] = co
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="+", required=True, help="capture CSVs for A and B")
    ap.add_argument("--pair", nargs=3, action="append", default=[], metavar=("LABEL", "EARLY", "CLOSE"))
    ap.add_argument("--out", required=True)
    x = ap.parse_args(argv)
    res = {"schema": "dk-census-v1", "status": "DESCRIPTIVE_TRAINING_WINDOW_NOT_A_TEST", "paper_only": True,
           "devig_sensitivity": devig_sensitivity(x.files), "alt_total_ladders": ladders(x.files),
           "early_vs_close": {lab: early_close(e, c) for lab, e, c in x.pair}}
    with open(x.out, "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    sys.exit(main())
