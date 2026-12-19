"""DV-1 screen per PREREG_shin.md (PAPER/0u). Args: dir with lines_{y}.json and games_{y}.json (CFBD)."""
import json, sys, math, random
D = sys.argv[1]
def imp(a): a = float(a); return 100 / (a + 100) if a > 0 else -a / (-a + 100)
def shin(ps):
    s = sum(ps)
    f = lambda z: sum((math.sqrt(z*z + 4*(1-z)*p*p/s) - z) / (2*(1-z)) for p in ps) - 1
    lo, hi = 0.0, 0.4999
    for _ in range(200):
        m = (lo + hi) / 2
        (lo, hi) = (m, hi) if f(m) > 0 else (lo, m)
    z = (lo + hi) / 2
    return [(math.sqrt(z*z + 4*(1-z)*p*p/s) - z) / (2*(1-z)) for p in ps], z
R = []
for y in (2023, 2024, 2025):
    fin = {g["id"]: g for g in json.load(open(f"{D}/games_{y}.json")) if g.get("completed") and g.get("homePoints") is not None}
    for r in json.load(open(f"{D}/lines_{y}.json")):
        g = fin.get(r["id"])
        if not g or g["homePoints"] == g["awayPoints"]: continue
        dk = [l for l in r.get("lines", []) if l.get("provider") == "DraftKings" and l.get("homeMoneyline") is not None and l.get("awayMoneyline") is not None]
        if len(dk) != 1: continue
        ph, pa = imp(dk[0]["homeMoneyline"]), imp(dk[0]["awayMoneyline"])
        if ph + pa <= 1: continue
        qp = ph / (ph + pa); (qs, _), z = shin([ph, pa])
        yv = 1 if g["homePoints"] > g["awayPoints"] else 0
        ll = lambda q: -math.log(q if yv else 1 - q)
        R.append(dict(k=(y, r["seasonType"], r["week"]), gain=ll(qp) - ll(qs), bp=(qp-yv)**2, bs=(qs-yv)**2, fav=max(qp, 1-qp), qp=qp, qs=qs, y=yv, z=z, over=ph+pa-1))
ks = sorted({r["k"] for r in R}); by = {k: [r["gain"] for r in R if r["k"] == k] for k in ks}
rng = random.Random(20261219); bs = []
for _ in range(2000):
    s = [x for k in (rng.choice(ks) for _ in ks) for x in by[k]]; bs.append(sum(s) / len(s))
bs.sort(); n = len(R); g = sum(r["gain"] for r in R) / n
buckets = {}
for r in R:
    b = min(int((r["fav"] - .5) / .1), 4); buckets.setdefault(b, []).append(r)
cal = {f"fav {0.5+b/10:.1f}-{0.6+b/10:.1f}": dict(n=len(v), obs_home=round(sum(r['y'] for r in v)/len(v), 4),
       mean_qp=round(sum(r['qp'] for r in v)/len(v), 4), mean_qs=round(sum(r['qs'] for r in v)/len(v), 4)) for b, v in sorted(buckets.items())}
print(json.dumps(dict(n=n, clusters=len(ks), mean_overround=round(sum(r['over'] for r in R)/n, 4), mean_z=round(sum(r['z'] for r in R)/n, 4),
    logloss_P=round(sum(-math.log(r['qp'] if r['y'] else 1-r['qp']) for r in R)/n, 5), logloss_S=round(sum(-math.log(r['qs'] if r['y'] else 1-r['qs']) for r in R)/n, 5),
    gain=g, ci=[bs[49], bs[1949]], brier_P=sum(r['bp'] for r in R)/n, brier_S=sum(r['bs'] for r in R)/n,
    verdict="PASS" if g > 0 and bs[49] > 0 else "REJECTED", calibration_by_fav_bucket=cal), indent=1))
