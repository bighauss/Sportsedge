#!/usr/bin/env python3
"""Versioned TheOddsAPI -> CBBD CBB team-name crosswalk (Defect 1).

Deterministic, fail-closed name resolution:
  1. Runtime lookup uses exact match against the versioned CSV table
     (`cbb_name_crosswalk_v1.csv`, 169 verified board names: 135 mascot_strip
     + 34 hand-checked exceptions). Unknown names return None (fail closed).
  2. Crosswalk construction / audit uses exception-first, then deterministic
     longest-prefix token strip against the CBBD school universe.
  3. Zero fuzzy matching anywhere.

Source of truth: Rocky's verified Dec 30, 2026 crosswalk artifact
(`crosswalk_20261230/crosswalk.csv` and `CROSSWALK_REPORT.md`).
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Mapping

CROSSWALK_VERSION = "v1-20261230"
CROSSWALK_CSV = Path(__file__).with_name("cbb_name_crosswalk_v1.csv")
EXPECTED_HEADERS = ("oddsapi_name", "cbbd_name", "method", "verified_game_count")
VALID_METHODS = frozenset({"mascot_strip", "exception"})
DEFAULT_TIP_WINDOW_S = 15 * 60

# Hand-checked exception list (34 entries from crosswalk_20261230):
#   - 22 "St" -> "State" expansions + Mt. St. Mary's form
#   - 12 renames, rebrands, and non-strip forms
EXCEPTION_MAP: dict[str, str] = {
    # "St" -> "State" expansions and Mt. St. Mary's (22)
    "Alcorn St Braves": "Alcorn State",
    "Arizona St Sun Devils": "Arizona State",
    "Chicago St Cougars": "Chicago State",
    "Cleveland St Vikings": "Cleveland State",
    "Colorado St Rams": "Colorado State",
    "East Tennessee St Buccaneers": "East Tennessee State",
    "Fresno St Bulldogs": "Fresno State",
    "Illinois St Redbirds": "Illinois State",
    "Indiana St Sycamores": "Indiana State",
    "Kansas St Wildcats": "Kansas State",
    "Michigan St Spartans": "Michigan State",
    "Miss Valley St Delta Devils": "Mississippi Valley State",
    "Morehead St Eagles": "Morehead State",
    "Morgan St Bears": "Morgan State",
    "Mt. St. Mary's Mountaineers": "Mount St. Mary's",
    "Murray St Racers": "Murray State",
    "Norfolk St Spartans": "Norfolk State",
    "Northwestern St Demons": "Northwestern State",
    "San Diego St Aztecs": "San Diego State",
    "South Dakota St Jackrabbits": "South Dakota State",
    "Wright St Raiders": "Wright State",
    "Youngstown St Penguins": "Youngstown State",
    # Renames, rebrands, and non-strip forms (12)
    "American Eagles": "American University",
    "Arkansas-Little Rock Trojans": "Little Rock",
    "Boston Univ. Terriers": "Boston University",
    "Fort Wayne Mastodons": "Purdue Fort Wayne",
    "GW Revolutionaries": "George Washington",
    "IUPUI Jaguars": "IU Indianapolis",
    "Loyola (Chi) Ramblers": "Loyola Chicago",
    "Loyola (MD) Greyhounds": "Loyola Maryland",
    "Prairie View Panthers": "Prairie View A&M",
    "SIU-Edwardsville Cougars": "SIU Edwardsville",
    "Seattle Redhawks": "Seattle U",
    "Tenn-Martin Skyhawks": "UT Martin",
}

# Naive-strip trap table (9 entries):
# Pure longest-prefix mascot-strip without EXCEPTION_MAP silently binds each
# of these board names to a real but WRONG D1 school in CBBD.
# Maps board_name -> (wrong_naive_target, correct_cbbd_target).
NAIVE_STRIP_TRAPS: dict[str, tuple[str, str]] = {
    "Arizona St Sun Devils": ("Arizona", "Arizona State"),
    "Colorado St Rams": ("Colorado", "Colorado State"),
    "Illinois St Redbirds": ("Illinois", "Illinois State"),
    "Indiana St Sycamores": ("Indiana", "Indiana State"),
    "Kansas St Wildcats": ("Kansas", "Kansas State"),
    "Michigan St Spartans": ("Michigan", "Michigan State"),
    "Northwestern St Demons": ("Northwestern", "Northwestern State"),
    "San Diego St Aztecs": ("San Diego", "San Diego State"),
    "South Dakota St Jackrabbits": ("South Dakota", "South Dakota State"),
}


class CrosswalkError(ValueError):
    """Raised when crosswalk table invariants are violated."""


def mascot_strip(board_name: str, cbbd_names: Iterable[str]) -> str | None:
    """Deterministic longest-prefix token strip against an exact CBBD name set.

    Drops trailing mascot token(s) one whitespace token at a time and returns
    the longest remaining prefix that exactly equals a name in `cbbd_names`.
    Returns None if no exact token prefix matches. Never uses fuzzy matching.
    """
    if not isinstance(board_name, str):
        return None
    s = board_name.strip()
    if not s:
        return None
    universe = set(cbbd_names)
    tokens = s.split()
    for n in range(len(tokens), 0, -1):
        cand = " ".join(tokens[:n])
        if cand in universe:
            return cand
    return None


def resolve_board_name(
    board_name: str,
    cbbd_names: Iterable[str],
    exceptions: Mapping[str, str] = EXCEPTION_MAP,
) -> tuple[str | None, str | None]:
    """Resolve a board name against a CBBD universe: exception-first, then mascot_strip.

    Returns `(cbbd_name, method)` where method is `"exception"` or `"mascot_strip"`,
    or `(None, None)` when unmapped (fail closed).
    """
    if not isinstance(board_name, str):
        return None, None
    s = board_name.strip()
    if not s:
        return None, None
    universe = set(cbbd_names)
    if s in exceptions:
        target = exceptions[s]
        if target not in universe:
            raise CrosswalkError(f"Exception target {target!r} for {s!r} not in CBBD universe")
        return target, "exception"
    stripped = mascot_strip(s, universe)
    if stripped is not None:
        return stripped, "mascot_strip"
    return None, None


def token_prefix_collision_pairs(cbbd_names: Iterable[str]) -> list[tuple[str, str]]:
    """Return all sorted `(shorter, longer)` pairs where `shorter` is a strict
    leading whitespace-token prefix of `longer` in the CBBD name universe.
    """
    names = sorted({n.strip() for n in cbbd_names if isinstance(n, str) and n.strip()})
    tokenized = [(n, n.split()) for n in names]
    pairs: list[tuple[str, str]] = []
    for i, (short_n, short_t) in enumerate(tokenized):
        slen = len(short_t)
        for j, (long_n, long_t) in enumerate(tokenized):
            if i == j or len(long_t) <= slen:
                continue
            if long_t[:slen] == short_t:
                pairs.append((short_n, long_n))
    return sorted(pairs)


def audit_naive_strip_traps(
    board_names: Iterable[str],
    cbbd_names: Iterable[str],
    exceptions: Mapping[str, str] = EXCEPTION_MAP,
) -> dict[str, tuple[str, str]]:
    """Audit board names for naive mascot-strip traps.

    Returns `{board_name: (naive_target, exception_target)}` for every board
    name where naive `mascot_strip` would silently bind to a different real
    CBBD school than `exceptions`.
    """
    universe = set(cbbd_names)
    traps: dict[str, tuple[str, str]] = {}
    for raw in sorted({b.strip() for b in board_names if isinstance(b, str) and b.strip()}):
        if raw not in exceptions:
            continue
        naive = mascot_strip(raw, universe)
        correct = exceptions[raw]
        if naive is not None and naive != correct:
            traps[raw] = (naive, correct)
    return traps


def load_crosswalk_rows(path: Path = CROSSWALK_CSV) -> list[dict[str, str]]:
    """Load and validate all rows from the versioned crosswalk CSV."""
    p = Path(path)
    with p.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != EXPECTED_HEADERS:
            raise CrosswalkError(
                f"Crosswalk header mismatch: expected {EXPECTED_HEADERS}, got {reader.fieldnames}"
            )
        rows = list(reader)

    seen_keys: set[str] = set()
    seen_targets: dict[str, str] = {}
    csv_exceptions: dict[str, str] = {}
    for idx, row in enumerate(rows, start=2):
        key = (row.get("oddsapi_name") or "").strip()
        target = (row.get("cbbd_name") or "").strip()
        method = (row.get("method") or "").strip()
        vcount_raw = (row.get("verified_game_count") or "").strip()
        if not key or not target:
            raise CrosswalkError(f"Blank name at {p.name}:{idx}")
        if method not in VALID_METHODS:
            raise CrosswalkError(f"Invalid method {method!r} at {p.name}:{idx}")
        try:
            vcount = int(vcount_raw)
        except ValueError as exc:
            raise CrosswalkError(f"Non-integer verified_game_count at {p.name}:{idx}") from exc
        if vcount < 0:
            raise CrosswalkError(f"Negative verified_game_count at {p.name}:{idx}")
        if key in seen_keys:
            raise CrosswalkError(f"Duplicate oddsapi_name {key!r} at {p.name}:{idx}")
        if target in seen_targets:
            raise CrosswalkError(
                f"Target collision on {target!r}: {seen_targets[target]!r} and {key!r}"
            )
        seen_keys.add(key)
        seen_targets[target] = key
        if method == "exception":
            csv_exceptions[key] = target

    if path == CROSSWALK_CSV and csv_exceptions != EXCEPTION_MAP:
        raise CrosswalkError("EXCEPTION_MAP does not match exception rows in versioned CSV")
    return rows


@lru_cache(maxsize=8)
def load_crosswalk(path: Path = CROSSWALK_CSV) -> dict[str, str]:
    """Return validated exact mapping `{oddsapi_name: cbbd_name}` for runtime binding.

    Only rows with game-level attestation (`verified_game_count` >= 1) are bindable.
    A row with no verified game (Florida Gators, whose only board appearance is a
    Jan 2 game outside the CBBD capture window) is excluded: it resolves to None and
    fails closed until a captured game attests it.
    """
    return {
        r["oddsapi_name"].strip(): r["cbbd_name"].strip()
        for r in load_crosswalk_rows(path)
        if int(r["verified_game_count"].strip()) >= 1
    }


@lru_cache(maxsize=8)
def unattested_board_names(path: Path = CROSSWALK_CSV) -> frozenset[str]:
    """Board names present in the versioned table but excluded for lack of game attestation."""
    return frozenset(
        r["oddsapi_name"].strip()
        for r in load_crosswalk_rows(path)
        if int(r["verified_game_count"].strip()) < 1
    )


def lookup_board_name(
    board_name: str | None,
    crosswalk: Mapping[str, str] | None = None,
) -> str | None:
    """Exact lookup of a board team name in the versioned crosswalk.

    Returns the canonical CBBD school name or None if absent (fail closed).
    """
    if not isinstance(board_name, str):
        return None
    s = board_name.strip()
    if not s:
        return None
    table = load_crosswalk() if crosswalk is None else crosswalk
    return table.get(s)


def _parse_utc(ts: str) -> datetime:
    d = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone: {ts!r}")
    return d.astimezone(timezone.utc)


def _cbbd_id(value: object) -> str | None:
    """Canonical CBBD game id as non-empty text, or None when absent/invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else None
    if isinstance(value, str):
        return value.strip() or None
    return None


