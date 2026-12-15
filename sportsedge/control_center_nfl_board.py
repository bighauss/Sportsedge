"""Map one retained Muse NFL capture to a private, game-lines-only R2 board."""
from collections import Counter
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import io
import re
from zoneinfo import ZoneInfo

from sportsedge.control_center_capture import (
    CaptureError, EventBinding, _MAIN, _clock, _pair, _rows, _sha, preflight,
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


@dataclass(frozen=True)
class NflverseFixtureCrosswalk:
    """Externally reviewed mapping; this type does not authenticate its source."""

    capture_event_id: str
    nflverse_game_id: str


def build_nfl_bound_replay_board(raw, receipt, event, asof_utc, crosswalk,
                                 history_bytes, expected_history_sha256):
    """Opt-in offline board path; caller pins the same history the worker will use."""
    if (not isinstance(event, EventBinding) or not isinstance(crosswalk, NflverseFixtureCrosswalk)
            or crosswalk.capture_event_id != event.event_id
            or not isinstance(crosswalk.nflverse_game_id, str)
            or not re.fullmatch(r"[0-9]{4}_[0-9]{2}_[A-Z]{2,3}_[A-Z]{2,3}", crosswalk.nflverse_game_id)):
        raise CaptureError("NFL_REPLAY_CROSSWALK_INVALID")
    if not isinstance(history_bytes, bytes) or not 0 < len(history_bytes) <= 64 * 1024 * 1024:
        raise CaptureError("NFL_REPLAY_HISTORY_SIZE_INVALID")
    if _sha(history_bytes) != expected_history_sha256:
        raise CaptureError("NFL_REPLAY_HISTORY_HASH_MISMATCH")
    required = {"game_id", "gameday", "gametime", "away_team", "home_team", "away_score", "home_score"}
    try:
        reader = csv.DictReader(io.StringIO(history_bytes.decode("utf-8-sig"), newline=""), strict=True)
        fields = reader.fieldnames or []
        if not required.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError
        exact = None
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError
            if row["game_id"] == crosswalk.nflverse_game_id:
                if exact is not None:
                    raise ValueError
                exact = row
        if (exact is None or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", exact["gameday"])
                or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", exact["gametime"])):
            raise ValueError
        local = datetime.strptime(f"{exact['gameday']} {exact['gametime']}", "%Y-%m-%d %H:%M")
        eastern = ZoneInfo("America/New_York")
        k0, k1 = (local.replace(tzinfo=eastern, fold=fold).astimezone(timezone.utc) for fold in (0, 1))
        kickoff = _clock(k0.isoformat())
        if (k0 != k1 or exact["away_team"] != event.away or exact["home_team"] != event.home
                or exact["away_score"] != "" or exact["home_score"] != ""
                or kickoff != event.kickoff_utc or _clock(asof_utc) >= kickoff):
            raise ValueError
    except (csv.Error, UnicodeError, ValueError, OverflowError):
        raise CaptureError("NFL_REPLAY_HISTORY_FIXTURE_UNVERIFIED") from None
    board, report = build_nfl_replay_board(raw, receipt, event, asof_utc)
    for game in board["games"]:
        game.update(game_id=crosswalk.nflverse_game_id, kickoff_utc=kickoff)
    return board, {**report, "board_sha256": _sha(_pack(board)), "history_sha256": expected_history_sha256,
                   "nflverse_crosswalk_sha256": _sha(_pack(asdict(crosswalk)))}
