import csv, gzip, statistics as st, math, collections
sc = {}
for y in (2022, 2023, 2024, 2025):
    for r in csv.DictReader(open(f"schedules/csv/cfb_schedules_{y}.csv")):
        try: sc[r["game_id"]] = (r["home_team"], r["away_team"], float(r["home_points"]), float(r["away_points"]), r["neutral_site"], y)
        except ValueError: pass
pri = {"DraftKings": 0, "Draft Kings": 0, "ESPN Bet": 1, "Bovada": 2}
L = collections.defaultdict(dict)
for r in csv.DictReader(gzip.open("betting/csv/cfb_line_odds.csv.gz", "rt")):
    if r["game_id"] not in sc or r["book"] not in pri or not r["lines"]: continue
    g = L[r["game_id"]]; p = pri[r["book"]]
    if r["market_type"] == "spread":
        home = r["game_desc"].split("@")[-1]
        if r["abbr"] == home and p <= g.get("sp_p", 9): g["sp"] = float(r["lines"]); g["sp_p"] = p
    elif r["market_type"] == "total" and r["abbr"] == "over" and p <= g.get("t_p", 9):
        g["t"] = float(r["lines"]); g["t_p"] = p
rm, rt, rh, ra, by = [], [], [], [], collections.Counter()
for gid, g in L.items():
    if "sp" not in g or "t" not in g: continue
    hn, an, hp, ap, neu, y = sc[gid]
    em = -g["sp"]; et = g["t"]
    eh, ea = (et + em) / 2, (et - em) / 2
    rm.append((hp - ap) - em); rt.append(hp + ap - et); rh.append(hp - eh); ra.append(ap - ea); by[y] += 1
sd = st.pstdev
print("games", len(rm), dict(by))
print("mean margin resid %.2f, mean total resid %.2f" % (st.mean(rm), st.mean(rt)))
print("SD margin %.2f | SD total %.2f | SD team %.2f | corr(team resid) %.3f" % (sd(rm), sd(rt), sd(rh + ra), st.correlation(rh, ra)))
print("team/total %.3f ; frozen CFB: SD_MARGIN 15.5 SD_TOTAL 15.0 SD_TT 11.0 (11/15=%.3f)" % (sd(rh + ra) / sd(rt), 11 / 15))
