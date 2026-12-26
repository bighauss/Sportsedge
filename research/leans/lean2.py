"""LEAN-2 selection rule (LEAN-1 + owner scope: no alternate lines; price inside -179..+199). Supersedes LEAN-1 2026-12-26 ~18:52Z.
LEAN-1 text: (locked 2026-12-26 ~18:34Z, before any LEAN-1 result). PAPER, 0.25u, UNPROVEN.
Input: the runner's full evaluated candidate list (after owner price caps / ML band / holds).
Rank by the model's own EV at the DK price (ev_raw); keep ev_raw > 0; at most one pick per market family; top 3 per game."""
import json, sys
TOP, STAKE = 3, 0.25
MIN_PRICE, MAX_PRICE = -179, 199   # owner: alts/long odds are parlay/SGP only; never a -200 fav or +300 dog

def in_scope(r):
    if r["market"].strip().lower().startswith("alt"): return False
    a = float(r["odds"])
    return MIN_PRICE <= a <= MAX_PRICE

def family(m):
    m = m.strip()
    if m in ("Spread", "Alt Spread", "ML", "Moneyline"): return "FG side"
    if m in ("Total", "Alt Total"): return "FG total"
    if m.startswith("1H") and ("Spread" in m or "ML" in m): return "1H side"
    if m.startswith("1H") and "Total" in m and "TT" not in m: return "1H total"
    return m      # team totals, props: each market its own family

def select(rows):
    by_game = {}
    for r in sorted(rows, key=lambda r: -float(r["ev_raw"])):
        if float(r["ev_raw"]) <= 0 or not in_scope(r): continue
        g = by_game.setdefault(r["game"], {"picks": [], "fams": set()})
        f = family(r["market"])
        if f in g["fams"] or len(g["picks"]) >= TOP: continue
        g["fams"].add(f); g["picks"].append(r)
    return {k: v["picks"] for k, v in by_game.items()}

if __name__ == "__main__":
    out = select(json.load(open(sys.argv[1])))
    for game, picks in out.items():
        for i, r in enumerate(picks, 1):
            print(f"{game} | {i} | {r['market']} | {r['pick']} | {r['odds']} | pm {r['p_model']:.3f} | pk {r['p_market']:.3f} | EV model {r['ev_raw']*100:+.1f}% | EV blend {r['ev_blend']*100:+.1f}%")
