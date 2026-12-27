"""Fail-closed PGA pregame data snapshot adapter; no network or invented provider claims."""
from datetime import datetime, timezone
import hashlib
import json
import math

REQUIRED = ("provider", "event_id", "captured_utc", "event_start_utc",
            "source_sha256", "players")


def _utc(v):
    if not isinstance(v, str) or not v.endswith("Z"):
        raise ValueError("UTC_Z_REQUIRED")
    dt = datetime.fromisoformat(v[:-1] + "+00:00")
    if dt.utcoffset().total_seconds() != 0:
        raise ValueError("UTC_REQUIRED")
    return dt


SG = ("sg_ott", "sg_app", "sg_arg", "sg_putt")
ID_KEYS = ("player_id", "dg_id", "id")


def _finite(v):
    try:
        return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)
    except OverflowError:
        return False


def _source_records(raw):
    """{player id as text: [records with strokes-gained numbers]} found anywhere in the source JSON."""
    out, todo = {}, []
    try:
        todo.append(json.loads(raw))
    except (ValueError, RecursionError):
        pass
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            if any(k in x for k in SG):
                for k in ID_KEYS:
                    if type(x.get(k)) in (str, int):
                        out.setdefault(str(x[k]).strip(), []).append(x)
                        break
            todo.extend(x.values())
        elif isinstance(x, list):
            todo.extend(x)
    return out


def _backed(player, records):
    """Every source record of the golfer holds the same four numbers (and round_sd, when it has one)."""
    return bool(records) and all(
        all(_finite(r.get(k)) and math.isclose(r[k], player[k], abs_tol=1e-9) for k in SG)
        and ("round_sd" not in r or _finite(r["round_sd"]) and math.isclose(r["round_sd"], player["round_sd"], abs_tol=1e-9))
        for r in records)


def validate_snapshot(snapshot, source_bytes, *, provider_verified=False):
    """No accepted feed unless external provenance is independently attested.

    source_sha256 is a byte-integrity check, NOT proof of provider identity or time. The strokes-gained
    numbers must be the ones in those bytes; a round_sd worked out elsewhere is listed in not_in_source.
    """
    reasons = []
    if not isinstance(snapshot, dict):
        return {"status": "BLOCKED", "reasons": ["INVALID_SNAPSHOT"]}
    for key in REQUIRED:
        if key not in snapshot or snapshot[key] in (None, "", []):
            reasons.append("MISSING_" + key.upper())
    if provider_verified is not True:
        reasons.append("PROVIDER_NOT_VERIFIED")
    if not isinstance(source_bytes, bytes):
        reasons.append("SOURCE_BYTES_REQUIRED")
    else:
        digest = hashlib.sha256(source_bytes).hexdigest()
        if snapshot.get("source_sha256") != digest:
            reasons.append("SOURCE_HASH_MISMATCH")
    try:
        if _utc(snapshot["captured_utc"]) >= _utc(snapshot["event_start_utc"]):
            reasons.append("POST_START_CAPTURE")
    except (KeyError, ValueError, TypeError, OverflowError):
        reasons.append("INVALID_CLOCK")
    players = snapshot.get("players")
    if not isinstance(players, list) or len(players) < 2:
        reasons.append("FIELD_REQUIRED")
    else:
        seen = set()
        for i, p in enumerate(players):
            if not isinstance(p, dict):
                reasons.append("INVALID_PLAYER_ROW")
                continue
            pid = p.get("player_id")
            if not isinstance(pid, str) or not pid.strip():
                reasons.append("PLAYER_ID_REQUIRED")
            elif pid in seen:
                reasons.append("DUPLICATE_PLAYER")
            else:
                seen.add(pid)
            if p.get("identity_verified") is not True:
                reasons.append("PLAYER_ID_NOT_VERIFIED")
            for k in ("sg_ott", "sg_app", "sg_arg", "sg_putt", "round_sd"):
                v = p.get(k)
                if not _finite(v):
                    reasons.append("INVALID_" + k.upper())
            if isinstance(p.get("round_sd"), (int, float)) and p["round_sd"] <= 0:
                reasons.append("INVALID_ROUND_SD")
    if not reasons:
        records = _source_records(source_bytes)
        found = [records.get(p["player_id"].strip(), []) for p in players]
        if not all(_backed(p, r) for p, r in zip(players, found)):
            reasons.append("STATS_NOT_IN_SOURCE")
    if reasons:
        return {"status": "BLOCKED", "reasons": sorted(set(reasons))}
    return {"status": "PREGAME_EVIDENCE_ONLY_UNCALIBRATED",
            "players": [{**p, "source_status": "PREGAME_VERIFIED"} for p in players],
            "source_sha256": snapshot["source_sha256"],
            "not_in_source": [] if all("round_sd" in r for x in found for r in x) else ["round_sd"],
            "betting_status": "PAPER_0U"}
