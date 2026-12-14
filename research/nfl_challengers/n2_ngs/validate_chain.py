#!/usr/bin/env python3
"""Validation gate (PREREG): my re-implementation must reproduce the frozen chain's
p_b / p_n2 on today's 200 enrolled rows (|dp| <= 0.005 on >= 95% of rows).
Reads only data + my own capture CSV. PAPER / 0u."""
import csv, json, sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import my_chain as C  # noqa: E402

CAPTURE = Path.home() / "workspace/sportsedge/captures_20261206/nfl_props_20261206_n2_noon.csv"
CD = date(2026, 12, 6)
MARKET4 = {"Receptions": "receptions", "Receiving Yards": "receiving_yards",
           "Rushing Yards": "rushing_yards", "Passing Yards": "passing_yards"}

rows = C.load_stats()
H = C.History(rows)
U = C.Usage(rows)
pairs = C.train_pairs(H, rows)
t_r = C.fit_table(pairs)
t_b = C.table_b(t_r, pairs)
c1 = json.loads((C.DATA / "n1_params_fit_2018_2024.json").read_text())["coef"]
c2 = json.loads((C.DATA / "n2_params_fit_2025.json").read_text())["coef"]
inj, _ = C.load_injuries([2026], C.DATA / "games.csv")
D = C.DepthNew(C.DATA / "depth_2026.parquet")

sched = [r for r in csv.DictReader(open(C.DATA / "games.csv"))
         if int(r["season"]) == 2026 and r["game_type"] == "REG"]
players = pd.read_parquet(C.DATA / "players.parquet")
names = {}
for r in players.itertuples(index=False):
    d = r._asdict()
    names.setdefault((str(d["display_name"]).lower(), d["latest_team"]), []).append(d["gsis_id"])

mine = {}
cen = {}
for r in csv.DictReader(open(CAPTURE, encoding="utf-8-sig")):
    if r["market"] not in MARKET4 or not r["player"].strip():
        continue
    aw, hm = (C.team_abbr(t) for t in r["game"].split(" @ "))
    g = [s for s in sched if s["away_team"] == aw and s["home_team"] == hm
         and 0 <= (date.fromisoformat(s["gameday"]) - CD).days <= 4]
    if len(g) != 1:
        cen["NO_UNIQUE_GAME"] = cen.get("NO_UNIQUE_GAME", 0) + 1
        continue
    g = g[0]
    week = int(g["week"])
    hh, mm = r["capture_time_ct"].split()[0].split(":")
    pmh = r["capture_time_ct"].split()[1] == "PM"
    t_cap = datetime(CD.year, CD.month, CD.day, int(hh) % 12 + 12 * pmh, int(mm),
                     tzinfo=ZoneInfo("America/Chicago"))
    team = C.team_abbr(r["team"]) if r["team"].strip() else None
    ids = names.get((r["player"].strip().lower(), team), []) if team else []
    if len(ids) != 1:
        cen["PLAYER_ID_NOT_UNIQUE"] = cen.get("PLAYER_ID_NOT_UNIQUE", 0) + 1
        continue
    pid = ids[0]
    stat = MARKET4[r["market"]]
    hist = H.by.get(pid, [])
    if not hist:
        cen["NO_HISTORY"] = cen.get("NO_HISTORY", 0) + 1
        continue
    pos = hist[-1]["position"]
    if (stat in C.PASSING) != (pos == "QB"):
        cen["POSITION_MARKET_MISMATCH"] = cen.get("POSITION_MARKET_MISMATCH", 0) + 1
        continue
    before = 2026 * 100 + week
    pm = H.pos_means(before)
    p = H.project(pid, pos, before, pm, min_pct=0.5 if pos == "QB" else 0.0)
    if p["n_games"] < 3:
        cen["FEWER_THAN_3"] = cen.get("FEWER_THAN_3", 0) + 1
        continue
    line = float(r["line"])
    rank, have = D.at(pid, pd.Timestamp(t_cap.astimezone(timezone.utc)))
    if not have:
        cen["NO_DEPTH_SNAPSHOT"] = cen.get("NO_DEPTH_SNAPSHOT", 0) + 1
        continue
    has_report = any(k[0] == 2026 and k[1] == week for k in inj)
    mult1 = C.m1(c1[stat], C.inj_features(inj, U, 2026, week, team, pid, stat)) if has_report else 1.0
    mult2 = C.m2(c2[stat], C.role(rank))
    mine[(r["player"], r["market"], str(line))] = (
        C.price(t_b, stat, p[stat], line)["p_over"],
        C.price(t_b, stat, p[stat] * mult1 * mult2, line)["p_over"])

enr = json.loads((HERE / "n2_enroll_2026-12-06_public.json").read_text())
target = [r for r in enr["rows"] if r["status"] == "PASSED_GATE_PENDING_RECEIPT"]
print(f"my priced rows: {len(mine)}  census: {cen}")
print(f"enrolled rows: {len(target)}")
db, dn, matched, worst = [], [], 0, []
for r in target:
    k = (r["player"], r["market"], str(float(r["line"])) if "." in str(r["line"]) else str(r["line"]))
    k2 = (r["player"], r["market"], str(r["line"]))
    m = mine.get(k) or mine.get(k2)
    if m is None:
        worst.append((r["player"], r["market"], r["line"], "NOT_PRICED_BY_ME"))
        continue
    matched += 1
    db.append(abs(m[0] - float(r["p_b"])))
    dn.append(abs(m[1] - float(r["p_n2"])))
    if abs(m[0] - float(r["p_b"])) > 0.005 or abs(m[1] - float(r["p_n2"])) > 0.005:
        worst.append((r["player"], r["market"], r["line"],
                      f"mine=({m[0]:.4f},{m[1]:.4f}) frozen=({float(r['p_b']):.4f},{float(r['p_n2']):.4f})"))
import numpy as np
for nm, d in (("p_b", db), ("p_n2", dn)):
    d = np.array(d)
    print(f"{nm}: matched {len(d)}, mean|dp|={d.mean():.5f}, max={d.max():.5f}, within 0.005: {(d <= 0.005).mean():.1%}")
print("mismatches / unmatched:")
for w in worst[:15]:
    print("  ", w)
json.dump(dict(matched=matched, n_target=len(target),
               p_b_within=float((np.array(db) <= 0.005).mean()), p_n2_within=float((np.array(dn) <= 0.005).mean()),
               p_b_max=float(np.max(db)), p_n2_max=float(np.max(dn))),
          open(HERE / "validation_result.json", "w"), indent=1)
