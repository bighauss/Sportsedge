"""CBB card display wrapper (Risk Lock option B, owner decision 2026-12-03). PAPER / 0u.

The frozen engine ``sportsedge_cbb_model.py`` is restored byte-for-byte to its verified fingerprint
(git blob 8bbe83b7a17d184b3521094b40e00be66ba0f852). Presentation policy lives HERE and nowhere in the frozen file:

* Documented display thresholds (docs/models/CBB_README.md): blended EV >= 8% -> 5 stars, >= 5% -> 4, >= 3% -> 3,
  >= 1.5% -> 2, else 1; flame on 4-5 stars.
* Current policy (#630): EV from this engine is UNVALIDATED, so it cannot establish a confidence rating. Rows get
  ``stars=None``, ``confidence_label="UNVALIDATED"``, ``status="PAPER_0U"`` and the card says UNRATED, no stars, no flame.
  The thresholds are rendered only when a caller passes ``rating_certified=True`` explicitly; nothing in the repo does,
  and that requires a separate owner-approved certification.

This wrapper never changes a projection, probability, price or EV: it calls the frozen ``run_card`` unchanged and
only rewrites display fields and the two card files.
"""
import csv, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import sportsedge_cbb_model as engine  # noqa: E402  (frozen; read-only use)

STAR_THRESHOLDS = ((0.08, 5), (0.05, 4), (0.03, 3), (0.015, 2))
FLAME_MIN_STARS = 4


def display_stars(ev):
    """Documented display tiers. Presentation only; not evidence of confidence."""
    for thr, s in STAR_THRESHOLDS:
        if ev >= thr:
            return s
    return 1


def apply_display(rows, rating_certified=False):
    for r in rows:
        if rating_certified:
            r["stars"] = display_stars(r["blend_ev"])
            r["flame"] = r["stars"] >= FLAME_MIN_STARS
            r["confidence_label"] = "CERTIFIED_DISPLAY"
        else:
            r["stars"] = None
            r["confidence_label"] = "UNVALIDATED"
        r["status"] = "PAPER_0U"
    return rows


def write_card(rows, dropped, projs, stacks, out_dir, rating_certified=False):
    os.makedirs(out_dir, exist_ok=True)
    cols = ["rank", "stars", "type", "bet", "price", "proj", "model_p", "market_p", "blend_p", "raw_ev", "blend_ev",
            "confidence_label", "status"]
    with open(os.path.join(out_dir, "cbb_card.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(cols)
        for i, r in enumerate(rows, 1):
            w.writerow([i, r["stars"], r["type"], r["bet"], r["price"], "" if r["proj"] is None else f"{r['proj']:.1f}"] +
                       [f"{r[c]:.4f}" for c in cols[6:11]] + [r["confidence_label"], r["status"]])
    L = ["# SportsEdge CBB Run It Card", "", "## Projections", "| Game | Home | Away | Total | Poss | Notes |", "|---|---|---|---|---|---|"]
    for gid, (g, p) in projs.items():
        L.append(f"| {g['away']}@{g['home']} | {p['home_pts']:.1f} | {p['away_pts']:.1f} | {p['total']:.1f} | {p['poss']:.1f} | {'; '.join(p['notes'])} |")
    L += ["", "## Research estimates (ranked by blended EV; PAPER / 0u)", "Unvalidated model probabilities; not verified confidence.",
          "| # | Rating | Bet | Price | Model blend% | Raw EV | Blend EV |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        rating = ("★" * r["stars"] + (" 🔥" if r.get("flame") else "")) if rating_certified else "UNRATED"
        L.append(f"| {i} | {rating} | {r['bet']} | {r['price']} | {100*r['blend_p']:.1f}% | {100*r['raw_ev']:+.1f}% | {100*r['blend_ev']:+.1f}% |")
    L += ["", "## Same-signal stacks (correlated; research only)"] + [f"- {k}: {', '.join(v)}" for k, v in stacks.items()]
    L += ["", f"## Dropped (contradict projection): {len(dropped)}"] + [f"- {d}" for d in dropped]
    with open(os.path.join(out_dir, "cbb_card.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")


def run_card(inputs, out_dir=".", rating_certified=False):
    """Frozen engine run (its own legacy card files go to a discarded temp dir), then the display policy."""
    with tempfile.TemporaryDirectory() as scratch:
        res = engine.run_card(inputs, out_dir=scratch)
    apply_display(res["rows"], rating_certified)
    write_card(res["rows"], res["dropped"], res["projections"], res["stacks"], out_dir, rating_certified)
    return res


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "samples"
    res = run_card({k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games", "injuries", "odds", "props")},
                   out_dir=sys.argv[2] if len(sys.argv) > 2 else "out")
    print(f"{len(res['rows'])} plays, {len(res['dropped'])} dropped")
