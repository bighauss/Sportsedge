"""Map one retained Muse NFL capture to a private, game-lines-only R2 board."""
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
import re

from sportsedge.control_center_capture import (
    CaptureError, _MAIN, _pair, _rows, _sha, preflight,
)
from sportsedge.control_center_pipeline import _pack

# Capture spread and moneyline columns are home first; R2 names both sides.
_MAP = {
    "Spread": ("spread", "sp_h", "sp_a"),
    "Total": ("total", "o", "u"),
    "Moneyline": (None, "ml_h", "ml_a"),
    "1H Spread": ("h1_spread", "h1_h", "h1_a"),
    "1H Total": ("h1_total", "h1_o", "h1_u"),
    "1H Moneyline": (None, "h1_ml_h", "h1_ml_a"),
}


def build_nfl_replay_board(raw, receipt, event, asof_utc):
    """Return private board and exhaustive metadata; never price or publish.

    The caller must attest receipt provenance and the exact fixture. asof_utc
    is a historical replay clock, not permission to run a live started event.
    """
    if receipt.sport != "NFL" or not all(re.fullmatch(r"[A-Z]{2,3}", t)
                                         for t in (event.away, event.home)):
        raise CaptureError("NFL_SCHEDULE_CODES_REQUIRED")
    report = preflight(raw, receipt, [event], asof_utc)
    game = {"book": "DK", "away": event.away, "home": event.home}
    dispositions, mapped = [], set()
    for row, verdict in zip(_rows(raw), report["row_dispositions"], strict=True):
        category = _MAIN.get(row["market"].strip())
        status = verdict["status"]
        if status == "READY_FOR_NATIVE_CHECKS":
            if category not in _MAP:
                status = "NOT_R2_GAME_MARKET"
            elif _pair(row["game"]) != (event.away, event.home) or row["player"].strip() or (
                    row["team"].strip() not in (("",) if "Total" in category else ("", event.home))):
                status = "R2_MAIN_IDENTITY_CONFLICT"
            else:
                field, first, second = _MAP[category]
                line = row["line"].strip()
                d = Decimal(line) if field else None
                if ((not field and line) or
                        (field and (d * 2 != (d * 2).to_integral_value()
                                    or ("total" in field and d <= 0)))):
                    status = "R2_MAIN_LINE_INVALID"
                else:
                    if field:
                        game[field] = float(d)
                    game[first] = int(row["over_price"].strip())
                    game[second] = int(row["under_price"].strip())
                    mapped.add(category)
                    status = "MAPPED_TO_R2_REPLAY"
        dispositions.append({"row": verdict["row"], "status": status})
    ready = mapped == set(_MAP)
    if not ready:
        for row in dispositions:
            if row["status"] == "MAPPED_TO_R2_REPLAY":
                row["status"] = "R2_FIXTURE_MISSING_MAIN_PAIR"
    board = {"games": [game] if ready else [], "props": []}
    return board, {
        **report,
        "board_sha256": _sha(_pack(board)),
        "fixture_binding_sha256": _sha(_pack(asdict(event))),
        "native_board_games": len(board["games"]),
        "missing_main_markets": sorted(set(_MAP) - mapped),
        "counts": dict(Counter(r["status"] for r in dispositions)),
        "row_dispositions": dispositions,
    }
