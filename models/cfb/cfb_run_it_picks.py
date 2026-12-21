#!/usr/bin/env python3
"""CFB RUN IT card -> Phase 0 pipeline picks adapter.

The Phase 0 close-joiner consumes the pipeline picks CSV
(sport, game, pick, price, model_p, player [, bet_type]) whose pick strings
carry a market marker: "Michigan ML", "Michigan -3.5", "Over 36.5",
"Michigan Over 24.5". The frozen model's card rows do not speak that
vocabulary -- its moneyline pick is the bare team name, which the joiner
reports UNPARSEABLE, and its team-total rows carry the team in the market
field ("Michigan TT") with a bare "Over 24.5" pick. This adapter re-expresses
the runner's emitted card rows (cfb_run_it.json) in picks vocabulary without
changing any price, probability, or selection. The runner's lineage
(run_id, git_sha) and the CFBD game ID ride along as extra columns, which
the joiner carries through untouched.

Rows whose market has no picks representation are NEVER dropped silently:
each lands in the unmapped report with its reason, and the CLI exits
nonzero if any row is unmapped. One-sided props never reach the card (they
are coverage-only in cfb_run_it), so no prop market is mapped here.

Usage:
  cfb_run_it_picks.py --in cfb_run_it.json --out picks.csv
                      [--unmapped picks.unmapped.json] [--sport CFB]

PAPER / 0u. Measurement only: this changes no model, price, or card.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, os, re, sys

OUT_FIELDS = ["sport", "game", "pick", "price", "model_p", "player",
              "bet_type", "runner_market", "cfbd_game_id", "run_id", "git_sha",
              "vintage_status", "runner_sha256", "picks_adapter_sha256",
              "challenger_sha256", "injury_intake_sha256", "code_graph_sha256",
              "input_sha256", "ctx_inputs_sha256"]

OU_PICK = re.compile(r"^(Over|Under)\s+[+-]?[\d.]+$")

_ADAPTER_SHA256 = None


def adapter_sha256():
    """SHA-256 of this adapter file's own bytes, so a picks row is bound to
    the exact adapter code that produced it (mirrors the runner's stamp)."""
    global _ADAPTER_SHA256
    if _ADAPTER_SHA256 is None:
        _ADAPTER_SHA256 = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()
    return _ADAPTER_SHA256


class UnmappedError(ValueError):
    pass


def _game_teams(game):
    parts = [p.strip() for p in (game or "").split(" @ ")]
    if len(parts) != 2 or not all(parts):
        raise UnmappedError(f"game string is not '<away> @ <home>': {game!r}")
    return parts[0], parts[1]


def convert_row(row, sport="CFB", lineage=None):
    """Convert one cfb_run_it card row to a picks-CSV dict.

    Raises UnmappedError with the reason when the row cannot be mapped.
    """
    market = (row.get("market") or "").strip()
    pick = (row.get("pick") or "").strip()
    game = (row.get("game") or "").strip()
    if not market:
        raise UnmappedError("missing market")
    if not pick:
        raise UnmappedError("missing pick")
    away, home = _game_teams(game)

    bet_type = ""
    if market == "ML":
        if pick not in (away, home):
            raise UnmappedError(f"ML pick {pick!r} is neither team in game {game!r}")
        pick, bet_type = f"{pick} ML", "ML"
    elif market == "Spread":
        bet_type = "SPREAD"
    elif market == "Total":
        if not OU_PICK.match(pick):
            raise UnmappedError(f"Total pick not 'Over/Under <line>': {pick!r}")
        bet_type = "TOTAL"
    elif market == "1H Total":
        if not OU_PICK.match(pick):
            raise UnmappedError(f"1H Total pick not 'Over/Under <line>': {pick!r}")
        bet_type = "1H_TOTAL"
    elif market == "1H Spread":
        bet_type = "1H_SPREAD"
    elif market == "Alt Spread":
        bet_type = "ALT_SPREAD"     # never joined to the main spread's close
    elif market == "Alt Total":
        if not OU_PICK.match(pick):
            raise UnmappedError(f"Alt Total pick not 'Over/Under <line>': {pick!r}")
        bet_type = "ALT_TOTAL"
    elif market.endswith(" TT"):
        team = market[:-3].strip()
        if team not in (away, home):
            raise UnmappedError(f"team-total market {market!r} names neither team in game {game!r}")
        if not OU_PICK.match(pick):
            raise UnmappedError(f"team-total pick not 'Over/Under <line>': {pick!r}")
        pick = f"{team} {pick}"
        bet_type = "HOME_TT" if team == home else "AWAY_TT"
    else:
        raise UnmappedError(f"market {market!r} has no picks-CSV representation in this adapter")

    vs = row.get("vintage_status")
    if isinstance(vs, dict):
        vs = ";".join(f"{t}={vs.get(t, '')}" for t in (away, home))
    elif not isinstance(vs, str):
        vs = ""
    lineage = lineage or {}
    return {
        "sport": sport,
        "game": game,
        "pick": pick,
        "price": ("" if row.get("odds") is None else "%g" % float(row["odds"])),
        "model_p": ("" if row.get("p_model") is None else repr(float(row["p_model"]))),
        "player": "",
        "bet_type": bet_type,
        "runner_market": market,
        "cfbd_game_id": ("" if row.get("gameId") is None else str(row["gameId"])),
        "run_id": lineage.get("run_id", ""),
        "git_sha": lineage.get("git_sha", ""),
        "vintage_status": vs,
        "runner_sha256": lineage.get("runner_sha256", ""),
        "picks_adapter_sha256": adapter_sha256(),
        "challenger_sha256": lineage.get("challenger_sha256", ""),
        "injury_intake_sha256": lineage.get("injury_intake_sha256", ""),
        "code_graph_sha256": lineage.get("code_graph_sha256", ""),
        "input_sha256": row.get("input_sha256", ""),
        "ctx_inputs_sha256": row.get("ctx_inputs_sha256", ""),
    }


def adapt_doc(doc, sport="CFB"):
    """Returns (mapped, unmapped). Every card row lands in exactly one list;
    unmapped entries carry index/market/pick/reason."""
    card = doc.get("card", {})
    lineage = card.get("lineage") or doc.get("model_projections", {}).get("lineage") or {}
    mapped, unmapped = [], []
    for i, row in enumerate(card.get("rows", [])):
        try:
            mapped.append(convert_row(row, sport, lineage))
        except UnmappedError as exc:
            unmapped.append({"index": i, "market": row.get("market"),
                             "pick": row.get("pick"), "reason": str(exc)})
    return mapped, unmapped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--in", dest="inp", required=True, help="cfb_run_it.json emitted by cfb_run_it.py")
    ap.add_argument("--out", required=True)
    ap.add_argument("--unmapped", default="",
                    help="unmapped-rows JSON report (default: <out>.unmapped.json)")
    ap.add_argument("--sport", default="CFB")
    args = ap.parse_args(argv)

    with open(args.inp, encoding="utf-8") as fh:
        doc = json.load(fh)
    mapped, unmapped = adapt_doc(doc, args.sport)

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        writer.writeheader()
        writer.writerows(mapped)

    unmapped_path = args.unmapped or (args.out + ".unmapped.json")
    with open(unmapped_path, "w", encoding="utf-8") as fh:
        json.dump({"source": args.inp, "input_rows": len(doc.get("card", {}).get("rows", [])),
                   "mapped": len(mapped), "unmapped_count": len(unmapped),
                   "unmapped": unmapped}, fh, indent=1)

    print(f"cfb_run_it_picks: input={len(mapped) + len(unmapped)} mapped={len(mapped)} "
          f"unmapped={len(unmapped)} out={args.out} unmapped_report={unmapped_path}")
    for u in unmapped:
        print(f"UNMAPPED row {u['index']}: market={u['market']!r} "
              f"pick={u['pick']!r} reason={u['reason']}", file=sys.stderr)
    return 1 if unmapped else 0


if __name__ == "__main__":
    sys.exit(main())