def _board_identity(bg: Mapping[str, object]) -> tuple[str | None, str | None, str]:
    """Typed board (home, away, tip). Conflicting aliases or non-text values give None."""
    if not isinstance(bg, Mapping):
        return None, None, ""

    def pick(keys):
        vals = []
        for k in keys:
            v = bg.get(k)
            if v is None:
                continue
            if not isinstance(v, str):
                return None, False
            if v.strip():
                vals.append(v.strip())
        if any(v != vals[0] for v in vals[1:]):
            return None, False
        return (vals[0] if vals else ""), True

    home, ok_h = pick(("home_team", "home"))
    away, ok_a = pick(("away_team", "away"))
    tip, ok_t = pick(("commence_time", "tip_utc"))
    return (home if ok_h and home else None), (away if ok_a and away else None), (tip if ok_t else "")


def verify_game_pairing(
    board_games: Iterable[Mapping[str, str]],
    cbbd_games: Iterable[Mapping[str, object]],
    *,
    crosswalk: Mapping[str, str] | None = None,
    tip_window_s: int = DEFAULT_TIP_WINDOW_S,
) -> dict[str, object]:
    """Verify board games against CBBD games at game level (both teams + orientation + tip).

    Each board game mapping must carry `home_team` (or `home`), `away_team` (or `away`),
    and `commence_time` (or `tip_utc`).
    Each CBBD game mapping must carry `homeTeam`, `awayTeam`, and `startDate`.
    """
    table = load_crosswalk() if crosswalk is None else crosswalk
    cbbd_index: list[tuple[str, str, datetime, str]] = []
    cbbd_tips: list[datetime] = []
    unidentified: list[tuple[str, str, datetime]] = []
    for g in cbbd_games:
        if not isinstance(g, Mapping):
            continue
        h = g.get("homeTeam")
        a = g.get("awayTeam")
        sd = g.get("startDate")
        if not isinstance(h, str) or not isinstance(a, str) or not h.strip() or not a.strip() or not sd:
            continue
        h, a = h.strip(), a.strip()
        try:
            tip = _parse_utc(str(sd))
        except (ValueError, TypeError):
            continue
        cid = _cbbd_id(g.get("id"))
        cbbd_tips.append(tip)
        if cid is None:
            # A CBBD game without an id cannot attest a pairing.
            unidentified.append((h, a, tip))
            continue
        cbbd_index.append((h, a, tip, cid))

    max_cbbd_tip = max(cbbd_tips) if cbbd_tips else None
    min_cbbd_tip = min(cbbd_tips) if cbbd_tips else None

    verified: list[dict[str, object]] = []
    flipped: list[dict[str, object]] = []
    failed: list[dict[str, object]] = []
    outside_window: list[dict[str, object]] = []

    for bg in board_games:
        raw_home, raw_away, raw_tip = _board_identity(bg)
        try:
            if raw_home is None or raw_away is None or not raw_tip:
                raise ValueError("BOARD_IDENTITY_INCOMPLETE")
            tip = _parse_utc(raw_tip)
        except (ValueError, TypeError):
            failed.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": None, "mapped_home": None,
                "reason": "BOARD_TIP_OR_TEAMS_MISSING_OR_INVALID",
            })
            continue

        mapped_home = lookup_board_name(raw_home, table)
        mapped_away = lookup_board_name(raw_away, table)
        if mapped_home is None or mapped_away is None:
            failed.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "UNMAPPED_TEAM",
            })
            continue

        direct = [
            (cid, abs((ctip - tip).total_seconds()))
            for ch, ca, ctip, cid in cbbd_index
            if ch == mapped_home and ca == mapped_away and abs((ctip - tip).total_seconds()) <= tip_window_s
        ]
        reverse = [
            (cid, abs((ctip - tip).total_seconds()))
            for ch, ca, ctip, cid in cbbd_index
            if ch == mapped_away and ca == mapped_home and abs((ctip - tip).total_seconds()) <= tip_window_s
        ]

        if len(direct) == 1 and not reverse:
            cid, delta_s = direct[0]
            verified.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "cbbd_game_id": cid, "tip_delta_s": delta_s,
            })
        elif reverse and not direct:
            flipped.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "ORIENTATION_FLIPPED",
            })
        elif len(direct) > 1 or (direct and reverse):
            failed.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "AMBIGUOUS_CBBD_GAME",
            })
        elif any(
            ((ch == mapped_home and ca == mapped_away) or (ch == mapped_away and ca == mapped_home))
            and abs((ctip - tip).total_seconds()) <= tip_window_s
            for ch, ca, ctip in unidentified
        ):
            failed.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "CBBD_GAME_ID_MISSING",
            })
        elif max_cbbd_tip is not None and (tip > max_cbbd_tip or (min_cbbd_tip is not None and tip < min_cbbd_tip)):
            outside_window.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "OUTSIDE_CBBD_CAPTURE_WINDOW",
            })
        else:
            failed.append({
                "away": raw_away, "home": raw_home, "tip_utc": raw_tip,
                "mapped_away": mapped_away, "mapped_home": mapped_home,
                "reason": "NO_MATCHING_CBBD_GAME",
            })

    return {
        "verified": verified,
        "flipped": flipped,
        "failed": failed,
        "outside_window": outside_window,
        "max_tip_delta_s": max((r["tip_delta_s"] for r in verified), default=0.0),
    }
