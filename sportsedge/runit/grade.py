"""Canonical Grade it. PAPER / 0u.

The same pinned bytes produce the same hold. A missing pin, a hash that
does not match, or two copies of one source do not settle a result.
This module does not write a stake. A paper grade is stored once, privately,
and a second call with the same sources returns that record.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path

SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
# runit_ledger sets status to on_card only after qualifies becomes True.
QUALIFYING_STATUSES = frozenset({"on_card"})
PAIRS = {
    "NFL": frozenset({"espn", "nflverse"}),
    "CBB": frozenset({"espn", "cbbd"}),
    "CFB": frozenset({"espn", "cfbd"}),
    "MLB": frozenset({"espn", "mlb_statsapi"}),
    "PGA": frozenset({"espn", "pgatour"}),
}
# CBB finals must name where they came from. A declaration is not a signature,
# but a relabeled copy of one source no longer passes as the second source.
LINEAGE_REQUIRED = frozenset({"CBB"})
SOURCE_HOSTS = {
    "espn": frozenset({"site.api.espn.com", "site.web.api.espn.com", "sports.core.api.espn.com"}),
    "cbbd": frozenset({"api.collegebasketballdata.com"}),
}
# CBB receipt market -> (period, settlement market, team, sides in price_a/price_b order).
# The receipt line is the home line for spreads, the posted number otherwise.
CBB_MARKETS = {
    "spread": ("FG", "spread", None, ("home", "away")),
    "alt_spread": ("FG", "spread", None, ("home", "away")),
    "total": ("FG", "total", None, ("over", "under")),
    "alt_total": ("FG", "total", None, ("over", "under")),
    "moneyline": ("FG", "moneyline", None, ("home", "away")),
    "team_total_home": ("FG", "team_total", "home", ("over", "under")),
    "team_total_away": ("FG", "team_total", "away", ("over", "under")),
    "1h_spread": ("H1", "spread", None, ("home", "away")),
    "1h_total": ("H1", "total", None, ("over", "under")),
    "1h_ml": ("H1", "moneyline", None, ("home", "away")),
    "1h_team_total_home": ("H1", "team_total", "home", ("over", "under")),
    "1h_team_total_away": ("H1", "team_total", "away", ("over", "under")),
}
# A row left UNGRADED for one of these can still settle later. It is not stored.
RETRYABLE = ("EVENT_", "TIED_FINAL_IMPOSSIBLE_", "FINAL_SCORE_MISSING", "PERIOD_SCORES_UNAVAILABLE")
CORRECTION_REASONS = frozenset({"SOURCE_CORRECTED", "STAT_CORRECTION", "DATA_ERROR"})
REMATCH_WINDOW_S = 12 * 3600
PINS = ("card_sha256", "card_bytes", "primary_sha256", "primary_bytes",
        "second_sha256", "second_bytes")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _publisher(blob, sport):
    """The declared publisher, or None. A declaration is not a signature."""
    try:
        doc = json.loads(bytes(blob).decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict) or doc.get("sport") != sport:
        return None
    source = doc.get("source")
    if source not in PAIRS[sport]:
        return None
    return source


def _lineage(blob):
    """(host, payload_sha256) for an allowlisted CBB source, or None."""
    from urllib.parse import urlsplit
    try:
        doc = json.loads(bytes(blob).decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    url, payload = doc.get("retrieved_url"), doc.get("payload_sha256")
    if not isinstance(url, str) or not isinstance(payload, str):
        return None
    if len(payload) != 64 or any(c not in "0123456789abcdef" for c in payload):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host not in SOURCE_HOSTS.get(doc.get("source"), ()):
        return None
    return host, payload


def _when(text):
    from datetime import datetime, timezone
    if not isinstance(text, str) or not text:
        return None
    try:
        got = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if got.tzinfo is None:
        return None
    return got.astimezone(timezone.utc)


def _cbb_identity(row, event):
    """Season and tipoff must match, or a rematch could grade this receipt."""
    season, tip = row.get("season"), _when(row.get("tipoff_utc"))
    if season is None or tip is None:
        return "EVENT_IDENTITY_UNVERIFIED"
    start = _when(event.get("start_utc"))
    if event.get("season") is None or start is None:
        return "EVENT_IDENTITY_UNVERIFIED"
    if str(event.get("season")) != str(season):
        return "EVENT_IDENTITY_MISMATCH"
    if abs((start - tip).total_seconds()) > REMATCH_WINDOW_S:
        return "EVENT_IDENTITY_MISMATCH"
    row_home, row_away = row.get("home_team_id"), row.get("away_team_id")
    event_home, event_away = event.get("home_team_id"), event.get("away_team_id")
    if not all(isinstance(value, str) and value for value in (row_home, row_away, event_home, event_away)):
        return "EVENT_IDENTITY_UNVERIFIED"
    if row_home == row_away or (row_home, row_away) != (event_home, event_away):
        return "EVENT_IDENTITY_MISMATCH"
    return None


def _cbb_selections(row, prices):
    """Both sides of one CBB receipt market, or a reason it cannot be graded."""
    spec = CBB_MARKETS.get(row.get("market"))
    if spec is None:
        return "MARKET_UNSUPPORTED"
    if not isinstance(prices, tuple) or len(prices) != 2:
        return "PAPER_ROWS_UNPRICED"
    period, market, team, sides = spec
    line = row.get("line")
    if market != "moneyline":
        if isinstance(line, bool) or not isinstance(line, (int, float)) or line != line:
            return "LINE_MISSING"
    out = []
    for side, price in zip(sides, prices):
        sel = {"sport": "CBB", "event_id": row["game_id"], "period": period,
               "market": market, "side": side, "price": price}
        if market == "spread":
            sel["line"] = float(line) if side == "home" else -float(line)
        elif market != "moneyline":
            sel["line"] = float(line)
        if team:
            sel["team"] = team
        out.append((side, sel))
    return out


def _retryable(reason):
    return isinstance(reason, str) and reason.startswith(RETRYABLE)


def _stored_receipt(doc, raw: bytes) -> bool:
    """True when these bytes are the signed file still in the service registry."""
    from sportsedge.runit.dispatch import _key_bytes, _receipt_signature_ok, _service_layout
    if not isinstance(doc, dict) or doc.get("card") is not None or _key_bytes() is None:
        return False
    key = doc.get("request_key")
    if not isinstance(key, str) or not key or "/" in key or key.startswith("."):
        return False
    layout = _service_layout()
    if not isinstance(layout, tuple):
        return False
    path = layout[0] / key
    try:
        stored = path.read_bytes()
    except OSError:
        return False
    if stored != bytes(raw):
        return False
    return _receipt_signature_ok(path, key, doc.get("agent_id"))


def _offers_mac_ok(doc, raw: bytes) -> bool:
    import hmac
    from sportsedge.runit.dispatch import _key_bytes
    mac = doc.get("offers_mac")
    key = _key_bytes()
    if key is None or not isinstance(mac, str):
        return False
    expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
    return len(mac) == len(expected) and hmac.compare_digest(mac, expected)


def _offer_state(doc) -> str:
    """Whether the private file covers the paper rows. The price is not returned."""
    from sportsedge.runit.dispatch import _service_layout
    rows = doc.get("paper_rows")
    if not isinstance(rows, list) or not rows:
        return "CARD_NOT_IN_RECEIPT"
    key = doc.get("request_key")
    layout = _service_layout()
    if not isinstance(layout, tuple) or not isinstance(key, str):
        return "PAPER_ROWS_UNPRICED"
    try:
        raw = (layout[0].parent / "offers" / key).read_bytes()
    except OSError:
        return "PAPER_ROWS_UNPRICED"
    if not _offers_mac_ok(doc, raw):
        return "OFFER_MISMATCH"
    try:
        offers = json.loads(raw.decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "OFFER_MISMATCH"
    if not isinstance(offers, list):
        return "OFFER_MISMATCH"
    found = {}
    for row in offers:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH"
        ident = (row.get("game"), row.get("market"), row.get("selection"))
        odds = row.get("odds")
        if not all(isinstance(part, str) and part for part in ident):
            return "OFFER_MISMATCH"
        if isinstance(odds, bool) or not isinstance(odds, int) or abs(odds) < 100:
            return "OFFER_MISMATCH"
        if ident in found and found[ident] != odds:
            return "OFFER_MISMATCH"
        found[ident] = odds
    for row in rows:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH"
        ident = (row.get("game"), row.get("market"), row.get("selection"))
        if ident not in found:
            return "OFFER_MISMATCH"
    return "PRIVATE_PRICE_HELD"


def _finals(blob):
    """None when the source names no finals. A malformed list is invalid."""
    doc = json.loads(bytes(blob).decode())
    if not isinstance(doc, dict) or "events" not in doc:
        return None
    events = doc.get("events")
    if not isinstance(events, list):
        return "INVALID"
    out = {}
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("event_id"), str):
            return "INVALID"
        event_id = event["event_id"]
        if event_id in out:
            return "INVALID"
        out[event_id] = event
    return out


def _same_final(left, right):
    keys = ("sport", "status", "event_id", "home_score", "away_score", "home_periods", "away_periods")
    return all(left.get(key) == right.get(key) for key in keys)


def _line(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if value != value:
        return None
    return value


def _canonical_selection(row, odds, sport):
    """Map one runner row onto the settlement core. Unknown shapes are not guessed."""
    game, market, selection = row.get("game"), row.get("market"), row.get("selection")
    if not all(isinstance(value, str) and value for value in (game, market, selection)):
        return None
    if game.count("@") != 1:
        return None
    away, home = game.split("@")
    period = "H1" if market.startswith("1H") else "FG"
    label = market[3:] if period == "H1" else market
    base = {"sport": sport, "event_id": game, "period": period, "price": odds,
            "home_team": home, "away_team": away}
    if label == "Spread":
        text = selection.replace(" 1H ", " ")
        team, _, raw = text.rpartition(" ")
        line = _line(raw)
        side = "home" if team == home else "away" if team == away else None
        if line is None or side is None:
            return None
        base.update(market="spread", side=side, line=line)
        return base
    if label == "Total":
        text = selection[3:] if selection.startswith("1H ") else selection
        side, _, raw = text.partition(" ")
        line = _line(raw)
        if side not in ("Over", "Under") or line is None:
            return None
        base.update(market="total", side=side.lower(), line=line)
        return base
    if label in ("Moneyline", "ML"):
        team = selection.replace(" 1H ML", "").replace(" ML", "")
        side = "home" if team == home else "away" if team == away else None
        if side is None:
            return None
        base.update(market="moneyline", side=side)
        return base
    return None


def _offer_pairs(doc):
    """Paper rows paired with the private price. The price is not returned to the caller."""
    from sportsedge.runit.dispatch import _service_layout
    rows = doc.get("paper_rows")
    if not isinstance(rows, list):
        return "CARD_NOT_IN_RECEIPT", []
    held, priced = [], []
    for row in rows:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH", []
        if isinstance(row.get("held_reason"), str) and row["held_reason"]:
            held.append(row)
        else:
            priced.append(row)
    if not priced:
        return "PRIVATE_PRICE_HELD", [(row, None) for row in held]
    layout = _service_layout()
    key = doc.get("request_key")
    if not isinstance(layout, tuple) or not isinstance(key, str):
        return "PAPER_ROWS_UNPRICED", []
    try:
        raw = (layout[0].parent / "offers" / key).read_bytes()
    except OSError:
        return "PAPER_ROWS_UNPRICED", []
    if not _offers_mac_ok(doc, raw):
        return "OFFER_MISMATCH", []
    try:
        offers = json.loads(raw.decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "OFFER_MISMATCH", []
    if not isinstance(offers, list):
        return "OFFER_MISMATCH", []
    found = {}
    for offer in offers:
        if not isinstance(offer, dict):
            return "OFFER_MISMATCH", []
        if "price_a" in offer or "price_b" in offer:
            ident = (offer.get("game_id"), offer.get("market"))
            price_a, price_b = offer.get("price_a"), offer.get("price_b")
            if not all(isinstance(part, str) and part for part in ident):
                return "OFFER_MISMATCH", []
            ident = ident + (offer.get("line"),)
            if (isinstance(price_a, bool) or not isinstance(price_a, int) or abs(price_a) < 100
                    or isinstance(price_b, bool) or not isinstance(price_b, int) or abs(price_b) < 100):
                return "OFFER_MISMATCH", []
            if ident in found:
                return "OFFER_MISMATCH", []
            found[ident] = (price_a, price_b)
            continue
        ident = (offer.get("game"), offer.get("market"), offer.get("selection"))
        odds = offer.get("odds")
        if not all(isinstance(part, str) and part for part in ident):
            return "OFFER_MISMATCH", []
        if isinstance(odds, bool) or not isinstance(odds, int) or abs(odds) < 100:
            return "OFFER_MISMATCH", []
        if ident in found and found[ident] != odds:
            return "OFFER_MISMATCH", []
        found[ident] = odds
    pairs = []
    for row in priced:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH", []
        if row.get("game_id") and not row.get("selection"):
            ident = (row.get("game_id"), row.get("market"), row.get("line"))
        else:
            ident = (row.get("game"), row.get("market"), row.get("selection"))
        if ident not in found:
            return "OFFER_MISMATCH", []
        pairs.append((row, found[ident]))
    pairs.extend((row, None) for row in held)
    return "PRIVATE_PRICE_HELD", pairs


def _public(doc):
    """Counts and status only. The private file keeps the monetary fields."""
    out = {key: value for key, value in doc.items() if key not in {"grade_mac", "units"}}
    rows = []
    for row in out.get("rows") or []:
        if isinstance(row, dict):
            rows.append({key: value for key, value in row.items() if key != "profit_units"})
    out["rows"] = rows
    return out


def _source_pair(pins):
    return tuple(sorted((pins["primary_sha256"], pins["second_sha256"])))


def _grade_file(doc):
    from sportsedge.runit.dispatch import _service_layout
    layout = _service_layout()
    if not isinstance(layout, tuple):
        return None
    return layout[0].parent / "grades" / doc["request_key"]


def _read_grade(path: Path):
    from sportsedge.runit.dispatch import _key_bytes
    try:
        got = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(got, dict):
        return None
    mac = got.get("grade_mac")
    key = _key_bytes()
    if key is None or not isinstance(mac, str):
        return None
    body = {name: value for name, value in got.items() if name != "grade_mac"}
    expected = hmac.new(key, json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), hashlib.sha256).hexdigest()
    if len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
        return None
    return got


def _write_grade(path: Path, body: dict):
    from sportsedge.runit.dispatch import _key_bytes
    key = _key_bytes()
    if key is None:
        return None
    raw_body = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    stored = dict(body)
    stored["grade_mac"] = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
    path.parent.mkdir(mode=0o700, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.write(fd, json.dumps(stored, sort_keys=True, separators=(",", ":")).encode())
    finally:
        os.close(fd)
    return stored


def _hold(reason):
    return {
        "status": "HOLD",
        "hold_reasons": [reason],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": False,
        "graded": 0,
    }


def grade(sport, agent_id=None, agent_token=None, correction_reason=None, **pins):
    """Check one sport's pins. Do not treat one bundle as five sports."""
    from sportsedge.runit.dispatch import _agent_failure
    why = _agent_failure(agent_id, agent_token)
    if why:
        return _hold(why)
    if sport is None:
        return _hold("SPORT_REQUIRED")
    if sport == "OUT_OF_SCOPE":
        return _hold("SPORT_OUT_OF_SCOPE")
    if sport == "ALL":
        return _hold("ALL_REQUIRES_PER_SPORT_BUNDLES")
    if sport not in SPORTS:
        return _hold("UNKNOWN_SPORT")
    sports = [sport]
    missing = [name for name in PINS if pins.get(name) is None]
    if missing:
        held = _hold("MISSING_GRADE_PINS")
        held["missing"] = missing
        held["sports"] = sports
        return held
    blobs = {
        "card": pins["card_bytes"],
        "primary": pins["primary_bytes"],
        "second": pins["second_bytes"],
    }
    for name, blob in blobs.items():
        if not isinstance(blob, (bytes, bytearray)) or pins[name + "_sha256"] != _sha(bytes(blob)):
            held = _hold("GRADE_HASH_MISMATCH")
            held["sports"] = sports
            return held
    if (pins["primary_sha256"] == pins["second_sha256"]
            or bytes(pins["primary_bytes"]) == bytes(pins["second_bytes"])):
        held = _hold("SECOND_SOURCE_NOT_INDEPENDENT")
        held["sports"] = sports
        return held
    left = _publisher(pins["primary_bytes"], sport)
    right = _publisher(pins["second_bytes"], sport)
    if left is None or right is None or left == right:
        held = _hold("SOURCE_NOT_ALLOWLISTED" if left is None or right is None else "SECOND_SOURCE_NOT_INDEPENDENT")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    if correction_reason is not None and correction_reason not in CORRECTION_REASONS:
        held = _hold("CORRECTION_REASON_INVALID")
        held["sports"] = sports
        return held
    try:
        card_doc = json.loads(bytes(pins["card_bytes"]).decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        card_doc = None
    if not isinstance(card_doc, dict) or not _stored_receipt(card_doc, pins["card_bytes"]):
        held = _hold("RECEIPT_NOT_SIGNED")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    if card_doc.get("sport") != sport:
        held = _hold("RECEIPT_SPORT_MISMATCH")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    if sport in LINEAGE_REQUIRED:
        left_line, right_line = _lineage(pins["primary_bytes"]), _lineage(pins["second_bytes"])
        reason = None
        if left_line is None or right_line is None:
            reason = "SOURCE_LINEAGE_UNVERIFIED"
        elif left_line[1] == right_line[1] or left_line[0] == right_line[0]:
            reason = "SECOND_SOURCE_NOT_INDEPENDENT"
        if reason:
            held = _hold(reason)
            held["sports"] = sports
            held["hashes_verified"] = False
            held["sources_independent"] = False
            return held
    rows = card_doc.get("paper_rows")
    if not isinstance(rows, list) or not rows:
        held = _hold("CARD_NOT_IN_RECEIPT")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    reason, pairs = _offer_pairs(card_doc)
    if reason != "PRIVATE_PRICE_HELD":
        held = _hold(reason)
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    try:
        primary = _finals(pins["primary_bytes"])
        second = _finals(pins["second_bytes"])
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
        primary = second = "INVALID"
    if primary is None and second is None:
        held = _hold("PRIVATE_PRICE_HELD")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    if primary in (None, "INVALID") or second in (None, "INVALID"):
        held = _hold("FINAL_NOT_IN_SOURCE")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    path = _grade_file(card_doc)
    from sportsedge.grading.settlement import SettlementInputError, settle
    graded_rows = []
    for row, odds in pairs:
        if odds is None and isinstance(row.get("held_reason"), str):
            graded_rows.append({"event_id": row.get("game_id") or row.get("game"),
                                "market": row.get("market"), "side": None,
                                "status": row.get("status"), "counted": False,
                                "result": "UNGRADED", "reason": row["held_reason"],
                                "profit_units": 0, "official_counted": 0})
            continue
        event_id = row.get("game") or row.get("game_id")
        left = primary.get(event_id) if isinstance(event_id, str) else None
        right = second.get(event_id) if isinstance(event_id, str) else None
        if left is None or right is None:
            held = _hold("FINAL_NOT_IN_SOURCE")
            held["sports"] = sports
            held["hashes_verified"] = False
            held["sources_independent"] = False
            return held
        if not _same_final(left, right) or left.get("sport") != sport:
            held = _hold("SOURCE_CONFLICT")
            held["sports"] = sports
            held["hashes_verified"] = False
            held["sources_independent"] = False
            return held
        if sport == "CBB" and row.get("game_id") and not row.get("selection"):
            if (left.get("season"), left.get("start_utc")) != (right.get("season"), right.get("start_utc")):
                why = "SOURCE_CONFLICT"
            else:
                why = _cbb_identity(row, left) or _cbb_identity(row, right)
            if why:
                held = _hold(why)
                held["sports"] = sports
                held["hashes_verified"] = False
                held["sources_independent"] = False
                return held
            sides = _cbb_selections(row, odds)
            if isinstance(sides, str):
                graded_rows.append({"event_id": event_id, "market": row.get("market"), "side": None,
                                    "status": row.get("status"), "counted": False,
                                    "result": "UNGRADED", "reason": sides,
                                    "profit_units": 0, "official_counted": 0})
                continue
            counted_row = row.get("status") in QUALIFYING_STATUSES
            for side, selection in sides:
                try:
                    record = settle(selection, left)
                except SettlementInputError as exc:
                    text = str(exc)
                    if not text or any(c != "_" and not c.isupper() and not c.isdigit() for c in text):
                        text = "SETTLEMENT_INPUT_INVALID"
                    held = _hold(text)
                    held["sports"] = sports
                    held["hashes_verified"] = False
                    held["sources_independent"] = False
                    return held
                graded_rows.append({
                    "event_id": event_id, "market": row.get("market"), "side": side,
                    "status": row.get("status"), "counted": counted_row,
                    "result": record.result, "reason": record.reason,
                    "profit_units": record.profit_units if counted_row else 0,
                    "official_counted": 0,
                })
            continue
        selection = _canonical_selection(row, odds, sport)
        if selection is None:
            graded_rows.append({"event_id": event_id, "market": row.get("market"),
                                "status": row.get("status"), "counted": False,
                                "result": "UNGRADED", "reason": "SELECTION_NOT_CANONICAL",
                                "profit_units": 0, "official_counted": 0})
            continue
        try:
            record = settle(selection, left)
        except SettlementInputError as exc:
            text = str(exc)
            if not text or any(c != "_" and not c.isupper() and not c.isdigit() for c in text):
                text = "SETTLEMENT_INPUT_INVALID"
            held = _hold(text)
            held["sports"] = sports
            held["hashes_verified"] = False
            held["sources_independent"] = False
            return held
        graded_rows.append({
            "event_id": event_id,
            "market": row.get("market"),
            "status": row.get("status"),
            "counted": row.get("status") in QUALIFYING_STATUSES,
            "result": record.result,
            "reason": record.reason,
            "profit_units": record.profit_units if row.get("status") in QUALIFYING_STATUSES else 0,
            "official_counted": 0,
        })
    counted = [row for row in graded_rows if row["counted"]]
    body = {
        "status": "PAPER",
        "hold_reasons": [],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": True,
        "certified": False,
        "duplicate": False,
        "graded": sum(1 for row in counted if row["result"] in {"W", "L", "P", "VOID"}),
        "shadow": sum(1 for row in graded_rows if not row["counted"]),
        "held": sum(1 for row in graded_rows if row["result"] == "UNGRADED"),
        "attempted": len(graded_rows),
        "units": sum(row["profit_units"] for row in counted if row["result"] in {"W", "L", "P"}),
        "rows": graded_rows,
        "sports": sports,
        "hashes_verified": False,
        "sources_independent": False,
        "source_pair": list(_source_pair(pins)),
        "request_key": card_doc.get("request_key"),
    }
    retry = sorted({row["reason"] for row in graded_rows
                    if row["result"] == "UNGRADED" and _retryable(row["reason"])})
    if retry:
        held = _hold("GRADE_NOT_FINAL")
        held["hold_reasons"] = ["GRADE_NOT_FINAL"] + retry
        held["sports"] = sports
        held["attempted"] = len(graded_rows)
        return held
    if path is None:
        body["persisted"] = False
        return _public(body)
    history = _versions(path)
    if history:
        latest_path, prior = history[-1]
        if prior is None:
            held = _hold("GRADE_RECORD_UNREADABLE")
            held["sports"] = sports
            return held
        pair = _source_pair(pins)
        if tuple(sorted(prior.get("source_pair") or ())) == pair:
            prior = _public(prior)
            prior["duplicate"] = True
            return prior
        if any(old is not None and tuple(sorted(old.get("source_pair") or ())) == pair
               for _, old in history[:-1]):
            held = _hold("SOURCES_SUPERSEDED")
            held["sports"] = sports
            return held
        if correction_reason is None:
            held = _hold("GRADE_ALREADY_RECORDED")
            held["sports"] = sports
            return held
        keep = ("event_id", "market", "side", "result", "reason")
        if [[r.get(k) for k in keep] for r in prior.get("rows") or []] == \
                [[r.get(k) for k in keep] for r in graded_rows]:
            held = _hold("CORRECTION_NO_CHANGE")
            held["sports"] = sports
            return held
        body["version"] = len(history) + 1
        body["supersedes_sha256"] = _sha(latest_path.read_bytes())
        body["correction_reason"] = correction_reason
        body["corrected_by"] = agent_id
        target = path.with_name(path.name + ".c%d" % body["version"])
        try:
            stored = _write_grade(target, body)
        except FileExistsError:
            held = _hold("CORRECTION_RACE")
            held["sports"] = sports
            return held
        if stored is None:
            body["persisted"] = False
            return _public(body)
        _append_history(path, {"version": body["version"], "reason": correction_reason,
                               "agent_id": agent_id, "supersedes_sha256": body["supersedes_sha256"],
                               "grade_sha256": _sha(target.read_bytes())})
        stored.pop("grade_mac", None)
        return _public(stored)
    try:
        stored = _write_grade(path, body)
    except FileExistsError:
        prior = _read_grade(path)
        if prior and tuple(sorted(prior.get("source_pair") or ())) == _source_pair(pins):
            prior = _public(prior)
            prior["duplicate"] = True
            return prior
        held = _hold("GRADE_ALREADY_RECORDED")
        held["sports"] = sports
        return held
    if stored is None:
        body["persisted"] = False
        return _public(body)
    stored.pop("grade_mac", None)
    return _public(stored)


def _versions(path: Path):
    """[(file, verified record or None)] for the original grade and each correction, in order."""
    out = []
    if not path.is_file():
        return out
    out.append((path, _read_grade(path)))
    n = 2
    while True:
        nxt = path.with_name(path.name + ".c%d" % n)
        if not nxt.is_file():
            return out
        got = _read_grade(nxt)
        if got is not None and got.get("version") != n:
            got = None
        out.append((nxt, got))
        n += 1


def _append_history(path: Path, entry: dict):
    """Chained, keyed correction log next to the grade. Each line names the one before it."""
    from sportsedge.runit.dispatch import _key_bytes
    key = _key_bytes()
    log = path.with_name(path.name + ".history")
    prev = "0" * 64
    if log.is_file():
        lines = [line for line in log.read_bytes().splitlines() if line.strip()]
        if lines:
            prev = _sha(lines[-1])
    entry = dict(entry, prev_sha256=prev)
    raw = json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()
    entry["entry_mac"] = hmac.new(key, raw, hashlib.sha256).hexdigest()
    fd = os.open(log, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try:
        os.write(fd, json.dumps(entry, sort_keys=True, separators=(",", ":")).encode() + b"\n")
    finally:
        os.close(fd)


def correction_history(request_key, agent_id=None, agent_token=None):
    """The verified correction chain for one receipt. Hashes and reasons only, no money."""
    from sportsedge.runit.dispatch import _agent_failure, _key_bytes, _service_layout
    why = _agent_failure(agent_id, agent_token)
    if why:
        return _hold(why)
    layout = _service_layout()
    if not isinstance(request_key, str) or not request_key or "/" in request_key \
            or request_key.startswith(".") or not isinstance(layout, tuple):
        return _hold("GRADE_KEY_INVALID")
    log = layout[0].parent / "grades" / (request_key + ".history")
    entries, prev, key = [], "0" * 64, _key_bytes()
    if log.is_file():
        for line in log.read_bytes().splitlines():
            if not line.strip():
                continue
            try:
                got = json.loads(line.decode())
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _hold("HISTORY_UNREADABLE")
            mac = got.pop("entry_mac", None)
            raw = json.dumps(got, sort_keys=True, separators=(",", ":")).encode()
            expected = hmac.new(key, raw, hashlib.sha256).hexdigest() if key else ""
            if not isinstance(mac, str) or not key or not hmac.compare_digest(mac, expected) \
                    or got.get("prev_sha256") != prev:
                return _hold("HISTORY_CHAIN_BROKEN")
            prev = _sha(line)
            entries.append(got)
    return {"status": "REPORT", "official_counted": 0, "approved_stake_u": 0, "card": None,
            "request_key": request_key, "corrections": entries}


def performance(agent_id=None, agent_token=None, sport=None):
    """PRIVATE ledger. Counted rows only; rejected and research rows are listed apart.
    The latest verified version of each grade is used. Never post this output."""
    from sportsedge.runit.dispatch import _agent_failure, _service_layout
    why = _agent_failure(agent_id, agent_token)
    if why:
        return _hold(why)
    layout = _service_layout()
    if not isinstance(layout, tuple):
        return _hold("LEDGER_UNAVAILABLE")
    folder = layout[0].parent / "grades"
    markets, shadow, unreadable = {}, 0, 0
    names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
    for name in names:
        if "." in name:
            continue
        history = _versions(folder / name)
        latest = history[-1][1] if history else None
        if latest is None:
            unreadable += 1
            continue
        sports = latest.get("sports") or []
        if sport is not None and sport not in sports:
            continue
        for row in latest.get("rows") or []:
            if not row.get("counted"):
                shadow += 1
                continue
            slot = markets.setdefault("%s:%s" % (sports[0] if sports else "?", row.get("market")),
                                      {"W": 0, "L": 0, "P": 0, "VOID": 0, "UNGRADED": 0,
                                       "units": 0.0, "risked_u": 0})
            result = row.get("result")
            slot[result if result in slot else "UNGRADED"] += 1
            if result in ("W", "L", "P"):
                slot["units"] += float(row.get("profit_units") or 0)
                slot["risked_u"] += 1
    for slot in markets.values():
        slot["units"] = round(slot["units"], 6)
        slot["roi"] = round(slot["units"] / slot["risked_u"], 6) if slot["risked_u"] else None
    total_units = round(sum(v["units"] for v in markets.values()), 6)
    total_risk = sum(v["risked_u"] for v in markets.values())
    return {"status": "PRIVATE_LEDGER", "official_counted": 0, "approved_stake_u": 0, "card": None,
            "markets": markets, "shadow_rows_excluded": shadow, "unreadable": unreadable,
            "units": total_units, "risked_u": total_risk,
            "roi": round(total_units / total_risk, 6) if total_risk else None}
