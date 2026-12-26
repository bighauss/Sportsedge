#!/usr/bin/env python3
"""Offline CBB capture CSV -> RUN IT bridge request blocks (sportsedge-run-it-v1). PAPER / 0u.

Pure offline format converter and fail-closed validator matching tools/run_it_bridge.py.
Never fetches network data, never invents prices/timestamps/IDs, preserves full attempted
denominator via explicit skip reasons, and emits canonically ordered deterministic blocks.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import re
from typing import Any

from tools import run_it_bridge as B

CONVERTER_SCHEMA = "sportsedge-cbb-capture-to-bridge-v1"
REQ_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


def _validate_row(r: dict[str, str]) -> str | None:
    if r["sport"] != "CBB":
        return "ROW_SPORT"
    if not r["away"] or not r["home"] or r["away"] == r["home"]:
        return "ROW_TEAM_IDENTITY"
    m = r["market"]
    one_sided = m in B.CBB_MILESTONES
    if m not in B.CBB_TWO_SIDED and not one_sided:
        return "ROW_MARKET_UNSUPPORTED"
    if r["period"] not in B.CBB_PERIODS:
        return "ROW_PERIOD_UNSUPPORTED"
    if not r["dk_event_id"].isdigit():
        return "ROW_EVENT_IDENTITY"
    if one_sided and not r["player"]:
        return "ROW_PLAYER_IDENTITY"
    if not one_sided and r["player"]:
        return "ROW_MARKET_IDENTITY"
    line_err = B._line_reason(m, r["line"])
    if line_err:
        return line_err
    if not B.american_ok(r["price_a"]):
        return "ROW_MISSING_PRICE"
    if one_sided:
        if r["price_b"] and not B.american_ok(r["price_b"]):
            return "ROW_BAD_OPPOSING_PRICE"
    elif not B.american_ok(r["price_b"]):
        return "ROW_MISSING_OPPOSING_PRICE"
    try:
        tip = B._ts(r["tip_utc"], "ROW_TIMESTAMP")
        cap = B._ts(r["captured_utc"], "ROW_TIMESTAMP")
    except B.BridgeError as exc:
        return str(exc)
    if cap >= tip:
        return "ROW_CAPTURED_AFTER_START"
    return None


def _format_csv_rows(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerows(rows)
    return buf.getvalue().rstrip("\n")


def convert_capture_csv_to_bridge_blocks(
    csv_text: str,
    request_id: str,
    capture_source: str,
    captured_utc: str,
    max_rows_per_part: int | None = None,
) -> dict[str, Any]:
    """Convert a CBB capture CSV into deterministic sportsedge-run-it-v1 bridge request blocks."""
    if not isinstance(request_id, str) or not REQ_ID_RE.fullmatch(request_id):
        raise ValueError("INVALID_REQUEST_ID")
    if capture_source not in B.SOURCES:
        raise ValueError("INVALID_CAPTURE_SOURCE")
    B._ts(captured_utc, "INVALID_CAPTURED_UTC")
    if max_rows_per_part is not None and (isinstance(max_rows_per_part, bool) or max_rows_per_part < 1):
        raise ValueError("INVALID_MAX_ROWS_PER_PART")

    try:
        raw_rows = list(csv.reader(io.StringIO(csv_text)))
    except csv.Error as exc:
        raise ValueError("INVALID_CAPTURE_CSV") from exc
    if not raw_rows or [h.strip() for h in raw_rows[0]] != B.CBB_HEADER:
        raise ValueError("CAPTURE_HEADER_MISMATCH")

    attempted = 0
    accepted: list[list[str]] = []
    skipped: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_rows[1:], start=2):
        if not any(cell.strip() for cell in raw):
            continue
        attempted += 1
        if len(raw) != len(B.CBB_HEADER):
            skipped.append({"row": idx, "reason": "ROW_COLUMN_COUNT"})
            continue
        cleaned = [cell.strip() for cell in raw]
        rec = dict(zip(B.CBB_HEADER, cleaned))
        reason = _validate_row(rec)
        if reason is not None:
            skipped.append({
                "row": idx,
                "reason": reason,
                "market": rec["market"],
                "dk_event_id": rec["dk_event_id"],
                "player": rec["player"],
            })
            continue
        rec["line"] = B.canon_line(rec["line"])
        rec["price_a"] = B.canon_price(rec["price_a"])
        rec["price_b"] = B.canon_price(rec["price_b"]) if rec["price_b"] else ""
        accepted.append([rec[col] for col in B.CBB_HEADER])

    # Canonical deterministic ordering independent of input CSV row order
    accepted.sort(key=lambda r: (r[9], r[1], r[2], r[7], r[3], r[8], r[4], r[11], r[5], r[6], r[12], r[13]))

    chunk_size = max_rows_per_part or max(len(accepted), 1)
    chunks = [accepted[i : i + chunk_size] for i in range(0, len(accepted), chunk_size)] or [[]]
    total_parts = len(chunks)
    blocks = []
    for part_num, chunk in enumerate(chunks, start=1):
        csv_rows = ([B.CBB_HEADER] + chunk) if part_num == 1 else chunk
        blocks.append({
            "schema": "sportsedge-run-it-v1",
            "request_id": request_id,
            "sport": "CBB",
            "capture_source": capture_source,
            "captured_utc": captured_utc,
            "part": part_num,
            "parts": total_parts,
            "board_csv": _format_csv_rows(csv_rows),
        })

    return {
        "converter_schema": CONVERTER_SCHEMA,
        "status": "PAPER_0U",
        "attempted_rows": attempted,
        "accepted_rows": len(accepted),
        "skipped": skipped,
        "blocks": blocks,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Convert CBB capture CSV into RUN IT bridge blocks (PAPER / 0u).")
    ap.add_argument("--capture", required=True, help="Path to CBB capture CSV")
    ap.add_argument("--request-id", required=True, help="Bridge request_id (e.g. cbb-2026-12-23-a)")
    ap.add_argument("--capture-source", default="screenshot", choices=sorted(B.SOURCES))
    ap.add_argument("--captured-utc", required=True, help="UTC timestamp YYYY-MM-DDTHH:MM:SSZ")
    ap.add_argument("--max-rows-per-part", type=int, default=None)
    ap.add_argument("--out", default="-", help="Output JSON path or - for stdout")
    args = ap.parse_args(argv)
    text = Path(args.capture).read_text(encoding="utf-8")
    result = convert_capture_csv_to_bridge_blocks(
        text,
        request_id=args.request_id,
        capture_source=args.capture_source,
        captured_utc=args.captured_utc,
        max_rows_per_part=args.max_rows_per_part,
    )
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out == "-":
        print(payload, end="")
    else:
        Path(args.out).write_text(payload, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
