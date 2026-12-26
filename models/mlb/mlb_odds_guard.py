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

Research-only. PAPER / 0u. Zero families are validated.
"""
from __future__ import annotations

import math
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

    raw_book = row.get("book")
    if not isinstance(raw_book, str) or not raw_book.strip():
        return None, "BLANK_BOOK"
    book = raw_book.strip().upper()

    market = row.get("market")
    if not isinstance(market, str) or market not in MARKET_SELECTIONS:
        return None, "UNSUPPORTED_MARKET"

    raw_sel = row.get("selection")
    if not isinstance(raw_sel, str):
        return None, "INVALID_SELECTION"
    selection = raw_sel.strip().lower()
    if selection not in MARKET_SELECTIONS[market]:
        return None, "INVALID_SELECTION"

    raw_line = row.get("line")
    if market in LINE_REQUIRED_MARKETS:
        line_val = _parse_finite_float(raw_line)
        if line_val is None:
            return None, "MISSING_OR_INVALID_LINE"
    else:
        if raw_line is None or (isinstance(raw_line, str) and not raw_line.strip()):
            line_val = 0.0
        else:
            line_val = _parse_finite_float(raw_line)
            if line_val is None:
                return None, "MISSING_OR_INVALID_LINE"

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


def audit_pair_game_odds(odds_rows: list[dict[str, Any]], gid: str) -> dict[str, Any]:
    """Validate, disambiguate, canonically sort, and delegate to frozen _pair_game_odds."""
    game_rows = [r for r in odds_rows if isinstance(r, dict) and r.get("game_id") == gid]
    rejected: list[dict[str, Any]] = []
    buckets: dict[tuple[str, float, str], list[dict[str, Any]]] = {}

    for row in game_rows:
        norm, reason = validate_odds_row(row)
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
