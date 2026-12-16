"""One Run it command for every agent. PAPER / 0u.

The receipt is the canonical result. Private odds bytes are checked against
the caller's snapshot hash and then dropped. They are never written.
Missing pins, a seed the runner does not consume, or an unwired sport
return HOLD and do not invent a card.

NFL projections come only from models.nfl.runit_nfl.build_forecasts on the
pinned input JSON. Pricing is not dispatched, so the card stays null.
CBB verifies the frozen model file and then HOLDs until a private capture
is supplied to that runner. CFB, MLB, and PGA are not wired.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

SCHEMA = "sportsedge-runit-receipt-v1"
WIRED = {
    "NFL": "models/nfl/game_model_r2/dist.json",
    "CBB": "models/cbb/sportsedge_cbb_model.py",
}
NOT_WIRED = ("CFB", "MLB", "PGA")
ROOT = Path(__file__).resolve().parents[2]


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def _pin(raw) -> bool:
    return isinstance(raw, str) and len(raw) == 64 and all(c in "0123456789abcdef" for c in raw)


def _receipt(body: dict) -> dict:
    body = dict(body)
    body["schema"] = SCHEMA
    body["official_counted"] = 0
    body["approved_stake_u"] = 0
    body["private_bytes_retained"] = False
    body["receipt_sha256"] = _sha256(_canonical({k: v for k, v in body.items() if k != "receipt_sha256"}))
    return body


def _hold(reason, **fields):
    reasons = list(fields.pop("hold_reasons", []))
    if reason not in reasons:
        reasons.append(reason)
    fields.update(status="HOLD", hold_reasons=reasons, projections=None,
                  probabilities=None, ranking=[], card=None)
    return _receipt(fields)


def _request_key(sport, model_sha256, odds_snapshot_sha256, inputs_sha256, seed) -> str:
    return _sha256(_canonical({
        "sport": sport,
        "model_sha256": model_sha256,
        "odds_snapshot_sha256": odds_snapshot_sha256,
        "inputs_sha256": inputs_sha256,
        "seed": seed,
    }))


def _verified_model(sport: str, claimed: str):
    path = ROOT / WIRED[sport]
    digest = _sha256(path.read_bytes())
    return digest == claimed, digest


def _nfl_projections(inputs_bytes: bytes):
    import sys
    nfl = ROOT / "models" / "nfl"
    if str(nfl) not in sys.path:
        sys.path.insert(0, str(nfl))
    import runit_nfl as R
    doc = json.loads(inputs_bytes.decode())
    if not isinstance(doc, dict) or not isinstance(doc.get("base"), dict):
        raise ValueError("inputs_shape")
    forecasts, _audit = R.build_forecasts(doc["base"], doc.get("adjustments") or ())
    return {game: [pts[0], pts[1]] for game, pts in sorted(forecasts.items())}


def dispatch(sport, *, model_sha256, odds_snapshot_sha256, inputs_sha256, seed,
             odds_bytes=None, inputs_bytes=None, registry_dir):
    """Return the canonical receipt. A second call with the same pins reads
    the registry and does not execute again."""
    sport = sport.upper() if isinstance(sport, str) else ""
    base = {
        "sport": sport,
        "model_sha256": model_sha256,
        "odds_snapshot_sha256": odds_snapshot_sha256,
        "inputs_sha256": inputs_sha256,
        "seed": seed,
        "rng": "DETERMINISTIC_NO_RNG",
        "model_verified": False,
    }
    if not isinstance(registry_dir, (str, Path)) or not str(registry_dir):
        return _hold("MISSING_REGISTRY", **base)
    registry = Path(registry_dir)
    registry.mkdir(parents=True, exist_ok=True)
    os.chmod(registry, 0o700)
    if sport not in WIRED and sport not in NOT_WIRED:
        return _hold("UNKNOWN_SPORT", **base)
    if not all(_pin(x) for x in (model_sha256, odds_snapshot_sha256, inputs_sha256)):
        return _hold("MISSING_PIN", **base)
    if type(seed) is not int:
        return _hold("MISSING_SEED", **base)
    if seed != 0:
        return _hold("SEED_UNUSED", **base)
    if odds_bytes is None:
        return _store(registry, base, _hold("MISSING_ODDS_BYTES", **base))
    if not isinstance(odds_bytes, (bytes, bytearray)) or _sha256(bytes(odds_bytes)) != odds_snapshot_sha256:
        return _store(registry, base, _hold("ODDS_SNAPSHOT_MISMATCH", **base))
    if sport in NOT_WIRED:
        return _store(registry, base, _hold("SPORT_NOT_WIRED", **base))
    ok, actual = _verified_model(sport, model_sha256)
    base["model_sha256_actual"] = actual
    if not ok:
        return _store(registry, base, _hold("MODEL_PIN_MISMATCH", **base))
    base["model_verified"] = True
    if inputs_bytes is None or _sha256(bytes(inputs_bytes)) != inputs_sha256:
        return _store(registry, base, _hold("INPUTS_MISMATCH", **base))
    prior = _prior(registry, base)
    if prior is not None:
        return prior
    if sport == "CBB":
        return _store(registry, base, _hold("CBB_PRIVATE_CAPTURE_REQUIRED", **base))
    try:
        projections = _nfl_projections(bytes(inputs_bytes))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return _store(registry, base, _hold("INPUTS_SHAPE", **base))
    body = dict(base)
    body.update(status="HOLD", hold_reasons=["PRICING_NOT_WIRED"],
                projections=projections, probabilities=None, ranking=[], card=None)
    return _store(registry, base, _receipt(body))


def _prior(registry: Path, base: dict):
    key = _request_key(base["sport"], base["model_sha256"], base["odds_snapshot_sha256"],
                       base["inputs_sha256"], base["seed"])
    path = registry / key
    if not path.exists():
        return None
    return _read_existing(path, _hold("REGISTRY_TAMPER", **base))


def _store(registry: Path, base: dict, receipt: dict) -> dict:
    key = _request_key(base["sport"], base["model_sha256"], base["odds_snapshot_sha256"],
                       base["inputs_sha256"], base["seed"])
    path = registry / key
    raw = _canonical(receipt)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return _read_existing(path, receipt)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    stored = dict(receipt)
    stored["duplicate"] = False
    return stored


def _read_existing(path: Path, fallback: dict) -> dict:
    try:
        got = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        tampered = _hold("REGISTRY_TAMPER", **{k: fallback.get(k) for k in (
            "sport", "model_sha256", "odds_snapshot_sha256", "inputs_sha256", "seed", "rng")})
        tampered["duplicate"] = False
        return tampered
    claimed = got.get("receipt_sha256")
    check = _sha256(_canonical({k: v for k, v in got.items() if k != "receipt_sha256"}))
    if claimed != check:
        tampered = _hold("REGISTRY_TAMPER", **{k: fallback.get(k) for k in (
            "sport", "model_sha256", "odds_snapshot_sha256", "inputs_sha256", "seed", "rng")})
        tampered["duplicate"] = False
        return tampered
    got["duplicate"] = True
    got["official_counted"] = 0
    got["approved_stake_u"] = 0
    return got
