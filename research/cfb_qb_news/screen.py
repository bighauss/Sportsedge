"""QB-1 screen per PREREG_qb1.md (PAPER / 0u).
python research/cfb_qb_news/screen.py GAMES_DIR GAMEPLAYERS_DIR OUT_JSON
GAMES_DIR: CFBD /games games_{2023,2024,2025}.json ; GAMEPLAYERS_DIR: CFBD /games/players passing gp_{y}_{type}_{w}.json
OA-1 fit is imported from research/cfb_opp_adj/screen.py source (fit() only, unchanged)."""
import ast, glob, json, random, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import numpy as np
SRC = Path(__file__).resolve().parents[1] / "cfb_opp_adj" / "screen.py"
tree = ast.parse(SRC.read_text()); ns = {"np": np}
exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.Assign) and "HL" in ast.unparse(n.targets[0])] +
                        [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "fit"], []), str(SRC), "exec"), ns)
fit = ns["fit"]; SEED, B = 20261219, 10000
GD, PD, OUT = sys.argv[1:4]
ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() / 86400
G = []
for y in (2023, 2024, 2025):
    for g in json.load(open(f"{GD}/games_{y}.json")):
        if not g.get("completed") or g.get("homePoints") is None or g.get("awayPoints") is None: continue
        hc, ac = g.get("homeClassification"), g.get("awayClassification")
        if "fbs" not in (hc, ac): continue
        tid = lambda i, c: i if c == "fbs" else "FCS"
        G.append(dict(y=y, wk=(g["seasonType"], g["week"]), t=ts(g["startDate"]), h=tid(g["homeId"], hc), a=tid(g["awayId"], ac),
                      hn=g["homeTeam"], an=g["awayTeam"], hp=g["homePoints"], ap=g["awayPoints"], n=bool(g["neutralSite"]),
                      fbs=(hc == ac == "fbs"), id=g["id"]))
G.sort(key=lambda g: g["t"])
# per game per team: {athlete: attempts}
att = defaultdict(dict)
for f in glob.glob(f"{PD}/gp_*.json"):
    for gm in json.load(open(f)):
        for tm in gm["teams"]:
            for c in tm["categories"]:
                for ty in c["types"]:
                    if ty["name"] == "C/ATT":
                        for a in ty["athletes"]:
                            try: att[(gm["id"], tm["team"])][a["id"]] = int(a["stat"].split("/")[1])
                            except (ValueError, IndexError): pass
def flags():
    """point-in-time qb_new per (game id, team name), plus hindsight starter flag."""
    hist = defaultdict(list); out = {}
    for g in G:
        for side in ("hn", "an"):
            T = g[side]; prev = hist[(g["y"], T)]
            pit = hind = 0
            if len(prev) >= 2:
                tot = defaultdict(int)
                for a in prev:
                    for k, v in a.items(): tot[k] += v
                inc = max(tot, key=tot.get) if tot else None
                last = max(prev[-1], key=prev[-1].get) if prev[-1] else None
                pit = int(inc is not None and last is not None and last != inc)
                cur = att.get((g["id"], T))
                hind = int(bool(cur) and inc is not None and max(cur, key=cur.get) != inc)
            out[(g["id"], T)] = (pit, hind)
        for side in ("hn", "an"):
            a = att.get((g["id"], g[side]))
            if a: hist[(g["y"], g[side])].append(a)
    return out
F = flags()
def walk(year):
    rec = []
    weeks = sorted({g["wk"] for g in G if g["y"] == year}, key=lambda k: min(g["t"] for g in G if g["y"] == year and g["wk"] == k))
    for wk in weeks:
        test = [g for g in G if g["y"] == year and g["wk"] == wk and g["fbs"]]
        if not test: continue
        t0 = min(g["t"] for g in test); train = [g for g in G if g["t"] < t0 - 1e-9]
        ix, *_, oB, dB, hB = fit(train, t0)
        for g in test:
            if g["h"] not in ix or g["a"] not in ix: continue
            i, j = ix[g["h"]], ix[g["a"]]
            pred = (oB[i] + dB[j]) - (oB[j] + dB[i]) + (0 if g["n"] else 1) * hB
            fh, fa = F[(g["id"], g["hn"])], F[(g["id"], g["an"])]
            rec.append(dict(wk=(year,) + tuple(wk), pred=pred, m=g["hp"] - g["ap"], x=fh[0] - fa[0], xh=fh[1] - fa[1],
                            cov=bool(att.get((g["id"], g["hn"])) and att.get((g["id"], g["an"])))))
    return rec
tr, te = walk(2024), walk(2025)
X = np.array([r["x"] for r in tr], float); R = np.array([r["m"] - r["pred"] for r in tr])
beta = float(X @ R / (X @ X)) if X @ X > 0 else 0.0
Xh = np.array([r["xh"] for r in tr], float); beta_h = float(Xh @ R / (Xh @ Xh)) if Xh @ Xh > 0 else 0.0
def boot(pairs):
    wks = sorted({w for w, _ in pairs}); byw = defaultdict(list)
    for w, g in pairs: byw[w].append(g)
    rng = random.Random(SEED); bs = []
    for _ in range(B):
        s = n = 0
        for w in (rng.choice(wks) for _ in wks): s += sum(byw[w]); n += len(byw[w])
        bs.append(s / n)
    bs.sort(); return dict(n=len(pairs), gain=round(sum(g for _, g in pairs) / len(pairs), 4), ci=[round(bs[int(.025 * B)], 4), round(bs[int(.975 * B)], 4)])
pairs = [(r["wk"], abs(r["m"] - r["pred"]) - abs(r["m"] - r["pred"] - beta * r["x"])) for r in te]
flag = [p for p, r in zip(pairs, te) if r["x"] != 0]
hind = [(r["wk"], abs(r["m"] - r["pred"]) - abs(r["m"] - r["pred"] - beta_h * r["xh"])) for r in te]
res = dict(status="PAPER / 0u", prereg="PREREG_qb1.md", beta_train_2024=round(beta, 3), n_train=len(tr),
           flag_rate_train=round(float(np.mean(X != 0)), 3), flag_rate_test=round(float(np.mean([r["x"] != 0 for r in te])), 3),
           box_coverage_test=round(float(np.mean([r["cov"] for r in te])), 3),
           primary=boot(pairs), flagged_only=boot(flag) if flag else None,
           diag_HINDSIGHT_NOT_PIT=dict(beta=round(beta_h, 3), **boot(hind)))
res["verdict"] = "PASS" if res["primary"]["gain"] > 0 and res["primary"]["ci"][0] > 0 else "REJECTED"
json.dump(res, open(OUT, "w"), indent=1); print(json.dumps(res, indent=1))
