"""PAPER/0u forward challenger NFL-RYO1: NFL Receiving Yards Overs (successor to the retired recency slot).

Not a validated edge. The rule comes from one in-sample observation (line replay, Weeks 12-15: DK Receiving
Yards Overs hit +0.060 [+0.012, +0.104] more often than the multiplicative no-vig price, n 498, 42 games).
It is frozen here and tracked forward, separately from validated results. Rule (see PREREG.md):
  p_over = DK no-vig P(Over) + SHIFT (half the observed effect); EV at the offered DK Over price;
  keep EV >= MIN_EV; max one per player; top MAX_PLAYS by EV; 0u (paper); DK two-sided rows only.
Every eligible row is written out (per-row), not just the selections.
"""
import argparse, json, math, sys
from pathlib import Path

SHIFT, MIN_EV, MAX_PLAYS, STAKE_U = 0.03, 0.02, 3, 0.0
MARKETS = {"reception_yds"}
LABEL = "PAPER/0u FORWARD CHALLENGER — UNPROVEN (not a validated edge, not a card)"


def dec(american):
    a = float(american)
    if not math.isfinite(a) or -100 < a < 100:
        raise ValueError("bad American price")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def build(rows):
    """rows: dicts with player, market, line, over, under (DK American). Returns (plays, refused)."""
    cands, refused, eligible = [], [], []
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
        eligible.append({"player": r.get("player"), "line": line, "over": r["over"], "under": r["under"],
                         "dk_novig_p": round(nv, 4), "card_p": round(p, 4), "ev": round(ev, 4)})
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
    build.eligible = eligible
    return plays, refused


def rows_from_muse(capture_csv, inactives_csv=None):
    """Owner Muse NFL capture CSV -> card rows via tools/nfl_muse_to_bridge.convert; inactive players excluded."""
    import csv
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import nfl_muse_to_bridge as M
    cap = list(csv.DictReader(open(capture_csv, newline="")))
    ina = list(csv.DictReader(open(inactives_csv, newline=""))) if inactives_csv else []
    _, props, inactive, _ = M.convert(cap, ina)
    out = set(p.split("|")[0] for p in inactive)
    return [{"player": pl, "market": "reception_yds", "line": line, "over": o or None, "under": u or None}
            for pl, team, mk, line, o, u, _ in props if mk == "rec yds" and pl not in out]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--props", help="priced props JSON ({rows:[...]} or a list)")
    src.add_argument("--muse-capture", help="owner Muse NFL capture CSV (game, market, player, team, line, over_price, under_price)")
    ap.add_argument("--inactives", help="official inactives CSV (player, team) for --muse-capture")
    ap.add_argument("--captured-utc", help="capture time; required with --muse-capture (must precede kickoff)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.muse_capture:
        if not a.captured_utc:
            ap.error("--captured-utc is required with --muse-capture")
        rows = rows_from_muse(a.muse_capture, a.inactives)
    else:
        d = json.loads(Path(a.props).read_text())
        rows = d["rows"] if isinstance(d, dict) else d
    plays, refused = build(rows)
    out = {"label": LABEL, "rule": {"shift": SHIFT, "min_ev": MIN_EV, "max_plays": MAX_PLAYS, "stake_u": STAKE_U},
           "validated": False, "captured_utc": a.captured_utc, "plays": plays, "refused": refused,
           "eligible_rows": build.eligible}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"plays": len(plays), "refused": len(refused)}))


if __name__ == "__main__":
    sys.exit(main())
