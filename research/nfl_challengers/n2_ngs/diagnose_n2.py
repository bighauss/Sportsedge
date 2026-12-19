#!/usr/bin/env python3
"""N2 low-receiving-line diagnosis — Rocky's own analysis code (Dec 6, 2026).
Reads ONLY data: (1) today's enrolled public record (p_b / p_n2 per row),
(2) nflverse weekly player stats CSV (empirical conditional rates).
No repo model code is executed. PAPER / 0u.
"""
import csv, json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
enr = json.loads((HERE / "n2_enroll_2026-12-06_public.json").read_text())
rows = [r for r in enr["rows"] if r["status"] == "PASSED_GATE_PENDING_RECEIPT"]
print(f"gate-passed rows: {len(rows)}")

# --- empirical ground truth: P(rec_yards > L | receptions >= 2), nflverse 2023-2026 weekly stats
stats_csv = "/tmp/se_n2/nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv"
cond = defaultdict(lambda: [0, 0])   # line -> [cleared, total] among rec>=2 player-games
zero_check = [0, 0]                  # among rec>=2: yards == 0 count (should be ~impossible)
n_pg = 0
with open(stats_csv) as fh:
    for r in csv.DictReader(fh):
        try:
            rec = float(r.get("receptions") or 0); yds = float(r.get("receiving_yards") or 0)
        except ValueError:
            continue
        n_pg += 1
        if rec >= 2:
            if yds == 0: zero_check[0] += 1
            zero_check[1] += 1
            for L in (4.5, 6.5, 9.5, 14.5, 19.5, 24.5):
                cond[L][1] += 1
                if yds > L: cond[L][0] += 1
print(f"nflverse player-games read: {n_pg}")
print(f"rec>=2 and yards==0: {zero_check[0]} of {zero_check[1]}")
for L in sorted(cond):
    c, t = cond[L]
    print(f"  P(yards > {L} | rec >= 2) = {c/t:.3f}  (n={t})")

def cond_rate(line):
    ks = sorted(cond)
    pick = max([k for k in ks if k <= line], default=ks[0])
    c, t = cond[pick]
    return c / t

# --- pair Receptions / Receiving Yards rows per player-game
by = defaultdict(dict)
for r in rows:
    by[(r["player"], r["game"])][r["market"]] = r
pairs = []
for (player, game), m in sorted(by.items()):
    if "Receptions" in m and "Receiving Yards" in m:
        rec, yds = m["Receptions"], m["Receiving Yards"]
        pairs.append(dict(player=player, game=game,
                          rec_line=float(rec["line"]), p_rec=float(rec["p_n2"]),
                          yds_line=float(yds["line"]), p_yds=float(yds["p_n2"]),
                          p_yds_b=float(yds["p_b"])))
print(f"\npaired rec+yards player-games: {len(pairs)}")

# Inconsistency test: P(yards over L) should be at least ~ P(rec>=2) * P(yards>L | rec>=2)
# (plus a small contribution from exactly-1-catch games, which we ignore -> conservative).
# Flag when the model's yards probability falls below HALF that floor.
flagged = []
for p in pairs:
    if p["rec_line"] != 1.5:
        continue
    floor = p["p_rec"] * cond_rate(p["yds_line"])
    p["floor"] = floor
    p["flag"] = p["p_yds"] < 0.5 * floor
    if p["flag"]:
        flagged.append(p)

def bucket(L):
    return "<10" if L < 10 else ("10-20" if L <= 20 else "20+")
from collections import Counter
tot = Counter(bucket(p["yds_line"]) for p in pairs if p["rec_line"] == 1.5)
flg = Counter(bucket(p["yds_line"]) for p in flagged)
print("\nrec-line-1.5 pairs by yards-line bucket: total / flagged-inconsistent")
for b in ("<10", "10-20", "20+"):
    print(f"  {b}: {tot[b]} / {flg[b]}")
print(f"  ALL: {sum(tot.values())} / {len(flagged)}")

print("\nflagged rows (player, yards line, P_n2 over yards, P_n2 2+ rec, implied floor):")
for p in sorted(flagged, key=lambda x: x["yds_line"]):
    print(f"  {p['player']:<28} line {p['yds_line']:>5}  p_yds={p['p_yds']:.3f} (p_b={p['p_yds_b']:.3f})  p_rec={p['p_rec']:.3f}  floor={p['floor']:.3f}  {p['game']}")

print("\nthe two named rows:")
for p in pairs:
    if p["player"] in ("Omarion Hampton", "Jacory Croskey-Merritt"):
        print(f"  {p['player']}: rec line {p['rec_line']} p_rec={p['p_rec']:.3f} | yards line {p['yds_line']} p_yds={p['p_yds']:.3f}")

json_out = dict(n_pairs=len(pairs), n_rec15=sum(tot.values()), n_flagged=len(flagged),
                by_bucket={b: [tot[b], flg[b]] for b in ("<10", "10-20", "20+")},
                cond={str(k): round(v[0] / v[1], 4) for k, v in sorted(cond.items())},
                flagged=[{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()} for p in flagged])
(HERE / "diagnosis_numbers.json").write_text(json.dumps(json_out, indent=1) + "\n")
print("\nwrote diagnosis_numbers.json")
