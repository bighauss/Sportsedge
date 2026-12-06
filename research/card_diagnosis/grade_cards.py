"""Grade card picks.csv rows against ESPN finals and diagnose model vs market. Local research; aggregates only.

usage: python3 -I grade_cards.py [--rows-out=ROWS.json] OUT.json CARD.csv:ESPN1.json[,ESPN2.json] ...
  --rows-out writes the graded rows (with prices and ESPN tip times) for c1_calibration.py: LOCAL ONLY, never commit.
    Format {"grader_census": {card_sha256: census}, "rows": [...]}; each row carries the card's SHA-256, the ESPN event
    id, the full bet_type (market|side|player) and the pick text (line), so identical picks can be deduplicated.
"""
import collections, csv, hashlib, json, math, random, re, sys

SEED, REPS = 20261205, 2000


def norm(s):
    s = s.lower().replace("&", "and").replace("'", "").replace(".", "").replace("-", " ")
    s = re.sub(r"\bst\b", "state", s)
    s = re.sub(r"\(.*?\)", "", s)
    return " ".join(s.split())


def espn_games(paths):
    out = {}
    for p in paths:
        for e in json.load(open(p)).get("events", []):
            c = e["competitions"][0]
            if c["status"]["type"]["state"] != "post":
                continue
            side = {}
            for t in c["competitors"]:
                ls = [float(x.get("value", 0)) for x in t.get("linescores", [])]
                side[t["homeAway"]] = dict(names={norm(t["team"].get(k, "")) for k in ("location", "shortDisplayName", "displayName", "name")},
                                           full=norm(t["team"].get("displayName", "")),
                                           score=float(t["score"]), h1=ls[0] if ls else None, ls=ls)
            side["tip_utc"] = e.get("date"); side["event_id"] = e["id"]
            out[e["id"]] = side
    return out


ALIAS = {"miami fl": "miami", "appalachian state": "app state", "liu": "long island university",
         "long island": "long island university", "umkc": "kansas city", "louisiana monroe": "ul monroe",
         "ul-monroe": "ul monroe", "uiw": "incarnate word", "southeastern louisiana": "se louisiana",
         "central arkansas": "c arkansas", "usc upstate": "south carolina upstate", "nc central": "north carolina central",
         "north carolina central": "nc central", "omaha": "omaha", "georgia southern": "ga southern", "nebraska omaha": "omaha"}


def find(games, away, home):
    a, h = norm(away), norm(home)
    a, h = ALIAS.get(a, a), ALIAS.get(h, h)
    ok = lambda n, s: n in s["names"] or s["full"].startswith(n + " ")
    hit = [g for g in games.values() if ok(a, g["away"]) and ok(h, g["home"])]
    return hit[0] if len(hit) == 1 else None


def payout(price):
    p = float(price)
    return p / 100 if p > 0 else 100 / -p


def grade(row, g, sport):
    bt, side, _ = row["bet_type"].split("|")
    h1 = bt.startswith("1H_")
    base = bt[3:] if h1 else bt
    if h1:
        if g["home"]["h1"] is None or g["away"]["h1"] is None:
            return None, "NO_HALF_SCORES"
        if sport == "CFB":   # first half = Q1 + Q2
            hs, as_ = sum(g["home"]["ls"][:2]), sum(g["away"]["ls"][:2])
        else:
            hs, as_ = g["home"]["h1"], g["away"]["h1"]
    else:
        hs, as_ = g["home"]["score"], g["away"]["score"]
    num = re.findall(r"[-+]?\d+(?:\.\d+)?", row["pick"].replace("1H ", ""))
    s = int(side)
    if base == "ML":
        if hs == as_:
            return None, "PUSH_TIE"
        return float((hs > as_) if s == 0 else (as_ > hs)), "OK"
    if base == "SPREAD":
        line = float(num[-1]); mine, opp = (hs, as_) if s == 0 else (as_, hs)
        m = mine + line - opp
        return (None, "PUSH") if m == 0 else (float(m > 0), "OK")
    line = float(num[-1])
    v = hs + as_ if base == "TOTAL" else hs if base == "HOME_TT" else as_ if base == "AWAY_TT" else None
    if v is None:
        return None, "UNKNOWN_TYPE"
    if v == line:
        return None, "PUSH"
    over = "Over" in row["pick"]
    return float((v > line) if over else (v < line)), "OK"


def brier(rows, k):
    return sum((r[k] - r["y"]) ** 2 for r in rows) / len(rows)


def ll(rows, k):
    return -sum(math.log(max(1e-6, r[k] if r["y"] else 1 - r[k])) for r in rows) / len(rows)


