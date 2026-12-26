"""OA-1 screen per PREREG_cfb_oa.md (PAPER/0u). Inputs: CFBD /games 2023-2025 and /lines 2025 JSON (local)."""
import json, sys, math, random
from datetime import datetime
import numpy as np
D = sys.argv[1]
HL, RIDGE, SEED = 120.0, 8.0, 20261219
def ts(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() / 86400
G = []
for y in (2023, 2024, 2025):
    for g in json.load(open(f"{D}/games_{y}.json")):
        if not g.get("completed") or g.get("homePoints") is None or g.get("awayPoints") is None: continue
        hc, ac = g.get("homeClassification"), g.get("awayClassification")
        if "fbs" not in (hc, ac): continue
        tid = lambda i, c: i if c == "fbs" else "FCS"
        G.append(dict(y=y, wk=(g["seasonType"], g["week"]), t=ts(g["startDate"]), h=tid(g["homeId"], hc), a=tid(g["awayId"], ac),
                      hp=g["homePoints"], ap=g["awayPoints"], n=bool(g["neutralSite"]), fbs=(hc == ac == "fbs"), id=g["id"]))
G.sort(key=lambda g: g["t"])
close = {}
for r in json.load(open(f"{D}/lines_2025.json")):
    sp = [l["spread"] for l in r.get("lines", []) if l.get("spread") is not None]
    if sp: close[r["id"]] = -float(np.median(sp))  # home expected margin
def fit(train, t0):
    w = np.array([0.5 ** ((t0 - g["t"]) / HL) for g in train])
    teams = sorted({g["h"] for g in train} | {g["a"] for g in train}, key=str); ix = {k: i for i, k in enumerate(teams)}; T = len(teams)
    mu = np.average([(g["hp"] + g["ap"]) / 2 for g in train], weights=w)
    # A: unadjusted weighted means
    so = np.zeros(T); sd = np.zeros(T); sw = np.zeros(T)
    for g, wi in zip(train, w):
        for o, d, p, q in ((g["h"], g["a"], g["hp"], g["ap"]), (g["a"], g["h"], g["ap"], g["hp"])):
            so[ix[o]] += wi * (p - mu); sd[ix[o]] += wi * (q - mu); sw[ix[o]] += wi
    offA, defA = so / np.maximum(sw, 1e-9), sd / np.maximum(sw, 1e-9)
    nn = [(g, wi) for g, wi in zip(train, w) if not g["n"]]
    hfaA = np.average([g["hp"] - g["ap"] for g, _ in nn], weights=[wi for _, wi in nn])
    # B: ridge off/def/home
    rows, ys, ws = [], [], []
    for g, wi in zip(train, w):
        for o, d, p, home in ((g["h"], g["a"], g["hp"], 0 if g["n"] else 1), (g["a"], g["h"], g["ap"], 0)):
            x = np.zeros(2 * T + 1); x[ix[o]] = 1; x[T + ix[d]] = 1; x[2 * T] = home
            rows.append(x); ys.append(p - mu); ws.append(wi)
    X, Y, W = np.array(rows), np.array(ys), np.array(ws)
    P = np.eye(2 * T + 1) * RIDGE; P[2 * T, 2 * T] = 1e-6
    beta = np.linalg.solve(X.T @ (X * W[:, None]) + P, X.T @ (W * Y))
    return ix, offA, defA, hfaA, beta[:T], beta[T:2 * T], beta[2 * T]
rec = []
weeks = sorted({g["wk"] for g in G if g["y"] == 2025}, key=lambda k: min(g["t"] for g in G if g["y"] == 2025 and g["wk"] == k))
for wk in weeks:
    test = [g for g in G if g["y"] == 2025 and g["wk"] == wk and g["fbs"]]
    if not test: continue
    t0 = min(g["t"] for g in G if g["y"] == 2025 and g["wk"] == wk)
    train = [g for g in G if g["t"] < t0 - 1e-9]
    ix, oA, dA, hA, oB, dB, hB = fit(train, t0)
    for g in test:
        if g["h"] not in ix or g["a"] not in ix: continue
        i, j = ix[g["h"]], ix[g["a"]]; hf = 0 if g["n"] else 1
        mA = (oA[i] + dA[j]) - (oA[j] + dA[i]) + hf * hA
        mB = (oB[i] + dB[j]) - (oB[j] + dB[i]) + hf * hB
        m = g["hp"] - g["ap"]
        rec.append(dict(wk=wk, eA=abs(m - mA), eB=abs(m - mB), eC=abs(m - close[g["id"]]) if g["id"] in close else None, hB=hB))
gain = np.array([r["eA"] - r["eB"] for r in rec]); wks = sorted({r["wk"] for r in rec})
byw = {k: [r["eA"] - r["eB"] for r in rec if r["wk"] == k] for k in wks}
rng = random.Random(SEED); bs = []
for _ in range(2000):
    s = [x for k in (rng.choice(wks) for _ in wks) for x in byw[k]]; bs.append(sum(s) / len(s))
bs.sort(); lo, hi = bs[49], bs[1949]
c = [r for r in rec if r["eC"] is not None]
out = dict(n=len(rec), weeks=len(wks), mae_A=float(np.mean([r["eA"] for r in rec])), mae_B=float(np.mean([r["eB"] for r in rec])),
           gain=float(gain.mean()), ci=[lo, hi], verdict="PASS" if gain.mean() > 0 and lo > 0 else "REJECTED",
           closing_subset=dict(n=len(c), mae_A=float(np.mean([r["eA"] for r in c])), mae_B=float(np.mean([r["eB"] for r in c])), mae_close=float(np.mean([r["eC"] for r in c]))),
           hfa_B_last=float(rec[-1]["hB"]))
print(json.dumps(out, indent=1))
