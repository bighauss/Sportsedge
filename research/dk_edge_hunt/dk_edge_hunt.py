"""Preregistered DK NFL prop edge hunt on PropLine's record (PREREG_dk_edge_hunt.md). PAPER / 0u.
Prices are PROPLINE_RECORD_OF_DRAFTKINGS (aggregator, not an original DK source chain)."""
import argparse, csv, gzip, hashlib, json, math, random, re, statistics, sys
from collections import defaultdict

CONSENSUS = {"pinnacle", "fanduel", "betmgm", "betrivers", "fanatics", "hardrock", "bovada", "betway",
             "betonlineag", "lowvig"}
NEVER_READ = {"kalshi"}
K, ALPHA, REPS, SEED = 5, 0.01, 5000, 20261206
MIN_BETS, MIN_EVENTS = 100, 15
MS = re.compile(r"^(\d+)\+ (Receiving Yards|Rushing Yards|Passing Yards|Receptions)$")
MARKET = {"Receiving Yards": "player_reception_yds", "Rushing Yards": "player_rush_yds",
          "Passing Yards": "player_pass_yds", "Receptions": "player_receptions"}


def am(p):
    try:
        p = float(p)
    except (TypeError, ValueError):
        return None
    return p if p != 0 else None


def implied(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def profit(a, won):
    return (a / 100 if a > 0 else 100 / -a) if won else -1.0


def devig(p1, p2, method):
    if method == "multiplicative":
        return p1 / (p1 + p2)
    if method == "additive":
        return p1 - (p1 + p2 - 1) / 2
    if method == "power":
        lo, hi = 0.5, 20.0
        for _ in range(100):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if p1 ** k + p2 ** k > 1 else (lo, k)
        return p1 ** k
    if method == "shin":
        s = p1 + p2
        lo, hi = 0.0, 0.4
        for _ in range(100):
            z = (lo + hi) / 2
            q = [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in (p1, p2)]
            lo, hi = (z, hi) if sum(q) > 1 else (lo, z)
        return q[0]
    raise ValueError(method)


def load(path):
    rows = []
    with gzip.open(path, "rt", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["bookmaker"] in NEVER_READ:
                continue
            rows.append(r)
    return rows


def pre(r, when):
    a = am(r[f"{when}_price"])
    return a if a is not None and r[f"{when}_at"] and r[f"{when}_at"] < r["commence_time"] else None


def pairs(rows, books, when):
    """(event, player, market, point) -> {book: (p_over_raw, p_under_raw, over_row, under_row)}."""
    side = defaultdict(dict)
    for r in rows:
        if r["bookmaker"] not in books or r["outcome_name"] not in ("Over", "Under"):
            continue
        a, pt = pre(r, when), r[f"{when}_point"]
        if a is None or pt == "":
            continue
        side[(r["event_id"], r["player_id"], r["market"], float(pt), r["bookmaker"])].setdefault(r["outcome_name"], []).append((a, r))
    out = defaultdict(dict)
    for (e, p, m, pt, b), d in side.items():
        if len(d.get("Over", [])) == 1 and len(d.get("Under", [])) == 1:
            (ao, ro), (au, ru) = d["Over"][0], d["Under"][0]
            out[(e, p, m, pt)][b] = (ao, au, ro, ru)
    return out


def settle(r):
    if r["resolution"] == "won":
        return 1
    if r["resolution"] == "lost":
        return 0
    return None


def settle_main(r, point):
    """Amendment A1: PropLine `resolution` on Over/Under rows grades against its later `line` field, not the bet's
    point (841/942 DK pairs differ). Main lines settle as actual_value vs the bet's own point; equal = push."""
    try:
        av = float(r["actual_value"])
    except ValueError:
        return None
    if av == point:
        return None
    return int(av > point) if r["outcome_name"] == "Over" else int(av < point)


def milestones(rows, census):
    out = []
    for r in rows:
        if r["bookmaker"] != "draftkings":
            continue
        m = MS.match(r["outcome_name"])
        if not m:
            continue
        a = pre(r, "closing")
        if a is None:
            census["MS_NO_PREKICK_CLOSE"] += 1
            continue
        y = settle(r)
        if y is None:
            census["MS_VOID"] += 1
            continue
        try:
            internal = int(float(r["actual_value"]) >= int(m.group(1)))
        except ValueError:
            internal = None
        if internal is not None and internal != y:
            census["MS_SETTLEMENT_CONFLICT"] += 1
            continue
        out.append(dict(event=r["event_id"], player=r["player_id"], market=MARKET[m.group(2)], n=int(m.group(1)),
                        a=a, p=implied(a), y=y))
    return out


def cross(dk, cons, method, census, tag):
    bets = []
    for key, d in dk.items():
        if "draftkings" not in d:
            continue
        c = cons.get(key, {})
        if len(c) < 2:
            census[f"{tag}_FEWER_THAN_2_BOOKS"] += 1
            continue
        po = statistics.median(devig(implied(ao), implied(au), method) for ao, au, _, _ in c.values())
        ao, au, ro, ru = d["draftkings"]
        for a, r, pc in ((ao, ro, po), (au, ru, 1 - po)):
            if implied(a) <= pc - 0.03:
                y = settle_main(r, key[3])
                if y is None:
                    census[f"{tag}_VOID"] += 1
                    continue
                bets.append(dict(event=key[0], a=a, p=implied(a), pc=pc, y=y))
    return bets


def boot(bets, reps=REPS, seed=SEED):
    ev = defaultdict(list)
    for b in bets:
        ev[b["event"]].append(profit(b["a"], b["y"]))
    keys = sorted(ev)
    if not keys:
        return None
    roi = sum(sum(v) for v in ev.values()) / len(bets)
    rng, dist = random.Random(seed), []
    for _ in range(reps):
        s = [ev[k] for k in (rng.choice(keys) for _ in keys)]
        n = sum(len(x) for x in s)
        dist.append(sum(sum(x) for x in s) / n)
    dist.sort()
    p = (1 + sum(1 for x in dist if x <= 0)) / (reps + 1)
    return dict(n=len(bets), events=len(keys), roi=round(roi, 4), ci95=[round(dist[int(.025 * reps)], 4),
                round(dist[int(.975 * reps)], 4)], p_one_sided=round(p, 5),
                win_rate=round(sum(b["y"] for b in bets) / len(bets), 4),
                mean_dk_implied=round(sum(b["p"] for b in bets) / len(bets), 4))


def verdict(s):
    if not s or s["n"] < MIN_BETS or s["events"] < MIN_EVENTS:
        return "INSUFFICIENT_SAMPLE"
    return "PROMISING_CANDIDATE_NEEDS_FORWARD_DK_CAPTURE" if s["p_one_sided"] < ALPHA and s["roi"] > 0 else "FAIL_RETIRED"


def run(rows):
    census = defaultdict(int)
    ms = milestones(rows, census)
    res = {}
    res["H1"] = boot([b for b in ms if b["p"] >= 0.70])
    res["H2"] = boot([b for b in ms if b["p"] <= 0.30])
    for tag, when in (("H3", "closing"), ("H4", "opening")):
        dk = pairs(rows, {"draftkings"}, when)
        cons = pairs(rows, CONSENSUS, when)
        res[tag] = boot(cross(dk, cons, "multiplicative", census, tag))
        res[tag + "_sensitivity"] = {m: boot(cross(dk, cons, m, defaultdict(int), tag))
                                     for m in ("additive", "power", "shin")}
    main = pairs(rows, {"draftkings"}, "closing")
    h5 = []
    for b in ms:
        d = main.get((b["event"], b["player"], b["market"], b["n"] - 0.5), {}).get("draftkings")
        if d and b["p"] <= devig(implied(d[0]), implied(d[1]), "power") - 0.02:
            h5.append(b)
    census["H5_MATCHED_MAIN_LINES"] = sum(1 for b in ms if (b["event"], b["player"], b["market"], b["n"] - 0.5) in main)
    res["H5"] = boot(h5)
    verdicts = {t: verdict(res[t]) for t in ("H1", "H2", "H3", "H4", "H5")}
    for t in ("H3", "H4"):
        if verdicts[t].startswith("PROMISING") and not all(
                s and s["roi"] > 0 and s["p_one_sided"] < ALPHA for s in res[t + "_sensitivity"].values()):
            verdicts[t] = "FAIL_NOT_ROBUST_TO_DEVIG"
    # descriptive
    curve = defaultdict(lambda: [0, 0.0, 0])
    for b in ms:
        k = min(9, int(b["p"] * 10))
        curve[k][0] += 1; curve[k][1] += b["p"]; curve[k][2] += b["y"]
    desc = {"milestone_calibration": {f"{k/10:.1f}-{(k+1)/10:.1f}": dict(n=v[0], mean_implied=round(v[1] / v[0], 4),
            hit=round(v[2] / v[0], 4)) for k, v in sorted(curve.items())}}
    oc = {}
    for when in ("opening", "closing"):
        pr = pairs(rows, {"draftkings"}, when)
        sc = [(devig(implied(d["draftkings"][0]), implied(d["draftkings"][1]), "power"), settle_main(d["draftkings"][2], k[3]))
              for k, d in pr.items() if "draftkings" in d]
        sc = [(p, y) for p, y in sc if y is not None]
        oc[when] = dict(n=len(sc), brier=round(sum((p - y) ** 2 for p, y in sc) / len(sc), 5) if sc else None,
                        over_rate=round(sum(y for _, y in sc) / len(sc), 4) if sc else None,
                        mean_p_over=round(sum(p for p, _ in sc) / len(sc), 4) if sc else None)
    desc["main_open_vs_close"] = oc
    gaps = defaultdict(list)
    for when in ("closing", "opening"):
        dk, cons = pairs(rows, {"draftkings"}, when), pairs(rows, CONSENSUS, when)
        for key, d in dk.items():
            c = cons.get(key, {})
            if "draftkings" in d and len(c) >= 2:
                po = statistics.median(devig(implied(x[0]), implied(x[1]), "multiplicative") for x in c.values())
                ao, au = d["draftkings"][:2]
                gaps[when].append(round(100 * max(po - implied(ao), (1 - po) - implied(au)), 2))
    for b in ms:
        d = main.get((b["event"], b["player"], b["market"], b["n"] - 0.5), {}).get("draftkings")
        if d:
            gaps["milestone_vs_main"].append(round(100 * (devig(implied(d[0]), implied(d[1]), "power") - b["p"]), 2))
    desc["price_gap_pp_outcome_free"] = {k: dict(n=len(v), median=statistics.median(v), max=max(v),
                                              p95=sorted(v)[int(.95 * (len(v) - 1))]) for k, v in gaps.items() if v}
    return dict(results=res, verdicts=verdicts, census=dict(census), descriptive=desc)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--propline", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sha = hashlib.sha256(open(a.propline, "rb").read()).hexdigest()
    out = dict(schema="dk-edge-hunt-v1", price_label="PROPLINE_RECORD_OF_DRAFTKINGS_NOT_ORIGINAL_DK", paper_only=True,
               validated_possible=False, propline_sha256=sha, k=K, alpha_each=ALPHA, **run(load(a.propline)))
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    sys.exit(main())
