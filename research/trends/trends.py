"""Preregistered test of eight classic NFL trends (see PREREG_nfl_trends.md). PAPER / 0u.
Lines are NFLVERSE_CLOSING_LINE_NOT_DRAFTKINGS."""
import argparse, csv, hashlib, json, math, sys
from collections import defaultdict

K = 8
ALPHA = 0.05 / K
BREAKEVEN = 110 / 210
DISCOVERY = range(2018, 2025)
CONFIRM = (2025, 2026)
LABEL = "NFLVERSE_CLOSING_LINE_NOT_DRAFTKINGS"


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def payout(odds):
    o = num(odds) or -110.0
    return 100 / -o if o < 0 else o / 100


def games(path):
    out = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["game_type"] != "REG" or r["result"] == "":
                continue
            out.append(r)
    out.sort(key=lambda r: (int(r["season"]), int(r["week"]), r["gameday"], r["game_id"]))
    return out


def ats(r, side):
    """side 'home'/'away' -> (outcome 1/0/None push, odds)."""
    s, res = num(r["spread_line"]), num(r["result"])
    if s is None:
        return "NO_LINE", None
    m = res - s if side == "home" else s - res
    return (None if m == 0 else int(m > 0)), r[f"{side}_spread_odds"]


def under(r):
    t, tl = num(r["total"]), num(r["total_line"])
    if tl is None:
        return "NO_LINE", None
    return (None if t == tl else int(t < tl)), r["under_odds"]


def bets(gs):
    """Yield (trend, game, outcome, odds). Previous-cover margins are point-in-time (same season, earlier games)."""
    last = {}                                   # (season, team) -> previous ATS margin
    for r in gs:
        s, res = num(r["spread_line"]), num(r["result"])
        h, a = r["home_team"], r["away_team"]
        out = []
        if s is not None:
            dog = "home" if s < 0 else ("away" if s > 0 else None)
            if s < 0:
                out.append(("T1", ats(r, "home")))
            bye = [sd for sd in ("home", "away") if (num(r[f"{sd}_rest"]) or 0) >= 13]
            if len(bye) == 1 and bye[0] == dog:
                out.append(("T2", ats(r, dog)))
            elif len(bye) == 2:
                out.append(("T2", ("BOTH_QUALIFY", None)))
            if (num(r["away_rest"]) or 99) <= 4:
                out.append(("T4", ats(r, "home")))
            q = [sd for sd, t in (("home", h), ("away", a)) if (last.get((r["season"], t)) or 0) >= 14]
            if len(q) == 1:
                out.append(("T5", ats(r, "away" if q[0] == "home" else "home")))
            elif len(q) == 2:
                out.append(("T5", ("BOTH_QUALIFY", None)))
            if abs(s) >= 10:
                out.append(("T6", ats(r, dog)))
            if dog:
                out.append(("T7", ats(r, dog)))
            last[(r["season"], h)] = res - s
            last[(r["season"], a)] = s - res
        else:
            for t in ("T1", "T2", "T4", "T5", "T6", "T7"):
                out.append((t, ("NO_LINE", None)))
        if r["div_game"] == "1":
            out.append(("T3", under(r)))
        out.append(("T8", under(r)))
        for t, (y, odds) in out:
            yield t, r, y, odds


def norm_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2))


def summarize(rows):
    """rows: list of (cluster, y, odds) with y in {0,1}."""
    n = len(rows)
    if n == 0:
        return {"n": 0}
    p = sum(y for _, y, _ in rows) / n
    cl = defaultdict(float)
    for c, y, _ in rows:
        cl[c] += y - p
    G = len(cl)
    se = math.sqrt(G / (G - 1) * sum(v * v for v in cl.values())) / n if G > 1 else float("nan")
    z = (p - 0.5) / se if se and se > 0 else 0.0
    roi = sum(payout(o) if y else -1.0 for _, y, o in rows) / n
    return {"n": n, "clusters": G, "win_rate": round(p, 4), "se": round(se, 4),
            "ci95": [round(p - 1.96 * se, 4), round(p + 1.96 * se, 4)], "z": round(z, 3),
            "p_two_sided": norm_sf(abs(z)) * 2, "p_one_sided_above": norm_sf(z), "roi_listed_odds": round(roi, 4)}


def run(gs, cutoff_iso):
    per = {s: defaultdict(list) for s in ("DISCOVERY", "CONFIRM")}
    excluded = defaultdict(lambda: defaultdict(int))
    for t, r, y, odds in bets(gs):
        season = int(r["season"])
        sample = "DISCOVERY" if season in DISCOVERY else ("CONFIRM" if season in CONFIRM else None)
        if sample is None:
            continue
        if sample == "CONFIRM" and season == 2026 and r["gameday"] >= cutoff_iso:
            excluded[t]["AFTER_PREREG"] += 1
            continue
        if y is None:
            excluded[t]["PUSH_" + sample] += 1
        elif isinstance(y, str):
            excluded[t][y + "_" + sample] += 1
        else:
            per[sample][t].append((f'{r["season"]}-{r["week"]}', y, odds))
    res = {}
    disc = {t: summarize(per["DISCOVERY"][t]) for t in sorted(per["DISCOVERY"])}
    adv = [t for t, d in disc.items() if d["p_two_sided"] < ALPHA and d["win_rate"] > BREAKEVEN]
    m = max(1, len(adv))
    for t in sorted(set(disc) | set(per["CONFIRM"])):
        c = summarize(per["CONFIRM"][t])
        d = disc.get(t, {"n": 0})
        verdict = "NOT_ADVANCED_RETIRED"
        if t in adv:
            ok = c.get("n", 0) and c["win_rate"] > BREAKEVEN and c["p_one_sided_above"] < 0.05 / m
            verdict = "CONFIRMED_CANDIDATE_FOR_DK_RETEST" if ok else "FAILED_CONFIRMATION_RETIRED"
        res[t] = {"discovery": d, "confirm_descriptive": c, "verdict": verdict, "excluded": dict(excluded[t])}
    return {"advanced": adv, "m": len(adv), "trends": res}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", required=True)
    ap.add_argument("--cutoff", required=True, help="ISO date; 2026 games on/after are excluded")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sha = hashlib.sha256(open(a.games, "rb").read()).hexdigest()
    out = {"schema": "nfl-trends-v1", "line_label": LABEL, "paper_only": True, "games_sha256": sha,
           "k": K, "alpha_discovery": ALPHA, "breakeven": round(BREAKEVEN, 4), "cutoff": a.cutoff,
           **run(games(a.games), a.cutoff)}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    sys.exit(main())
