"""EXPERIMENTAL — UNPROVEN card: NFL Receiving Yards Overs (owner go 2026-12-26, "Over").

Not a validated edge. The rule comes from one in-sample observation (line replay, Weeks 12-15: DK Receiving
Yards Overs hit +0.060 [+0.012, +0.104] more often than the multiplicative no-vig price, n 498, 42 games).
It is frozen here and tracked forward, separately from validated results. Rule (see PREREG.md):
  p_over = DK no-vig P(Over) + SHIFT (half the observed effect); EV at the offered DK Over price;
  keep EV >= MIN_EV; max one per player; top MAX_PLAYS by EV; STAKE_U each; DK two-sided rows only.
"""
import argparse, json, math, sys
from pathlib import Path

SHIFT, MIN_EV, MAX_PLAYS, STAKE_U = 0.03, 0.02, 3, 0.25
MARKETS = {"reception_yds"}
LABEL = "EXPERIMENTAL — UNPROVEN (not a validated edge)"


def dec(american):
    a = float(american)
    if not math.isfinite(a) or -100 < a < 100:
        raise ValueError("bad American price")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def build(rows):
    """rows: dicts with player, market, line, over, under (DK American). Returns (plays, refused)."""
    cands, refused = [], []
    for r in rows:
        if r.get("market") not in MARKETS:
            continue
        try:
            do, du = dec(r["over"]), dec(r["under"])
            line = float(r["line"])
        except (KeyError, TypeError, ValueError):
            refused.append((r.get("player"), "missing or bad two-sided price")); continue
        po, pu = 1 / do, 1 / du
        if not 1.0 < po + pu < 1.15:
            refused.append((r.get("player"), "two-sided overround out of range")); continue
        nv = po / (po + pu)
        p = min(0.99, nv + SHIFT)
        ev = p * do - 1
        if ev >= MIN_EV and math.isfinite(line):
            cands.append({"player": r["player"], "market": "Receiving Yards", "side": "Over", "line": line,
                          "price": r["over"], "dk_novig_p": round(nv, 4), "card_p": round(p, 4),
                          "ev": round(ev, 4), "stake_u": STAKE_U, "label": LABEL})
    cands.sort(key=lambda c: (-c["ev"], c["player"]))
    plays, seen = [], set()
    for c in cands:
        if c["player"] in seen:
            continue
        seen.add(c["player"]); plays.append(c)
        if len(plays) == MAX_PLAYS:
            break
    return plays, refused


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--props", required=True, help="priced props JSON ({rows:[...]} or a list)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = json.loads(Path(a.props).read_text())
    plays, refused = build(d["rows"] if isinstance(d, dict) else d)
    out = {"label": LABEL, "rule": {"shift": SHIFT, "min_ev": MIN_EV, "max_plays": MAX_PLAYS, "stake_u": STAKE_U},
           "validated": False, "plays": plays, "refused": refused}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"plays": len(plays), "refused": len(refused)}))


if __name__ == "__main__":
    sys.exit(main())
