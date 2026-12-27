"""LEAN-3 slate card (owner order 2026-12-26: "a card with zero plays is a failed card").
PAPER / 0u. Every lean is LEAN_UNVALIDATED until it beats DraftKings in the chronological test in PREREG_LEAN3.md.

What changes vs the 0.30/0.25-weighted card: nothing in any model, weight or hold. The card no longer
requires market-weighted EV > 0 to list a play. It lists the LEAN-2 selection (lean2.select: holds already
applied, owner price scope, model EV > 0, one per family, top 3 per game) for EVERY priced game, each with
price, number and reason, and tiers it:
  A  market-weighted EV (the sport's existing card weight) > 0: model and price agree after weighting;
  B  model-only EV > 0;
  C  evidence-negative: the same kind of lean lost in a chronological backtest (row field evidence=NEGATIVE,
     with evidence_note). Listed, never ranked above A/B.
A game with no lean is still listed, with the reason (held rows / no positive EV / a given text such as
"not projected"), so the denominator is whole.

Input rows: {game, market, pick, odds, line, reason, p_model, p_market, ev_raw, ev_blend}."""
import json
import sys

from lean2 import select


def _cell(s):
    """Rendered text: no '|' or line breaks (they would break or forge table rows)."""
    return " ".join(str(s).replace("|", "/").split())


def tier(r):
    if str(r.get("evidence") or "").strip().upper() == "NEGATIVE":   # historical out-of-sample record says this kind of lean loses
        return "C"
    return "A" if float(r["ev_blend"]) > 0 else "B"


def build(rows_by_sport, games, holds=None):
    holds = holds or {}
    out, ranked = [], []
    for sport in dict.fromkeys([*rows_by_sport, *games]):   # a listed sport with no rows still counts
        rows = rows_by_sport.get(sport, [])
        listed = list(dict.fromkeys(games.get(sport, [])))   # a game listed twice is one game (one stake)
        stray = sorted({r["game"] for r in rows} - set(listed))
        if stray:
            raise ValueError(f"rows for games not on the {sport} slate: {stray}")
        picks = select(rows)
        for g in listed:
            leans = [dict(sport=sport, game=g, market=r["market"], pick=r["pick"], odds=r["odds"],
                          line=r.get("line"), reason=r.get("reason", ""), p_model=r["p_model"],
                          p_market=r["p_market"], ev_raw=r["ev_raw"], ev_blend=r["ev_blend"],
                          tier=tier(r), evidence_note=r.get("evidence_note", ""), stake_u=0.25, label="LEAN_UNVALIDATED") for r in picks.get(g, [])]
            entry = dict(sport=sport, game=g, leans=leans)
            if not leans:
                n = holds.get(sport, {}).get(g, 0)
                entry["no_lean_reason"] = (n if isinstance(n, str) and n.strip() else
                                           f"{n} positive rows held by runner guards (model/market disagreement)"
                                           if n and not isinstance(n, str) else "no row with model EV > 0 inside owner price scope")
            out.append(entry)
            ranked += leans
    ranked.sort(key=lambda x: ("ABC".index(x["tier"]), -float(x["ev_raw"])))
    return {"schema": "sportsedge-lean3-slate-card-v1", "status": "PAPER / 0u / LEAN_UNVALIDATED",
            "games": out, "ranked": ranked}


def markdown(card):
    L = ["| # | Tier | Sport | Game | Pick | DK | Model p | DK no-vig p | Model EV | Wtd EV | Reason |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, x in enumerate(card["ranked"], 1):
        L.append(f"| {i} | {x['tier']} | {_cell(x['sport'])} | {_cell(x['game'])} | {_cell(x['market'])}: {_cell(x['pick'])} | "
                 f"{_cell(x['odds'])} | {float(x['p_model']):.3f} | {float(x['p_market']):.3f} | {float(x['ev_raw'])*100:+.1f}% | "
                 f"{float(x['ev_blend'])*100:+.1f}% | {_cell(x['reason'])} |")
    none = [f"- {_cell(g['sport'])} {_cell(g['game'])}: NO LEAN ({_cell(g['no_lean_reason'])})" for g in card["games"] if not g["leans"]]
    return "\n".join(L + ([""] + none if none else [])) + "\n"


if __name__ == "__main__":
    spec = json.load(open(sys.argv[1]))   # {"rows": {sport: path}, "games": {sport: [...]}, "holds": {...}}
    rows = {s: json.load(open(p)) for s, p in spec["rows"].items()}
    card = build(rows, spec["games"], spec.get("holds"))
    json.dump(card, open(sys.argv[2], "w"), indent=1)
    sys.stdout.write(markdown(card))
