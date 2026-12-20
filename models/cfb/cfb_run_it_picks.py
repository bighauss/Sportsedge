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
Alternate rows carry hashes of the exact native row and declared quote lineage,
not extra raw quote values. Output belongs in the existing private pipeline.
The optional Python read-back path requires separately pinned original bytes
and native card hash/run time; no CLI or official eligibility is enabled.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, hashlib, json, os, re, sys

if __package__:
    from . import cfb_dk_csv_intake as C
else:
    import cfb_dk_csv_intake as C

OUT_FIELDS = ["sport", "game", "pick", "price", "model_p", "player",
              "bet_type", "runner_market", "cfbd_game_id", "run_id", "git_sha",
              "vintage_status", "runner_sha256", "picks_adapter_sha256",
              "challenger_sha256", "injury_intake_sha256", "code_graph_sha256",
              "input_sha256", "ctx_inputs_sha256", "native_card_row_sha256",
              "quote_lineage_sha256", "declared_quote_lineage_status",
              "declared_run_utc", "declared_input_cutoff_utc", "alt_replay_receipt_json"]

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


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _alt_metadata(row, lineage):
    """Do not copy raw rung/anchor prices into the picks CSV or elevate a label."""
    if row.get("market") not in C.ALT_SCOPE:
        return {}
    origin = row.get("quote_lineage")
    states = {"DECLARED_CSV_ROW_REVIEW_ONLY", "DECLARED_ROW_ONLY_REVIEW_ONLY",
              "NO_RAW_ROW_LINEAGE_REVIEW_ONLY", "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY",
              "QUOTE_LINEAGE_SOURCE_MISMATCH_REVIEW_ONLY"}
    status = origin.get("status") if isinstance(origin, dict) else None
    if origin is None:
        status = "NO_RAW_ROW_LINEAGE_REVIEW_ONLY"
    elif not isinstance(status, str) or status not in states:
        status = "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY"
    try:
        return {"native_card_row_sha256": _digest(row),
                "quote_lineage_sha256": _digest(origin) if origin is not None else "",
                "declared_quote_lineage_status": status,
                "declared_input_cutoff_utc": lineage.get("forecast_cutoff_utc", "")}
    except (TypeError, ValueError):
        raise UnmappedError("alternate lineage is not canonical JSON") from None


def _alt_replay_receipt(card, replay):
    """Only the explicitly pinned Python path may attach the review-only receipt."""
    if not isinstance(replay, dict) or set(replay) != {
            "raw_csv", "raw_games_json", "capture_date", "csv_sha256", "games_sha256",
            "forecast_utc", "card_sha256"}:
        raise UnmappedError("ALT_PICKS_REPLAY_PINS_REQUIRED")
    try:
        run = dt.datetime.fromisoformat(card["run_utc"].replace("Z", "+00:00"))
        forecast = replay["forecast_utc"]
        if not isinstance(forecast, dt.datetime) or forecast.utcoffset() is None or run != forecast:
            raise UnmappedError("ALT_PICKS_REPLAY_RUN_CLOCK_MISMATCH")
        if _digest(card) != replay["card_sha256"]:
            raise UnmappedError("ALT_PICKS_REPLAY_CARD_PIN_MISMATCH")
        receipt = C.verify_alt_card_rows(replay["raw_csv"], replay["raw_games_json"],
                                         replay["capture_date"], card["rows"],
                                         csv_sha256=replay["csv_sha256"], games_sha256=replay["games_sha256"],
                                         forecast_utc=forecast)
        return _canonical(dict(receipt, card_sha256=replay["card_sha256"]))
    except C.IntakeError as exc:
        raise UnmappedError(str(exc)) from None
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, UnmappedError):
            raise
        raise UnmappedError("ALT_PICKS_REPLAY_INVALID_EVIDENCE") from None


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
        "native_card_row_sha256": "", "quote_lineage_sha256": "", "declared_quote_lineage_status": "",
        "declared_run_utc": "", "declared_input_cutoff_utc": "", "alt_replay_receipt_json": "",
        **_alt_metadata(row, lineage),
    }


def adapt_doc(doc, sport="CFB", *, alt_replay=None):
    """Returns (mapped, unmapped). Every card row lands in exactly one list;
    unmapped entries carry index/market/pick/reason. Explicit replay is a
    fail-closed, private offline check for presented alternate rows only.
    A failed replay does not fall back to a successful receipt."""
    card = doc.get("card", {})
    lineage = card.get("lineage") or doc.get("model_projections", {}).get("lineage") or {}
    receipt = _alt_replay_receipt(card, alt_replay) if alt_replay is not None else ""
    mapped, unmapped = [], []
    for i, row in enumerate(card.get("rows", [])):
        try:
            typed = convert_row(row, sport, lineage)
            if row.get("market") in C.ALT_SCOPE:
                typed.update(declared_run_utc=card.get("run_utc", ""), alt_replay_receipt_json=receipt)
            mapped.append(typed)
        except UnmappedError as exc:
            if receipt and row.get("market") in C.ALT_SCOPE:
                raise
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
