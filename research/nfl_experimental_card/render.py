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

ONE_SIDED_VIG = 1.045  # models/nfl/runit_ledger.py
GAP = 0.15  # larger model/market gaps are usually missing QB/injury/role information
LABEL = "EXPERIMENTAL / UNVALIDATED / PAPER 0u"
TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}  # = nfl_usage_props


def team_code(t):
    t = str(t or "").strip().upper()
    return TEAM_ALIAS.get(t, t)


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
            po, pu = float(r["p_over"]), float(r["p_under"])
            do = dec(r["price_over"])
            du = dec(r["price_under"]) if str(r.get("price_under") or "").strip() else None
        except (KeyError, ValueError, TypeError):
            skipped["PRICE_INVALID"] = skipped.get("PRICE_INVALID", 0) + 1
            continue
        if du is None:   # one-sided DK rung "k+" = at least k (owner: priced); vig basis as runit_ledger
            p = po + float(r.get("p_push") or 0)
            out.append({"what": f"{r['player']} {r['line']}+ {r['market']} (1-sided)", "model": "U1",
                        "p": p, "nv": (1 / do) / ONE_SIDED_VIG, "ev": p * do - 1, "price": r["price_over"], "teams": {r.get("team")}, "fixture_claim": r.get("game")})
            continue
        nv = (1 / do) / (1 / do + 1 / du)
        for side, p, q, d, price in (("Over", po, pu, do, r["price_over"]), ("Under", pu, po, du, r["price_under"])):
            out.append({"what": f"{r['player']} {side} {r['line']} {r['market']}", "model": "U1",
                        "p": p, "nv": nv if side == "Over" else 1 - nv, "ev": p * (d - 1) - q, "price": price,
                        "teams": {r.get("team")}, "fixture_claim": r.get("game")})
    return out, skipped


def game_rows(d2):
    out = []
    for r in d2.get("rows", []):
        if r.get("selection") is not None:
            extra = f" ({r['params']})" if r.get("params") else ""
            side = f" {r['side']}" if r.get("side") else ""
            line = f" {r['line']}" if r.get("line") not in (None, "") else ""
            base = f"{r['away']}@{r['home']} {r['period']} {r['market']}{side} {r['selection']}{line}{extra}"
            out.append({"what": base, "model": "D2", "p": r["p_a"], "nv": r["market_a"], "ev": r["ev_a"],
                        "price": r["price_a"], "teams": {r["home"], r["away"]}})
            continue
        sa = r["side"] if r["market"] != "total" else "over"
        sb = {"home": "away", "away": "home"}.get(sa, "under")
        if r["market"] == "team_total":
            sa, sb = f"{r['side']} over", f"{r['side']} under"
        base = f"{r['away']}@{r['home']} {r['period']} {r['market']} {r['line'] or ''}".strip()
        for s, p, nv, ev, price in ((sa, r["p_a"], r["market_a"], r["ev_a"], r["price_a"]),
                                    (sb, r["p_b"], 1 - r["market_a"], r["ev_b"], r["price_b"])):
            out.append({"what": f"{base} {s}", "model": "D2", "p": p, "nv": nv, "ev": ev, "price": price,
                        "teams": {r["home"], r["away"]}})
    skipped = {}
    for s in d2.get("skipped", []):
        k = s["reason"].split(":")[0]
        skipped[k] = skipped.get(k, 0) + 1
    return out, skipped


def fixture_members(d2):
    """Map a club to candidate pairs, including valid identities from unpriced D2 rows."""
    by_team = {}
    for section in ("rows", "skipped"):
        for r in d2.get(section, []):
            home, away = team_code(r.get("home")), team_code(r.get("away"))
            if not home or not away or home == away:
                continue
            pair = frozenset((home, away))
            for team in pair:
                by_team.setdefault(team, set()).add(pair)
    return by_team


def qb_held(row, hold, by_team):
    teams = {team_code(t) for t in row["teams"]}
    if not hold:
        return False
    if teams & (hold | {""}):
        return True
    if row["model"] != "U1":
        return False
    team, = teams  # a U1 side initially identifies only the player's club
    candidates = by_team.get(team, set())
    if len(candidates) != 1:
        return True  # can't verify that the opponent is outside the hold
    pair, = candidates
    claim = str(row.get("fixture_claim") or "").strip()
    if claim:
        parts = [team_code(x) for x in claim.split("@")]
        if len(parts) != 2 or frozenset(parts) != pair:
            return True
    return bool(pair & hold)


def render(u1, d2, top=40, hold_teams=()):
    """Hold both clubs in a QB-affected fixture, including opponent player props."""
    pr, ps = prop_rows(u1)
    gr, gs = game_rows(d2)
    allr = sorted(pr + gr, key=lambda x: -x["ev"])
    hold = {team_code(t) for t in hold_teams}
    by_team = fixture_members(d2) if hold else {}
    qb = [r for r in allr if qb_held(r, hold, by_team)]
    held = [r for r in allr if r not in qb and r["nv"] is not None and abs(r["p"] - r["nv"]) > GAP]
    rows = [r for r in allr if r not in held and r not in qb]
    lines = [f"## Experimental section: U1 props + D2 game/period ({LABEL})", "",
             f"Priced sides: {len(rows)} (U1 {len(pr)}, D2 {len(gr)}). Skipped U1: {ps or 0}. Skipped D2: {gs or 0}.", "",
             "| # | Selection | Model | DK | Model p | No-vig p | EV/u |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows[:top], 1):
        lines.append(f"| {i} | {r['what']} | {r['model']} | {r['price']} | {r['p']:.3f} | {'-' if r['nv'] is None else format(r['nv'], '.3f')} | {r['ev']:+.3f} |")
    if held:
        lines += ["", f"### Withheld: model vs DK gap > {GAP:.2f} (check QB/injury/role before any use)", ""]
        lines += [f"- {r['what']} ({r['model']}, DK {r['price']}): model {r['p']:.3f} vs DK {r['nv']:.3f}"
                  for r in held if r["ev"] > 0]
    if qb:
        lines += ["", f"### Withheld: QB change not modelled ({', '.join(sorted(hold))}): {len(qb)} sides"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--u1")
    ap.add_argument("--d2")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--hold-teams", default="", help="comma list, e.g. NO,MIA")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    u1 = list(csv.DictReader(open(a.u1))) if a.u1 else []
    d2 = json.loads(Path(a.d2).read_text()) if a.d2 else {}
    p = Path(a.out)
    p.write_text(render(u1, d2, a.top, [t for t in a.hold_teams.split(",") if t]))
    p.chmod(0o600)


if __name__ == "__main__":
    main()
