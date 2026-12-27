"""LEAN-2 selection rule (LEAN-1 + owner scope: no alternate lines; price inside -179..+199). Supersedes LEAN-1 2026-12-26 ~18:52Z.
LEAN-1 text: (locked 2026-12-26 ~18:34Z, before any LEAN-1 result). PAPER, 0.25u, UNPROVEN.
Input: the runner's full evaluated candidate list (after owner price caps / ML band / holds).
Rank by the model's own EV at the DK price (ev_raw); keep ev_raw > 0; at most one pick per market family; top 3 per game.
Fail-closed: a row with non-finite ev_raw, p_model/p_market outside [0, 1], or an unparseable price is never a lean;
any market with the word alt/alternate is out of scope; equal EV ties break by pick text (order-independent)."""
import json, math, sys
TOP, STAKE = 3, 0.25
MIN_PRICE, MAX_PRICE = -179, 199   # owner: alts/long odds are parlay/SGP only; never a -200 fav or +300 dog

from every_market import ALT_RE   # one alt rule for both cards: also "AltSpread", "Alt_Spread"; not "Baltimore TT"

def _odds(a):
    if isinstance(a, str):
        t = a.strip().replace("\u2212", "-")
        if t.upper() in ("EVEN", "EV"): return 100.0
        try: return float(t)
        except ValueError: return None
    return float(a)

def in_scope(r):
    if ALT_RE.search(r["market"]): return False
    a = _odds(r["odds"])
    return a is not None and MIN_PRICE <= a <= MAX_PRICE

def valid(r):
    ev = float(r["ev_raw"])
    ps = [float(r[k]) for k in ("p_model", "p_market") if k in r]
    return math.isfinite(ev) and all(0 <= p <= 1 for p in ps)

def family(m):
    raw = " ".join(m.split()); m = raw.casefold()
    if m in ("spread", "alt spread", "ml", "moneyline"): return "FG side"
    if m in ("total", "alt total"): return "FG total"
    if m.startswith("1h") and ("spread" in m or "ml" in m): return "1H side"
    if m.startswith("1h") and "total" in m and "tt" not in m: return "1H total"
    return raw    # team totals, props: each market its own family (compared case-insensitively in select)

def select(rows):
    by_game = {}
    rows = [r for r in rows if valid(r) and in_scope(r)]
    for r in sorted(rows, key=lambda r: (-float(r["ev_raw"]), str(r["pick"]))):
        if float(r["ev_raw"]) <= 0: continue
        g = by_game.setdefault(r["game"], {"picks": [], "fams": set()})
        f = family(r["market"]).casefold()
        if f in g["fams"] or len(g["picks"]) >= TOP: continue
        g["fams"].add(f); g["picks"].append(r)
    return {k: v["picks"] for k, v in by_game.items()}

if __name__ == "__main__":
    out = select(json.load(open(sys.argv[1])))
    for game, picks in out.items():
        for i, r in enumerate(picks, 1):
            print(f"{game} | {i} | {r['market']} | {r['pick']} | {r['odds']} | pm {r['p_model']:.3f} | pk {r['p_market']:.3f} | EV model {r['ev_raw']*100:+.1f}% | EV blend {r['ev_blend']*100:+.1f}%")
