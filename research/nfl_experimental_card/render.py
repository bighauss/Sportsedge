#!/usr/bin/env python3
"""Experimental NFL card section: EV vs DK no-vig for U1 props and D2 game/period/team rows.

PAPER / 0u. Both models are unvalidated; this never touches the counted runit_nfl card.
Inputs: U1 cli output CSV whose rows carry price_over/price_under (passed through from the board),
and the d2_board.py JSON. Output: private markdown, ranked by EV, with skipped-row counts.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

LABEL = "EXPERIMENTAL / UNVALIDATED / PAPER 0u"


def dec(a):
    a = float(a)
    if -100 < a < 100:
        raise ValueError(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def prop_rows(u1):
    out, skipped = [], {}
    for r in u1:
        if r.get("status") != "PROJECTED":
            skipped[r.get("status") or "UNKNOWN"] = skipped.get(r.get("status") or "UNKNOWN", 0) + 1
            continue
        try:
            do, du = dec(r["price_over"]), dec(r["price_under"])
            po, pu = float(r["p_over"]), float(r["p_under"])
        except (KeyError, ValueError, TypeError):
            skipped["PRICE_INVALID"] = skipped.get("PRICE_INVALID", 0) + 1
            continue
        nv = (1 / do) / (1 / do + 1 / du)
        for side, p, q, d, price in (("Over", po, pu, do, r["price_over"]), ("Under", pu, po, du, r["price_under"])):
            out.append({"what": f"{r['player']} {side} {r['line']} {r['market']}", "model": "U1",
                        "p": p, "nv": nv if side == "Over" else 1 - nv, "ev": p * (d - 1) - q, "price": price})
    return out, skipped


def game_rows(d2):
    out = []
    for r in d2.get("rows", []):
        sa = r["side"] if r["market"] != "total" else "over"
        sb = {"home": "away", "away": "home"}.get(sa, "under")
        if r["market"] == "team_total":
            sa, sb = f"{r['side']} over", f"{r['side']} under"
        base = f"{r['away']}@{r['home']} {r['period']} {r['market']} {r['line'] or ''}".strip()
        for s, p, nv, ev, price in ((sa, r["p_a"], r["market_a"], r["ev_a"], r["price_a"]),
                                    (sb, r["p_b"], 1 - r["market_a"], r["ev_b"], r["price_b"])):
            out.append({"what": f"{base} {s}", "model": "D2", "p": p, "nv": nv, "ev": ev, "price": price})
    skipped = {}
    for s in d2.get("skipped", []):
        k = s["reason"].split(":")[0]
        skipped[k] = skipped.get(k, 0) + 1
    return out, skipped


def render(u1, d2, top=40):
    pr, ps = prop_rows(u1)
    gr, gs = game_rows(d2)
    rows = sorted(pr + gr, key=lambda x: -x["ev"])
    lines = [f"## Experimental section: U1 props + D2 game/period ({LABEL})", "",
             f"Priced sides: {len(rows)} (U1 {len(pr)}, D2 {len(gr)}). Skipped U1: {ps or 0}. Skipped D2: {gs or 0}.", "",
             "| # | Selection | Model | DK | Model p | No-vig p | EV/u |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows[:top], 1):
        lines.append(f"| {i} | {r['what']} | {r['model']} | {r['price']} | {r['p']:.3f} | {r['nv']:.3f} | {r['ev']:+.3f} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--u1")
    ap.add_argument("--d2")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    u1 = list(csv.DictReader(open(a.u1))) if a.u1 else []
    d2 = json.loads(Path(a.d2).read_text()) if a.d2 else {}
    p = Path(a.out)
    p.write_text(render(u1, d2, a.top))
    p.chmod(0o600)


if __name__ == "__main__":
    main()