def boot(rows, f):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by); rng = random.Random(SEED); st = []
    if len(keys) < 5:
        return dict(ci=None, blocks=len(keys), status="WITHHELD")
    for _ in range(REPS):
        st.append(f([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    return dict(ci=[round(st[50], 5), round(st[1949], 5)], blocks=len(keys),
                status="CONFIRMATORY_SIZE" if len(keys) >= 30 else "EXPLORATORY_UNDER_30")


def summary(rows):
    if not rows:
        return None
    u = sum(payout(r["price"]) if r["y"] else -1.0 for r in rows)
    return dict(n=len(rows), games=len({r["game"] for r in rows}), wins=int(sum(r["y"] for r in rows)),
                units=round(u, 2), roi=round(u / len(rows), 3),
                mean_model_p=round(sum(r["model_p"] for r in rows) / len(rows), 3),
                mean_market_p=round(sum(r["market_p"] for r in rows) / len(rows), 3),
                win_rate=round(sum(r["y"] for r in rows) / len(rows), 3),
                brier_model=round(brier(rows, "model_p"), 4), brier_market=round(brier(rows, "market_p"), 4),
                logloss_model=round(ll(rows, "model_p"), 4), logloss_market=round(ll(rows, "market_p"), 4))


def best_w(rows):
    """descriptive: w minimising log loss of p = market + w*(model - market), grid 0..1"""
    best = None
    for i in range(0, 101, 5):
        w = i / 100
        v = -sum(math.log(max(1e-6, min(1 - 1e-6, (r["market_p"] + w * (r["model_p"] - r["market_p"]))) if r["y"]
                          else max(1e-6, 1 - (r["market_p"] + w * (r["model_p"] - r["market_p"]))))) for r in rows) / len(rows)
        if best is None or v < best[1]:
            best = (w, v)
    return best[0]


def main():
    args = sys.argv[1:]
    rows_out = None
    if args and args[0].startswith("--rows-out="):
        rows_out = args.pop(0).split("=", 1)[1]
    out, allrows, gcen = {}, [], {}
    for spec in args[1:]:
        card, js = spec.split(":")
        games = espn_games(js.split(","))
        rows = list(csv.DictReader(open(card)))
        card_sha = hashlib.sha256(open(card, "rb").read()).hexdigest()
        cen = collections.Counter(); graded = []
        for r in rows:
            if r["mode"] != "PROJECTION":
                cen["ANCHOR_NOT_MODEL"] += 1; continue
            away, home = r["game"].split(" @ ")
            g = find(games, away, home)
            if g is None:
                cen["NO_FINAL_OR_NO_MATCH"] += 1; continue
            y, why = grade(r, g, r["sport"])
            cen[why] += 1
            if y is None:
                continue
            graded.append(dict(card=card, sport=r["sport"], tip_utc=g.get("tip_utc"), game=r["game"], section=r.get("card_section") or r.get("section") or "UNKNOWN", bet=r["bet_type"].split("|")[0],
                               price=float(r["price"]), model_p=float(r["model_p"]), market_p=float(r["market_p"]),
                               ev=float(r["ev"]), y=y, card_sha256=card_sha, event_id=g["event_id"],
                               bet_type=r["bet_type"], pick=r["pick"]))
        allrows += graded
        gcen[card_sha] = dict(cen, PROJECTION_ROWS_GRADED=len(graded), CARD_ROWS=len(rows))
        out[card] = dict(census=dict(cen), by_section={s: summary([x for x in graded if x["section"] == s])
                                                       for s in sorted({x["section"] for x in graded})},
                         all_priced=summary(graded))
    R = allrows
    def bucket(x, edges):
        for lo, hi in zip(edges, edges[1:]):
            if lo <= x < hi:
                return f"{lo}..{hi}"
    out["pooled_all_priced"] = summary(R)
    out["pooled_model_minus_market_brier"] = boot(R, lambda rs: brier(rs, "model_p") - brier(rs, "market_p"))
    out["pooled_best_shrink_w"] = best_w(R)
    out["by_edge_bucket"] = {b: summary([r for r in R if bucket(r["model_p"] - r["market_p"], [-1, -0.05, 0, 0.05, 0.1, 0.2, 1]) == b])
                             for b in ("-1..-0.05", "-0.05..0", "0..0.05", "0.05..0.1", "0.1..0.2", "0.2..1")}
    out["by_price"] = {b: summary([r for r in R if r["ev"] > 0 and bucket(r["price"], [-10000, -200, -100, 150, 400, 100000]) == b])
                       for b in ("-10000..-200", "-200..-100", "-100..150", "150..400", "400..100000")}
    out["by_bet_type_positive_ev"] = {t: summary([r for r in R if r["bet"] == t and r["ev"] > 0]) for t in sorted({r["bet"] for r in R})}
    out["positive_ev_rows"] = summary([r for r in R if r["ev"] > 0])
    out["positive_ev_model_minus_market_brier"] = boot([r for r in R if r["ev"] > 0], lambda rs: brier(rs, "model_p") - brier(rs, "market_p"))
    if rows_out:
        json.dump(dict(grader_census=gcen, rows=R), open(rows_out, "w"), indent=0)
    json.dump(out, open(args[0], "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
