"""CBB card display wrapper (Risk Lock option B, owner decision 2026-12-03). Display only; PAPER / 0u card.

The frozen engine ``sportsedge_cbb_model.py`` is restored byte-for-byte to its verified fingerprint
(git blob 8bbe83b7a17d184b3521094b40e00be66ba0f852). All star/flame presentation policy lives HERE:

* Documented display thresholds (docs/models/CBB_README.md): blended EV >= 8% -> 5 stars, >= 5% -> 4, >= 3% -> 3,
  >= 1.5% -> 2, else 1. Flames on 4-5 star plays (as documented for the MLB/CFB/NHL cards).
* Owner ruling (#57 comment 7368158238, 2026-12-02): every play gets a star rating out of 5 and the best plays get
  flames; display only, ranking stays by EV; no 0-100 score; no validation/status labels on individual plays.
  The card as a whole stays PAPER / 0u.
* Ratings are a display of blended EV, not a calibrated confidence claim.

This wrapper never changes a projection, probability, price, EV, selection or ordering: it calls the frozen
``run_card`` unchanged (its legacy card files go to a discarded temp dir) and only sets display fields and writes
the two card files.
"""
import csv, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import sportsedge_cbb_model as engine  # noqa: E402  (frozen; read-only use)

STAR_THRESHOLDS = ((0.08, 5), (0.05, 4), (0.03, 3), (0.015, 2))
FLAME_MIN_STARS = 4
LABEL_KEYS = ("confidence_label", "status")


def display_stars(ev):
    """Documented display tiers of blended EV. Presentation only."""
    for thr, s in STAR_THRESHOLDS:
        if ev >= thr:
            return s
    return 1


def apply_display(rows, show_rating=True):
    for r in rows:
        for k in LABEL_KEYS:
            r.pop(k, None)
        if show_rating:
            r["stars"] = display_stars(r["blend_ev"])
            r["flame"] = r["stars"] >= FLAME_MIN_STARS
        else:
            r["stars"], r["flame"] = None, False
    return rows


def rating_text(r):
    if r["stars"] is None:
        return "UNRATED"
    return "\u2605" * r["stars"] + (" \U0001F525" if r["flame"] else "")


def write_card(rows, dropped, projs, stacks, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cols = ["rank", "stars", "flame", "type", "bet", "price", "proj", "model_p", "market_p", "blend_p", "raw_ev", "blend_ev"]
    with open(os.path.join(out_dir, "cbb_card.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(cols)
        for i, r in enumerate(rows, 1):
            w.writerow([i, "" if r["stars"] is None else r["stars"], int(bool(r["flame"])), r["type"], r["bet"], r["price"],
                        "" if r["proj"] is None else f"{r['proj']:.1f}"] + [f"{r[c]:.4f}" for c in cols[7:]])
    L = ["# SportsEdge CBB Run It Card", "", "PAPER / 0u. Stars and flames display blended EV (cut points in cbb_card_display.py); not a calibrated confidence.",
         "", "## Projections", "| Game | Home | Away | Total | Poss | Notes |", "|---|---|---|---|---|---|"]
    for gid, (g, p) in projs.items():
        L.append(f"| {g['away']}@{g['home']} | {p['home_pts']:.1f} | {p['away_pts']:.1f} | {p['total']:.1f} | {p['poss']:.1f} | {'; '.join(p['notes'])} |")
    L += ["", "## Plays (ranked by blended EV)", "| # | Rating | Bet | Price | Model blend% | Raw EV | Blend EV |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        L.append(f"| {i} | {rating_text(r)} | {r['bet']} | {r['price']} | {100*r['blend_p']:.1f}% | {100*r['raw_ev']:+.1f}% | {100*r['blend_ev']:+.1f}% |")
    L += ["", "## Same-signal stacks (correlated, size down)"] + [f"- {k}: {', '.join(v)}" for k, v in stacks.items()]
    L += ["", f"## Dropped (contradict projection): {len(dropped)}"] + [f"- {d}" for d in dropped]
    with open(os.path.join(out_dir, "cbb_card.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")


def run_card(inputs, out_dir=".", show_rating=True):
    """Frozen engine run, then the display policy. Numbers are the engine's, untouched."""
    with tempfile.TemporaryDirectory() as scratch:
        res = engine.run_card(inputs, out_dir=scratch)
    apply_display(res["rows"], show_rating)
    write_card(res["rows"], res["dropped"], res["projections"], res["stacks"], out_dir)
    return res


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "samples"
    res = run_card({k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games", "injuries", "odds", "props")},
                   out_dir=sys.argv[2] if len(sys.argv) > 2 else "out")
    print(f"{len(res['rows'])} plays, {len(res['dropped'])} dropped")
