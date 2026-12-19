"""DV-2 screen per PREREG_dv2.md (PAPER/0u). Args: bench dir, warehouse dir."""
import sys, os, json, csv, io, math, random, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/audit/master")); sys.path.insert(0, str(ROOT / "research/nfl_warehouse"))
import odds as OD, warehouse as WH
B, WHD = sys.argv[1], sys.argv[2]
def oddsratio(o):
    p = [OD.implied_prob(x) for x in o]; lo, hi = 1e-6, 10.0
    f = lambda c: sum((pi/(1-pi))/c / (1 + (pi/(1-pi))/c) for pi in p)
    for _ in range(200):
        c = (lo + hi) / 2; lo, hi = (c, hi) if f(c) > 1 else (lo, c)
    return [(pi/(1-pi))/c / (1 + (pi/(1-pi))/c) for pi in p]
def fair(o):
    P = OD.no_vig(o, "multiplicative"); A = OD.no_vig(o, "additive"); S = OD.no_vig(o, "shin"); W = OD.no_vig(o, "power")
    return dict(P=P[0], A=A[0], S=S[0], W=W[0], L=W[0], O=oddsratio(o)[0])
def num(x):
    try: v = float(x); return v if math.isfinite(v) and v != 0 else None
    except: return None
R = []  # rows: sport, market, split, cluster, season, y, odds pair
# NFL
s = WH.as_of(WHD, "schedules", "2026-12-19T23:59:00Z"); raw = s[1].decode() if isinstance(s[1], bytes) else s[1]
for g in csv.DictReader(io.StringIO(raw)):
    hs, as_ = num(g["home_score"]) if g["home_score"] not in ("", "NA") else None, None
    if g["home_score"] in ("", "NA") or g["away_score"] in ("", "NA"): continue
    hs, as_ = float(g["home_score"]), float(g["away_score"]); yr = int(g["season"]); sp = "confirm" if yr >= 2024 else "explore"
    k = ("NFL", yr, g["week"])
    m = (num(g["home_moneyline"]), num(g["away_moneyline"]))
    if all(m) and hs != as_: R.append(("NFL", "ML", sp, k, yr, int(hs > as_), m))
    so, sl = (num(g["home_spread_odds"]), num(g["away_spread_odds"])), num(g["spread_line"]) if g["spread_line"] not in ("", "NA") else None
    if g["spread_line"] not in ("", "NA") and all(so):
        sl = float(g["spread_line"]); d = hs - as_
        if d != sl: R.append(("NFL", "spread", sp, k, yr, int(d > sl), so))
    to = (num(g["over_odds"]), num(g["under_odds"]))
    if g["total_line"] not in ("", "NA") and all(to):
        tl = float(g["total_line"]); t = hs + as_
        if t != tl: R.append(("NFL", "total", sp, k, yr, int(t > tl), to))
# CFB
for yr in (2023, 2024, 2025, 2026):
    fin = {g["id"]: g for g in json.load(open(f"{B}/games_{yr}.json")) if g.get("completed") and g.get("homePoints") is not None}
    for r in json.load(open(f"{B}/lines_{yr}.json")):
        g = fin.get(r["id"])
        if not g or g["homePoints"] == g["awayPoints"]: continue
        dk = [l for l in r.get("lines", []) if l.get("provider") == "DraftKings" and num(l.get("homeMoneyline")) and num(l.get("awayMoneyline"))]
        if len(dk) != 1: continue
        R.append(("CFB", "ML", "confirm" if yr == 2026 else "explore", ("CFB", yr, r["seasonType"], r["week"]), yr,
                  int(g["homePoints"] > g["awayPoints"]), (num(dk[0]["homeMoneyline"]), num(dk[0]["awayMoneyline"]))))
# CBB
seen = {}
for f in sorted(glob.glob(f"{B}/cbbl/l_*.json")):
    for g in json.load(open(f)):
        if g.get("homeScore") is None or g.get("awayScore") is None or g["homeScore"] == g["awayScore"]: continue
        dk = [l for l in g["lines"] if l["provider"] == "Draft Kings" and num(l.get("homeMoneyline")) and num(l.get("awayMoneyline"))]
        if len(dk) != 1: continue
        row = ("CBB", "ML", "confirm" if g["season"] == 2027 else "explore", ("CBB", g["startDate"][:10]), g["season"],
               int(g["homeScore"] > g["awayScore"]), (num(dk[0]["homeMoneyline"]), num(dk[0]["awayMoneyline"])))
        if g["gameId"] in seen and seen[g["gameId"]] != row: raise SystemExit(f"CONFLICTING_DUPLICATE {g['gameId']}")
        seen[g["gameId"]] = row
