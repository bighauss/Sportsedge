"""Build a v5 board.csv for NFL from team projections + a lines CSV (canonical step 2 of 3).
Usage: python engine/nfl_build_board.py projections.csv lines.csv board.csv
projections.csv: home,away,home_proj,away_proj            (one row per game)
lines.csv:       home,away,market,line,price_a,price_b[,player,team,proj,sgp,side]
  props: player filled and team = home or away exactly (v5 needs it), else the row is rejected.
Sanity checks (rejected rows are printed, never silently passed):
  - games whose home/away projections are missing or nonfinite (NaN/inf/text)
  - lines missing or nonfinite, and prices that are missing, malformed or not
    valid American odds (>= +100 or <= -100) on any two-sided row
  - yardage prop lines < 1.5
  - two-sided prop pairs whose de-vigged probability is outside 3%..97% (implied mean implausibly far from line)
  - props whose team is not the game's home/away, or whose own projection is nonfinite
Does not touch sportsedge_v5.py or run_nfl.py."""
import csv, math, sys
COLS = ["sport","home","away","home_proj","away_proj","player","team","proj","market","line","price_a","price_b","sgp","side"]
YARD = ("YDS", "YARDS")
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def imp(o):
    o = num(o); return None if o is None or o == 0 else (100/(o+100) if o > 0 else -o/(-o+100))
def fin(x):
    v = num(x); return v if v is not None and math.isfinite(v) else None
def odds_ok(x):
    v = fin(x); return v is not None and (v >= 100 or v <= -100)
def main(pp, lp, out):
    proj = {(r["home"].strip(), r["away"].strip()): r for r in csv.DictReader(open(pp))}
    badp = {k for k, p in proj.items()
            if fin(p["home_proj"]) is None or fin(p["away_proj"]) is None}
    rows, bad = [], []
    for r in csv.DictReader(open(lp)):
        key = (r["home"].strip(), r["away"].strip()); mk = r["market"].strip().upper()
        if key not in proj: bad.append((r, "no projection for game")); continue
        if key in badp: bad.append((r, "nonfinite projection for game")); continue
        p, player = proj[key], (r.get("player") or "").strip()
        o = {c: (r.get(c) or "").strip() for c in COLS}
        o.update(sport="NFL", market=mk, home=key[0], away=key[1],
                 home_proj=p["home_proj"], away_proj=p["away_proj"])
        ln = fin(o["line"])
        if ln is None: bad.append((r, "line missing or nonfinite")); continue
        if not (odds_ok(o["price_a"]) and odds_ok(o["price_b"])):
            bad.append((r, "price missing, malformed or invalid American odds")); continue
        if player:
            if o["team"] not in key: bad.append((r, "prop team must equal home or away")); continue
            if o["proj"] and fin(o["proj"]) is None: bad.append((r, "nonfinite prop projection")); continue
            if any(y in mk for y in YARD) and ln < 1.5: bad.append((r, "yardage line < 1.5")); continue
            a, b = imp(o["price_a"]), imp(o["price_b"])
            if a and b:
                pa = a/(a+b)
                if not 0.03 <= pa <= 0.97: bad.append((r, f"implausible pair (over prob {pa:.2f})")); continue
        rows.append(o)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    print(f"wrote {len(rows)} rows to {out}; rejected {len(bad)}")
    for r, why in bad: print("  REJECT", r.get("player") or "", r.get("market"), r.get("line"), "->", why)
if __name__ == "__main__":
    main(*sys.argv[1:4])
