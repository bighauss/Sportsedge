#!/usr/bin/env python3
"""Does DraftKings misprice its own CBB derived markets? (RESEARCH ONLY, PAPER / 0u)

Feasibility scan. Takes a private RUN IT board, turns DK's no-vig full-game spread and total into the
team-total and first-half numbers they imply, and counts how many DK derived sides would have
positive EV at the posted price if the main lines were right. Uses no SportsEdge projection and no
game result. price_a must be the Over (or home). Prints counts and point gaps only, never prices or team names.

FG lines -> team totals: mean (T +/- M) / 2, sd from the card's sd_margin and sd_total.
                         First-half SDs are the C1H fit.
FG lines -> 1H lines:    mean share of the full game (--half-share-total / --half-share-margin).
"""
import argparse, csv, json, math, sys
from collections import defaultdict
from statistics import NormalDist, mean

SD_MARGIN, SD_TOTAL = 12.5, 17.0      # cbb_pricing.DEFAULT_CONFIG
H1_SD_MARGIN, H1_SD_TOTAL, H1_SD_TEAM = 9.95, 10.24, 7.167   # cbb_first_half/fit_2025_26.json train
SD = {"FG": (SD_MARGIN, SD_TOTAL, math.hypot(SD_MARGIN, SD_TOTAL) / 2),
      "1H": (H1_SD_MARGIN, H1_SD_TOTAL, H1_SD_TEAM)}
Z = NormalDist()
EV_BARS = (0.0, 0.02, 0.05)


def novig(pa, pb):
    a, b = (100 / (x + 100) if x > 0 else -x / (100 - x) for x in (pa, pb))
    return a / (a + b)


def ev(p, price):
    return p * (price / 100 if price > 0 else 100 / -price) - (1 - p)


def center(line, p_over, sd):
    """Mean of a normal whose P(X > line) is p_over."""
    return line + sd * Z.inv_cdf(p_over)


def games(rows):
    g = defaultdict(dict)
    for r in rows:
        if r.get("sport", "CBB") != "CBB":
            raise ValueError("NOT_A_CBB_ROW")
        if any("under_over" in str(v).lower() for v in r.values()):
            raise ValueError("PRICE_A_MUST_BE_THE_OVER")
        try:
            v = (float(r["line"]), float(r["price_a"]), float(r["price_b"]))
        except ValueError:
            continue                  # moneylines, one-sided rows
        key = (r["period"], r["market"])
        if key in g[r["home"], r["away"], r["tip_utc"]]:
            raise ValueError("DUPLICATE_BOARD_ROW")
        g[r["home"], r["away"], r["tip_utc"]][key] = v
    return g


def implied(m, period):
    """(mean home margin, mean total) from a period's no-vig spread and total, or None."""
    s, t = m.get((period, "SPREAD")), m.get((period, "TOTAL"))
    if not s or not t:
        return None
    return (center(-s[0], novig(*s[1:]), SD[period][0]), center(t[0], novig(*t[1:]), SD[period][1]))


def scan(rows, share_total, share_margin):
    out = defaultdict(list)
    for m in games(rows).values():
        for per in ("FG", "1H"):
            im = implied(m, per)
            if not im:
                continue
            for mk, sg in (("TT_HOME", 1), ("TT_AWAY", -1)):
                if (per, mk) in m:
                    out[per + " team totals from " + per + " lines"].append(
                        ((im[1] + sg * im[0]) / 2, SD[per][2], m[per, mk]))
        fg = implied(m, "FG")
        if fg and ("1H", "TOTAL") in m:
            out["1H total from FG total"].append((fg[1] * share_total, H1_SD_TOTAL, m["1H", "TOTAL"]))
        if fg and ("1H", "SPREAD") in m:
            l, a, b = m["1H", "SPREAD"]
            out["1H spread from FG spread"].append((fg[0] * share_margin, H1_SD_MARGIN, (-l, a, b)))
    rep = {}
    for fam, xs in out.items():
        gaps = [center(line, novig(pa, pb), sd) - mu for mu, sd, (line, pa, pb) in xs]

        def evs_at(shift):
            out = []
            for mu, sd, (line, pa, pb) in xs:
                p = 1 - NormalDist(mu + shift, sd).cdf(line)
                out += [ev(p, pa), ev(1 - p, pb)]
            return out
        evs, centred = evs_at(0.0), evs_at(mean(gaps))
        rep[fam] = {"quotes": len(xs), "sides": len(evs), "mean_gap_pts": round(mean(gaps), 2),
                    "mean_abs_gap_pts": round(mean(map(abs, gaps)), 2),
                    "max_abs_gap_pts": round(max(map(abs, gaps)), 2),
                    "sides_ev_above": {str(b): sum(e > b for e in evs) for b in EV_BARS},
                    "sides_ev_above_recentred": {str(b): sum(e > b for e in centred) for b in EV_BARS}}
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("--half-share-total", type=float, required=True)
    ap.add_argument("--half-share-margin", type=float, required=True)
    a = ap.parse_args(argv)
    with open(a.board, newline="") as f:
        print(json.dumps(scan(list(csv.DictReader(f)), a.half_share_total, a.half_share_margin), indent=1))


if __name__ == "__main__":
    sys.exit(main())