R += list(seen.values())
# compute
rows = []; maxSA = 0.0; bad = 0
for sport, mk, sp, k, yr, y, o in R:
    if OD.implied_prob(o[0]) + OD.implied_prob(o[1]) <= 1: bad += 1; continue
    q = fair(list(o)); maxSA = max(maxSA, abs(q["S"] - q["A"]))
    ll = {m: -math.log(min(max(v if y else 1 - v, 1e-12), 1)) for m, v in q.items()}
    rows.append(dict(sport=sport, mk=mk, sp=sp, k=k, yr=yr, y=y, q=q, ll=ll, over=OD.overround(list(o)), long=max(o) >= 300, fav=max(q["P"], 1 - q["P"])))
assert maxSA < 1e-9, f"S!=A max diff {maxSA}"
def boot(rs, f):
    ks = sorted({r["k"] for r in rs}, key=str); by = {}
    for r in rs: by.setdefault(r["k"], []).append(f(r))
    rng = random.Random(20261219); bs = []
    for _ in range(2000):
        s = [x for kk in (rng.choice(ks) for _ in ks) for x in by[kk]]; bs.append(sum(s) / len(s))
    bs.sort(); m = sum(f(r) for r in rs) / len(rs)
    p = 2 * min(sum(b <= 0 for b in bs), sum(b >= 0 for b in bs)) / 2000
    return m, bs[49], bs[1949], max(p, 1/2000), len(ks)
cells = [("NFL", "ML"), ("NFL", "spread"), ("NFL", "total"), ("CFB", "ML"), ("CBB", "ML")]
tests = []
out = dict(max_abs_S_minus_A=maxSA, rejected_nonpositive_overround=bad, cells={})
for sport, mk in cells:
    cr = [r for r in rows if r["sport"] == sport and r["mk"] == mk]
    c = {}
    for sp in ("explore", "confirm"):
        rs = [r for r in cr if r["sp"] == sp]
        c[sp] = dict(n=len(rs), seasons=sorted({r["yr"] for r in rs}), mean_overround=round(sum(r["over"] for r in rs)/len(rs), 4),
                     logloss={m: round(sum(r["ll"][m] for r in rs)/len(rs), 6) for m in "PAWO"})
        for m in "AWO":
            g, lo, hi, p, nk = boot(rs, lambda r, m=m: r["ll"]["P"] - r["ll"][m])
            c[sp][f"gain_{m}"] = dict(mean=g, ci=[lo, hi], p=p, clusters=nk)
            if sp == "confirm": tests.append((p, sport, mk, m))
        d = [abs(r["q"]["W"] - r["q"]["P"]) for r in rs] ; e = [abs(r["q"]["A"] - r["q"]["P"]) for r in rs]; o_ = [abs(r["q"]["O"] - r["q"]["P"]) for r in rs]
        c[sp]["edge_shift_vs_P"] = {nm: dict(mean_pp=round(100*sum(v)/len(v), 3), share_ge1pp=round(sum(x >= .01 for x in v)/len(v), 4), share_ge2pp=round(sum(x >= .02 for x in v)/len(v), 4)) for nm, v in (("A", e), ("W", d), ("O", o_))}
        seg = {}
        for r in rs:
            for key in (f"fav {min(int((r['fav']-.5)/.1),4)}", "longshot>=+300" if r["long"] else "no_longshot", f"season {r['yr']}"):
                seg.setdefault(key, []).append(r)
        c[sp]["segments"] = {kk: dict(n=len(v), gain_A=round(sum(r["ll"]["P"]-r["ll"]["A"] for r in v)/len(v), 5), gain_W=round(sum(r["ll"]["P"]-r["ll"]["W"] for r in v)/len(v), 5), gain_O=round(sum(r["ll"]["P"]-r["ll"]["O"] for r in v)/len(v), 5)) for kk, v in sorted(seg.items())}
    out["cells"][f"{sport} {mk}"] = c
# Holm
tests.sort(); m = len(tests); holm = {}; stop = False
for i, (p, sport, mk, meth) in enumerate(tests):
    thr = 0.05 / (m - i); ok = (not stop) and p <= thr; stop = stop or not ok
    cc = out["cells"][f"{sport} {mk}"]; g = cc["confirm"][f"gain_{meth}"]["mean"]; ge = cc["explore"][f"gain_{meth}"]["mean"]
    holm[f"{sport} {mk} {meth}"] = dict(p=p, holm_threshold=thr, holm_pass=ok, gain=g, explore_gain=ge, SUPPORTED=bool(ok and g > 0 and ge > 0))
out["holm_family_15"] = holm
print(json.dumps(out, indent=1, default=str))
