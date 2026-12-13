import sys, csv, glob, statistics as st, math, collections
sys.path.insert(0, sys.argv[1]); import forward as F
S = sys.argv[2]; rows = []; ttc = []
for d in ("05", "06", "07", "08", "09", "10", "11"):
    mf = glob.glob(f"{S}/receipts/files/*/cbb_lines_202612{d}_morning.csv")[0]
    sp, tot, tt = {}, {}, {}
    for r in csv.DictReader(open(mf, encoding="utf-8-sig")):
        if r["player"] or " @ " not in r["game"]: continue
        aw, hm = (F.norm(x.strip()) for x in r["game"].split(" @ ", 1)); k = (hm, aw)
        try: line = float(r["line"])
        except ValueError: continue
        m = r["market"].strip().lower()
        if m == "spread" and F.norm(r["team"]) == hm: sp.setdefault(k, line)
        elif m == "total": tot.setdefault(k, line)
        elif m == "team total":
            tt.setdefault((k, F.norm(r["team"])), (line, r["over_price"], r["under_price"]))
    for g in F.espn_games(f"{S}/espn/cbb_2026-12-{d}_final.json"):
        if not g["final"]: continue
        ks = {(x, y) for x in g["hn"] for y in g["an"] if (x, y) in sp and (x, y) in tot}
        if len(ks) != 1: continue
        k = ks.pop(); em = -sp[k]; et = tot[k]
        rows.append((g["hpts"] - (et + em) / 2, g["apts"] - (et - em) / 2, g["hpts"] + g["apts"] - et, g["hpts"] - g["apts"] - em))
        for side, pts, names in (("h", g["hpts"], g["hn"]), ("a", g["apts"], g["an"])):
            for n in names:
                if (k, n) in tt: ttc.append((tt[(k, n)], pts)); break
rh = [r[0] for r in rows]; ra = [r[1] for r in rows]; rt = [r[2] for r in rows]; rm = [r[3] for r in rows]
sd = st.pstdev
print("games", len(rows))
print("SD margin %.2f | SD total %.2f | SD team %.2f | corr %.3f | team/total %.3f (pricer assumes 0.707)" % (sd(rm), sd(rt), sd(rh + ra), st.correlation(rh, ra), sd(rh + ra) / sd(rt)))
print("mean total resid %.2f" % st.mean(rt))
def imp(o): o = float(o); return 100 / (o + 100) if o > 0 else -o / (-o + 100)
po = []; yo = []
for (line, o, u), pts in ttc:
    try: a, b = imp(o), imp(u)
    except ValueError: continue
    if pts == line: continue
    po.append(a / (a + b)); yo.append(pts > line)
print("DK main team totals with finals: n %d, mean no-vig P(over) %.3f, realized over rate %.3f" % (len(po), st.mean(po), st.mean(yo)))
