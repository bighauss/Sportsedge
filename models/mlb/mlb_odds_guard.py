"""Versioned MLB odds input-validation and deterministic pairing guard.

Wraps the SHA-frozen models/mlb/sportsedge_mlb_model.py::_pair_game_odds
without modifying any frozen file or pricing math. Input validation only:
  1. Fail-closed on blank/missing sportsbook (BLANK_BOOK).
  2. Fail-closed on missing/non-numeric/non-finite line for line-bearing markets
     (RL, TOTAL, TT_AWAY, TT_HOME, F5_TOTAL).
  3. Disambiguate opposite-sign alternate RL pairs (e.g. home -1.5 / away +1.5
     vs. home +1.5 / away -1.5) via signed home-equivalent line keys before
     delegating each disjoint two-sided bucket to frozen _pair_game_odds.
  4. Canonical deterministic ordering of both keys and paired rows independent
     of input row permutation.
  5. Hold an offer when any copy of it has an unreadable price: the readable copy is not undisputed.
  6. Refuse lines that cannot exist (totals at or below zero, anything off the half-run grid), a
     moneyline that carries a handicap, and a `period` label that contradicts the market.
  7. Read DK / DraftKings as one book; `books` shuts out every other one.

run_guarded_card() is the native card with this pairing and the same checks on prop offers. The frozen
run_card pairs offers by itself, so calling it directly skips everything above:

    python -m models.mlb.mlb_odds_guard INPUT_FOLDER --out PRIVATE_FOLDER

Research-only. PAPER / 0u. Zero families are validated.
"""
from __future__ import annotations

import argparse
import math
import os
import re
import tempfile
import types
from typing import Any

try:
    from models.mlb import sportsedge_mlb_model as _frozen_mlb
except ImportError:  # pragma: no cover
    import sportsedge_mlb_model as _frozen_mlb  # type: ignore

SCHEMA = "sportsedge-mlb-odds-guard-v1"
LINE_REQUIRED_MARKETS = frozenset({"RL", "TOTAL", "TT_AWAY", "TT_HOME", "F5_TOTAL"})
MARKET_SELECTIONS = {
    "ML": frozenset({"home", "away"}),
    "RL": frozenset({"home", "away"}),
    "F5_ML": frozenset({"home", "away"}),
    "TOTAL": frozenset({"over", "under"}),
    "TT_AWAY": frozenset({"over", "under"}),
    "TT_HOME": frozenset({"over", "under"}),
    "F5_TOTAL": frozenset({"over", "under"}),
    "NRFI": frozenset({"nrfi", "yrfi"}),
}

_TOTALS = LINE_REQUIRED_MARKETS - {"RL"}
_FULL = frozenset({"FG", "GAME", "FULL", "FULLGAME", "REG", "REGULATION", "9INNINGS"})
_FIVE = frozenset({"F5", "1ST5", "1ST5INNINGS", "FIRST5", "FIRST5INNINGS", "FIRSTFIVE", "FIRSTFIVEINNINGS", "5INNINGS"})
_FIRST = frozenset({"1ST", "1STINNING", "FIRSTINNING", "1IN", "I1", "1I", "F1"})


def book_id(raw: Any) -> str:
    """Upper-case book name; the spellings of DraftKings become DK. '' when missing."""
    b = raw.strip().upper() if isinstance(raw, str) else ""
    return "DK" if b.replace(" ", "") == "DRAFTKINGS" else b


def _period_fits(market: str, raw: Any) -> bool:
    """False when the row says it is for another part of the game than its market."""
    p = re.sub(r"[^A-Z0-9]", "", str(raw if raw is not None else "").upper())
    return p == "" or p in (_FIVE if market.startswith("F5_") else _FULL | _FIRST if market == "NRFI" else _FULL)


def _parse_finite_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        raw = s
    try:
        val = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(val):
        return None
    return 0.0 if val == 0.0 else val


