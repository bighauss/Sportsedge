"""Versioned CBB #333 reciprocal quote-integrity guard wrapper.

Wraps SHA-frozen models/cbb/sportsedge_cbb_model.py::captured_opposite without
modifying any frozen file or pricing math. Addresses issue #333 by requiring
that two-sided reciprocal quote pairs share:
  - non-blank normalized sportsbook (book)
  - non-blank normalized period (period)
  - matching settlement rule when present (settlement)
  - matching provider/source identity fields when present
    (provider_event_id, provider_market_id, source_receipt_sha256)
  - valid, matching capture clock (captured_utc or capture_epoch)

Input validation only. Zero pricing-math change. Research-only. PAPER / 0u.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

try:
    from models.cbb import sportsedge_cbb_model as _frozen_cbb
except ImportError:  # pragma: no cover
    import sportsedge_cbb_model as _frozen_cbb  # type: ignore

SCHEMA = "sportsedge-cbb-reciprocal-quote-guard-v1"
OPTIONAL_IDENTITY_KEYS = ("settlement", "provider_event_id", "provider_market_id", "source_receipt_sha256")


def _norm_token(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    return raw.strip().upper()


def _parse_capture_epoch(row: dict[str, Any]) -> float | None:
    epoch = row.get("capture_epoch")
    if epoch is not None and not isinstance(epoch, bool):
        try:
            val = float(epoch)
            if math.isfinite(val) and val > 0:
                return val
        except (TypeError, ValueError, OverflowError):
            return None
        return None
    stamp = row.get("captured_utc")
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    s = stamp.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).timestamp()


def _context_matches(
    o: dict[str, Any],
    r: dict[str, Any],
    o_book: str,
    o_period: str,
    o_epoch: float,
    max_capture_skew_seconds: float,
) -> bool:
    if not isinstance(r, dict):
        return False
    if _norm_token(r.get("book")) != o_book:
        return False
    if _norm_token(r.get("period")) != o_period:
        return False
    r_epoch = _parse_capture_epoch(r)
    if r_epoch is None or abs(r_epoch - o_epoch) > max_capture_skew_seconds:
        return False
    for key in OPTIONAL_IDENTITY_KEYS:
        v1 = _norm_token(o.get(key))
        v2 = _norm_token(r.get(key))
        if (v1 or v2) and v1 != v2:
            return False
    return True


def captured_opposite_guarded(
    o: dict[str, Any],
    odds: list[dict[str, Any]],
    max_capture_skew_seconds: float = 0.0,
):
    """Fail-closed reciprocal quote lookup enforcing same-book/period/identity/capture clock."""
    if not isinstance(o, dict):
        raise ValueError("INVALID_QUOTE_ROW")
    if isinstance(max_capture_skew_seconds, bool) or max_capture_skew_seconds < 0:
        raise ValueError("INVALID_CAPTURE_SKEW")
    o_book = _norm_token(o.get("book"))
    if not o_book:
        raise ValueError("MISSING_BOOK")
    o_period = _norm_token(o.get("period"))
    if not o_period:
        raise ValueError("MISSING_PERIOD")
    o_epoch = _parse_capture_epoch(o)
    if o_epoch is None:
        raise ValueError("MISSING_OR_INVALID_CAPTURE_TIME")

    scoped = [
        r for r in odds
        if r is o or _context_matches(o, r, o_book, o_period, o_epoch, max_capture_skew_seconds)
    ]
    try:
        return _frozen_cbb.captured_opposite(o, scoped)
    except ValueError as exc:
        if str(exc) == "MISSING_OR_AMBIGUOUS_OPPOSITE_QUOTE":
            raise ValueError("MISSING_OR_AMBIGUOUS_SAME_BOOK_OPPOSITE") from None
        raise


def audit_reciprocal_pairs(
    odds: list[dict[str, Any]],
    max_capture_skew_seconds: float = 0.0,
) -> dict[str, Any]:
    """Canonically audit all quotes in odds for valid same-book reciprocal pairs."""
    paired = []
    rejected = []
    for row in odds:
        if not isinstance(row, dict):
            rejected.append({"game_id": "", "market": "", "side": "", "book": "", "reason": "INVALID_QUOTE_ROW"})
            continue
        base_id = {
            "game_id": str(row.get("game_id") or ""),
            "market": str(row.get("market") or ""),
            "side": str(row.get("side") or "").lower(),
            "book": _norm_token(row.get("book")),
            "period": _norm_token(row.get("period")),
            "line": str(row.get("line") if row.get("line") is not None else ""),
        }
        try:
            opp_price = captured_opposite_guarded(row, odds, max_capture_skew_seconds=max_capture_skew_seconds)
            paired.append({**base_id, "price_american": row.get("price_american"), "opp_price_american": opp_price})
        except ValueError as exc:
            rejected.append({**base_id, "reason": str(exc)})

    key_fn = lambda x: (x.get("game_id", ""), x.get("market", ""), x.get("period", ""), x.get("book", ""), x.get("line", ""), x.get("side", ""))
    paired.sort(key=key_fn)
    rejected.sort(key=lambda x: (x.get("reason", ""),) + key_fn(x))
    return {
        "schema": SCHEMA,
        "status": "PAPER_0U",
        "paired": paired,
        "rejected": rejected,
    }
