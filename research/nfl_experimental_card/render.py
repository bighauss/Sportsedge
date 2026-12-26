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
import math
from decimal import Decimal
from pathlib import Path

ONE_SIDED_VIG = 1.045  # models/nfl/runit_ledger.py
ALT_MARKETS = {"Alt Spread", "Alt Total", "Alt Team Total"}
GAP = 0.12  # RISK_POLICY.md: a model/market gap over 12 points is HOLD (usually missing QB/injury/role news)
LABEL = "EXPERIMENTAL / UNVALIDATED / PAPER 0u"
TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}  # = nfl_usage_props


def team_code(t):
    t = str(t or "").strip().upper()
    return TEAM_ALIAS.get(t, t)


def dec(a):
    a = float(a)
    if not math.isfinite(a) or not a.is_integer() or abs(a) < 100:
        raise ValueError(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def decisive_probability(p, q):
    """P(win | not a push), the basis of the quoted no-vig price."""
    return p / (p + q) if p + q > 0 else None


def prop_rows(u1):
    out, skipped = [], {}
    for r in u1:
        if r.get("status") != "PROJECTED":
            skipped[r.get("status") or "UNKNOWN"] = skipped.get(r.get("status") or "UNKNOWN", 0) + 1
            continue
        try:
            po, pu = float(r["p_over"]), float(r["p_under"])
            pp = float(r.get("p_push") or 0)
            if not all(math.isfinite(p) and 0 <= p <= 1 for p in (po, pu, pp)):
                raise ValueError("invalid probability")
            if abs(po + pu + pp - 1) > 0.00002:
                raise ValueError("probability mass")
        except (KeyError, ValueError, TypeError):
            skipped["PROBABILITY_INVALID"] = skipped.get("PROBABILITY_INVALID", 0) + 1
            continue
        try:
            do = dec(r["price_over"])
            du = dec(r["price_under"]) if str(r.get("price_under") or "").strip() else None
        except (KeyError, ValueError, TypeError):
            skipped["PRICE_INVALID"] = skipped.get("PRICE_INVALID", 0) + 1
            continue
        original = r.get("original_market")
        label = original or r["market"]
        if du is None:   # one-sided DK rung "k+" = at least k (owner: priced); vig basis as runit_ledger
            p = po + pp
            what = (f"{r['player']} {label} (1-sided)" if original in ("2+ TDs", "2+ Touchdowns") and r.get("line") == "2"
                    else f"{r['player']} {r['line']}+ {label} (1-sided)")
            out.append({"original_market": original, "what": what, "model": "U1",
                        "p": p, "decisive_p": p, "nv": (1 / do) / ONE_SIDED_VIG, "ev": p * do - 1, "price": r["price_over"], "teams": {r.get("team")}})
            continue
        nv = (1 / do) / (1 / do + 1 / du)
        for side, p, q, d, price in (("Over", po, pu, do, r["price_over"]), ("Under", pu, po, du, r["price_under"])):
            out.append({"original_market": original, "what": f"{r['player']} {side} {r['line']} {label}", "model": "U1",
                        "p": p, "decisive_p": decisive_probability(p, q), "nv": nv if side == "Over" else 1 - nv, "ev": p * (d - 1) - q, "price": price,
                        "teams": {r.get("team")}})
    return out, skipped


# Only exact binary selections have a known opposite. Multiway prices never
# become arbitrary "not A" labels.
STAT_OU = {"team_yards", "team_pass_yards", "team_rush_yards", "turnovers",
           "fg_made", "longest_fg", "punts", "first_downs", "team_touchdowns",
           "defensive_touchdowns"}
YES_NO = {"overtime", "reach_x", "both_halves", "exact_score"}


def _selection_opposite(market, selection):
    if market in STAT_OU:
        return {"over": "under", "under": "over"}.get(selection)
    if market == "odd_even":
        return {"odd": "even", "even": "odd"}.get(selection)
    if market in YES_NO:
        return {"yes": "no", "no": "yes"}.get(selection)
    if market == "winning_margin" and selection in ("yes", "p"):
        return "no"
    return None


def game_rows(d2):
    out, skipped = [], {}
    for r in d2.get("rows", []):
        paired = r.get("selection") is None or (
            r.get("price_b") is not None and bool(str(r["price_b"]).strip()))
        try:
            probs = [r["p_a"], r["p_b"], r["p_push"], r["market_a"]]
            if not all(isinstance(p, (int, float)) and not isinstance(p, bool)
                       and math.isfinite(p) and 0 <= p <= 1 for p in probs):
                raise ValueError("invalid probability")
            if abs(sum(probs[:3]) - 1) > 0.00016:
                raise ValueError("probability mass")
            if not math.isfinite(r["ev_a"]):
                raise ValueError("invalid EV")
            if paired and not math.isfinite(r["ev_b"]):
                raise ValueError("invalid EV")
        except (KeyError, ValueError, TypeError):
            skipped["PROBABILITY_INVALID"] = skipped.get("PROBABILITY_INVALID", 0) + 1
            continue
        try:
            dec(r["price_a"])
            if paired:
                dec(r["price_b"])
        except (KeyError, ValueError, TypeError):
            skipped["PRICE_INVALID"] = skipped.get("PRICE_INVALID", 0) + 1
            continue
        period = r.get("period") or "FG"
        original = r.get("original_market")
        parlay_only = original in ALT_MARKETS
        meta = {"original_market": original, "parlay_only": parlay_only}
        if r.get("selection") is not None:
            extra = f" ({r['params']})" if r.get("params") else ""
            side = f" {r['side']}" if r.get("side") else ""
            line = f" {r['line']}" if r.get("line") not in (None, "") else ""
            opposite = _selection_opposite(r["market"], r["selection"]) if paired else None
            if paired and opposite is None:
                skipped["SELECTION_COMPLEMENT_UNVERIFIED"] = skipped.get("SELECTION_COMPLEMENT_UNVERIFIED", 0) + 1
                continue
            sides = [(r["selection"], r["p_a"], r["market_a"], r["ev_a"], r["price_a"])]
            if paired:
                sides.append((opposite, r["p_b"], 1 - r["market_a"], r["ev_b"], r["price_b"]))
            for selection, prob, nv, ev, price in sides:
                base = f"{r['away']}@{r['home']} {period} {r['market']}{side} {selection}{line}{extra}"
                out.append({**meta, "what": base + (f" [DK: {original}]" if original else ""),
                            "model": "D2", "p": prob,
                            "decisive_p": decisive_probability(prob, r["p_b"] if selection == r["selection"] else r["p_a"]),
                            "nv": nv, "ev": ev, "price": price,
                            "teams": {r["home"], r["away"]}})
            continue
        sa = r["side"] if r["market"] != "total" else "over"
        sb = {"home": "away", "away": "home"}.get(sa, "under")
        if r["market"] == "team_total":
            sa, sb = f"{r['side']} over", f"{r['side']} under"
        label = original or r["market"]
        base = f"{r['away']}@{r['home']} {period} {label}".strip()
        for s, p, nv, ev, price in ((sa, r["p_a"], r["market_a"], r["ev_a"], r["price_a"]),
                                    (sb, r["p_b"], 1 - r["market_a"], r["ev_b"], r["price_b"])):
            line = r["line"] if r["line"] not in (None, "") else ""
            # Complementary spreads carry the opposing handicap even when the
            # older capture did not include an original DK label.
            if r["market"] == "spread" and s == sb:
                opposite = -Decimal(str(line))
                line = "0" if opposite == 0 else format(opposite, "+f")
            what = f"{base} {line} {s}" if line != "" else f"{base} {s}"
            out.append({**meta, "what": what, "model": "D2", "p": p,
                        "decisive_p": decisive_probability(p, r["p_b"] if s == sa else r["p_a"]), "nv": nv, "ev": ev, "price": price,
                        "teams": {r["home"], r["away"]}})
    for s in d2.get("skipped", []):
        k = s["reason"].split(":")[0]
        skipped[k] = skipped.get(k, 0) + 1
    return out, skipped


def render(u1, d2, top=40, hold_teams=()):
    """hold_teams: teams with an unmodelled QB change (Out/Doubtful); every row touching them is withheld."""
    pr, ps = prop_rows(u1)
    gr, gs = game_rows(d2)
    allr = sorted(pr + gr, key=lambda x: -x["ev"])
    hold = {team_code(t) for t in hold_teams}
    # fail closed: a row whose team is missing cannot be cleared of a held QB change
    qb = [r for r in allr if hold and ({team_code(t) for t in r["teams"]} & (hold | {""}))]
    no_decisive = [r for r in allr if r not in qb and r["decisive_p"] is None]
    held = [r for r in allr if r not in qb and r not in no_decisive and r["nv"] is not None
            and abs(r["decisive_p"] - r["nv"]) > GAP]
    eligible = [r for r in allr if r not in held and r not in qb and r not in no_decisive]
    parlay = [r for r in eligible if r.get("parlay_only")]
    rows = [r for r in eligible if not r.get("parlay_only")]
    lines = [f"## Experimental section: U1 props + D2 game/period ({LABEL})", "",
             f"Priced sides: {len(rows)} eligible for the experimental singles section (U1 {len(pr)}, D2 {len(gr)} total before holds). Skipped U1: {ps or 0}. Skipped D2: {gs or 0}.", "",
             "D2 game-model EV is model/market disagreement, not a validated edge.", "",
             *([f"**Challenger run, not production D2:** {d2['venue_challenger']}", ""] if d2.get("venue_challenger") else []),
             "Model p is unconditional win mass; DK no-vig p and the gap hold compare probabilities conditional on a decisive result. EV includes pushes.", "",
             "| # | Selection | Model | DK | Model p | No-vig p | EV/u |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows[:top], 1):
        lines.append(f"| {i} | {r['what']} | {r['model']} | {r['price']} | {r['p']:.3f} | {'-' if r['nv'] is None else format(r['nv'], '.3f')} | {r['ev']:+.3f} |")
    if parlay:
        lines += ["", f"### Parlay/SGP only — {len(parlay)} priced sides (not ranked singles)", ""]
        lines += [f"- {r['what']} (DK {r['price']}): model p {r['p']:.3f}, disagreement EV {r['ev']:+.3f}"
                  for r in parlay]
    if held:
        lines += ["", f"### Withheld: model vs DK gap > {GAP:.2f} (conditional on decisive result): {len(held)} sides (check QB/injury/role before any use)", ""]
        lines += [f"- {r['what']} ({r['model']}, DK {r['price']}): conditional model {r['decisive_p']:.3f} vs DK {r['nv']:.3f}"
                  for r in held if r["ev"] > 0]
    if no_decisive:
        lines += ["", f"### Withheld: NO_DECISIVE_MASS: {len(no_decisive)} sides"]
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