def validate_odds_row(row: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Validate one odds row fail-closed. Returns (normalized_row, None) or (None, reason)."""
    if not isinstance(row, dict):
        return None, "INVALID_ROW"

    book = book_id(row.get("book"))
    if not book:
        return None, "BLANK_BOOK"

    market = row.get("market")
    if not isinstance(market, str) or market not in MARKET_SELECTIONS:
        return None, "UNSUPPORTED_MARKET"

    raw_sel = row.get("selection")
    if not isinstance(raw_sel, str):
        return None, "INVALID_SELECTION"
    selection = raw_sel.strip().lower()
    if selection not in MARKET_SELECTIONS[market]:
        return None, "INVALID_SELECTION"
    if not _period_fits(market, row.get("period")):
        return None, "PERIOD_CONTRADICTS_MARKET"

    raw_line = row.get("line")
    if market in LINE_REQUIRED_MARKETS:
        line_val = _parse_finite_float(raw_line)
        if line_val is None:
            return None, "MISSING_OR_INVALID_LINE"
        if 2 * line_val != int(2 * line_val) or market in _TOTALS and line_val <= 0:
            return None, "IMPOSSIBLE_LINE"
    else:
        if raw_line is None or (isinstance(raw_line, str) and not raw_line.strip()):
            line_val = 0.0
        else:
            line_val = _parse_finite_float(raw_line)
            if line_val is None:
                return None, "MISSING_OR_INVALID_LINE"
        if line_val not in ((0.0, 0.5) if market == "NRFI" else (0.0,)):      # DK writes NRFI as under 0.5
            return None, "LINE_ON_A_MARKET_WITHOUT_ONE"

    price_val = _parse_finite_float(row.get("price"))
    if price_val is None or int(price_val) != price_val or abs(price_val) < 100:
        return None, "INVALID_PRICE"

    norm = dict(row)
    norm["book"] = book
    norm["market"] = market
    norm["selection"] = selection
    norm["line"] = line_val
    norm["price"] = int(price_val)
    return norm, None


def canonical_line_key(market: str, selection: str, line: float) -> float:
    """Return signed home-equivalent line for RL, exact line for totals, 0.0 for ML/NRFI."""
    if market == "RL":
        signed = line if selection == "home" else -line
        return 0.0 if signed == 0.0 else signed
    if market in LINE_REQUIRED_MARKETS:
        return 0.0 if line == 0.0 else line
    return 0.0


def audit_pair_game_odds(odds_rows: list[dict[str, Any]], gid: str, *, books=None) -> dict[str, Any]:
    """Validate, disambiguate, canonically sort, and delegate to frozen _pair_game_odds.

    books: ids (book_id) whose offers may be used; None takes every named book."""
    game_rows = [r for r in odds_rows if isinstance(r, dict) and r.get("game_id") == gid]
    rejected: list[dict[str, Any]] = []
    buckets: dict[tuple[str, float, str], list[dict[str, Any]]] = {}
    held: set[tuple[str, float, str]] = set()

    for row in game_rows:
        norm, reason = validate_odds_row(row)
        if reason == "INVALID_PRICE":
            # Same offer with a price nobody can read: remember it, so its other copy is held too.
            seen = validate_odds_row({**row, "price": 100})[0]
            held.add((seen["market"], canonical_line_key(seen["market"], seen["selection"], seen["line"]), seen["book"]))
        if norm is not None and books is not None and norm["book"] not in books:
            norm, reason = None, "BOOK_NOT_ALLOWED"
        if reason is not None or norm is None:
            rejected.append({
                "reason": reason or "INVALID_ROW",
                "market": str(row.get("market") or ""),
                "book": str(row.get("book") or ""),
                "selection": str(row.get("selection") or ""),
            })
            continue
        lkey = canonical_line_key(norm["market"], norm["selection"], norm["line"])
        bkey = (norm["market"], lkey, norm["book"])
        buckets.setdefault(bkey, []).append(norm)

    pairs: dict[tuple[str, float, str], list[dict[str, Any]]] = {}
    for bkey in sorted(buckets.keys()):
        bucket = sorted(buckets[bkey], key=lambda r: (r["selection"], r["price"], r["line"]))
        if bkey in held:
            rejected.append({
                "reason": "CONFLICTING_UNREADABLE_COPY",
                "market": bkey[0],
                "book": bkey[2],
                "selection": ",".join(r["selection"] for r in bucket),
            })
            continue
        if len(bucket) != 2 or {r["selection"] for r in bucket} != MARKET_SELECTIONS[bkey[0]]:
            rejected.append({
                "reason": "INCOMPLETE_OR_AMBIGUOUS_PAIR",
                "market": bkey[0],
                "book": bkey[2],
                "selection": ",".join(r["selection"] for r in bucket),
            })
            continue
        # Delegate each disjoint two-sided bucket to the frozen MLB pairer.
        frozen_out = _frozen_mlb._pair_game_odds(bucket, gid)
        if len(frozen_out) != 1:
            rejected.append({
                "reason": "FROZEN_PAIRER_REJECTED",
                "market": bkey[0],
                "book": bkey[2],
                "selection": ",".join(r["selection"] for r in bucket),
            })
            continue
        pair_rows = next(iter(frozen_out.values()))
        pairs[bkey] = sorted(pair_rows, key=lambda r: (r["selection"], r["price"], r["line"]))

    rejected.sort(key=lambda r: (r["reason"], r["market"], r["book"], r["selection"]))
    return {
        "schema": SCHEMA,
        "status": "PAPER_0U",
        "game_id": gid,
        "pairs": pairs,
        "rejected": rejected,
    }


def safe_pair_game_odds(
    odds_rows: list[dict[str, Any]], gid: str
) -> dict[tuple[str, float, str], list[dict[str, Any]]]:
    """Return canonically ordered, validated two-sided odds pairs for gid."""
    return audit_pair_game_odds(odds_rows, gid)["pairs"]


# -- props and the whole card ------------------------------------------------------------------------
PITCHER_PROPS, BATTER_PROPS = frozenset({"K", "OUTS"}), frozenset({"HITS", "TB", "HR"})


def _held(row: dict[str, Any], reason: str, market: Any = None) -> dict[str, str]:
    out = {k: str(row.get(k) or "") for k in ("game_id", "market", "book", "selection", "player_id")}
    return {**out, "market": str(market or row.get("market") or ""), "reason": reason}


def _price(raw: Any) -> int | None:
    x = _parse_finite_float(raw)
    return int(x) if x is not None and x == int(x) and abs(x) >= 100 else None


def clean_props(inp: dict[str, Any], gids, books=None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """(prop offers fit to price, held ones). Equal copies collapse to one; copies that differ are all held."""
    who = {}
    for g in inp["games"]:
        who[g["game_id"]] = ({str(g.get(s + "_sp_id") or "") for s in ("away", "home")} - {""},
                             {r.get("player_id") for r in inp["lineups"] if r.get("game_id") == g["game_id"]})
    good: dict[tuple, dict[str, Any]] = {}
    bad, held = set(), []
    for r in inp["prop_odds"]:
        gid, market, book, line = r.get("game_id"), r.get("market"), book_id(r.get("book")), _parse_finite_float(r.get("line"))
        over, under = _price(r.get("over_price")), _price(r.get("under_price"))
        why = "GAME_NOT_ON_SLATE" if gid not in gids else "BLANK_BOOK" if not book else \
            "BOOK_NOT_ALLOWED" if books is not None and book not in books else \
            "UNSUPPORTED_MARKET" if market not in PITCHER_PROPS | BATTER_PROPS else \
            "PLAYER_NOT_IN_THIS_GAME" if r.get("player_id") not in who[gid][market in BATTER_PROPS] else \
            "MISSING_OR_INVALID_LINE" if line is None else \
            "IMPOSSIBLE_LINE" if line < 0 or 2 * line != int(2 * line) else \
            "WHOLE_NUMBER_PROP_PUSH_NOT_MODELLED" if line == int(line) else None      # the frozen model pays the under on a tie
        if why:
            held.append(_held(r, why))
            continue
        key = (gid, r["player_id"], market, line, book)
        if over is None or under is None:
            held.append(_held(r, "INVALID_PRICE"))
            bad.add(key)
            continue
        new = {**r, "book": book, "line": line, "over_price": over, "under_price": under}
        if key in good and (good[key]["over_price"], good[key]["under_price"]) != (over, under):
            bad.add(key)
        good.setdefault(key, new)
    held += [_held(v, "CONFLICTING_COPIES") for k, v in good.items() if k in bad]
    return [v for k, v in good.items() if k not in bad], held


def run_guarded_card(inputs, out_dir=None, min_ev=0.0, *, books=("DK",)):
    """(rows, markdown, held offers): the frozen card fed only with offers that pass this guard.

    Projections, prices and ranking are the frozen ones. Only DraftKings offers are used unless `books`
    says otherwise (None = any named book). Files are written only when out_dir is given."""
    inp = dict(_frozen_mlb.load_inputs(inputs) if isinstance(inputs, str) else inputs)
    ids = [g.get("game_id") for g in inp["games"]]
    gids = {i for i in ids if ids.count(i) == 1 and isinstance(i, str) and i.strip()}
    held = [_held(r, "DUPLICATE_GAME_ID" if r.get("game_id") in ids else "GAME_NOT_ON_SLATE")
            for r in inp["odds"] if r.get("game_id") not in gids]
    twice = [g for g in inp["games"] if g.get("game_id") not in gids]
    inp["games"] = [g for g in inp["games"] if g.get("game_id") in gids]
    inp["prop_odds"], more = clean_props(inp, gids, books)
    held += more

    def pairs(odds, gid):
        res = audit_pair_game_odds(odds, gid, books=books)
        held.extend(_held({**r, "game_id": gid}, r["reason"]) for r in res["rejected"])
        return {k: v if k[0] in LINE_REQUIRED_MARKETS else [{**r, "line": None} for r in v] for k, v in res["pairs"].items()}

    # The frozen run_card, reading this pairer in place of its own; the frozen module itself is not changed.
    native = _frozen_mlb.run_card
    run = types.FunctionType(native.__code__, {**vars(_frozen_mlb), "_pair_game_odds": pairs}, "run_card", native.__defaults__)
    with tempfile.TemporaryDirectory() as tmp:
        rows, md = run(inp, out_dir=out_dir or tmp, min_ev=min_ev)
    held.sort(key=lambda h: tuple(h.values()))
    note = [f"- {g.get('away')} @ {g.get('home')}: not priced, game id {g.get('game_id')!r} is missing or used twice" for g in twice]
    note += [f"- {h['game_id']} {h['market']} {h['player_id'] or h['selection']} [{h['book'] or 'no book'}]: {h['reason']}" for h in held]
    if note:
        md += "\n## Held offers\n\n" + "\n".join(note) + "\n"
        if out_dir:
            with open(os.path.join(out_dir, "mlb_card.md"), "w") as f:
                f.write(md)
    return rows, md, held


def main(argv=None):
    ap = argparse.ArgumentParser(description="The native MLB card behind the odds guard. PAPER / 0u.")
    ap.add_argument("inputs")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    print(run_guarded_card(a.inputs, a.out)[1])


if __name__ == "__main__":
    main()
