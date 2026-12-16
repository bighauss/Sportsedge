"""One Run it command for every agent. PAPER / 0u.

Private odds bytes are checked against the caller's snapshot hash and then
dropped. They are never written into the receipt. The native runner is called
only when its required inputs are present. A priced result stays HOLD with
PAPER_NOT_CERTIFIED: a synthetic or unverified run is not an official card.

NFL calls models.nfl.runit_nfl. CFB, MLB, and PGA call their existing
runners and gates. CBB calls cbb_run_it.build only when the capture fields
that function requires are all present.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "sportsedge-runit-receipt-v1"
WIRED = {
    "NFL": "models/nfl/game_model_r2/dist.json",
    "CBB": "models/cbb/sportsedge_cbb_model.py",
    "CFB": "models/cfb/sportsedge_cfb_model.py",
    "MLB": "models/mlb/sportsedge_mlb_model.py",
    "PGA": "models/pga/tournament_sim.py",
}
AUTHORIZED = frozenset({"grok-build", "muse", "chatgpt", "grok-bot", "rocky"})
CBB_FIELDS = ("season", "now_utc", "games", "boxes", "observed_utc", "ratings_body",
              "ratings_receipt", "espn", "espn_sha", "espn_captured", "board_rows",
              "board_captured_utc")
ROOT = Path(__file__).resolve().parents[2]


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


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
    fields.setdefault("projections", None)
    fields.setdefault("probabilities", None)
    fields.setdefault("ranking", [])
    fields.setdefault("card", None)
    fields.update(status="HOLD", hold_reasons=reasons)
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
    digest = _sha256((ROOT / WIRED[sport]).read_bytes())
    return digest == claimed, digest


def _on_path(directory: Path):
    text = str(directory)
    if text not in sys.path:
        sys.path.insert(0, text)


def _parse(inputs_bytes: bytes):
    doc = json.loads(inputs_bytes.decode())
    if not isinstance(doc, dict):
        raise ValueError("inputs_shape")
    return doc


def _when(raw):
    if not isinstance(raw, str):
        raise ValueError("clock")
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _nfl_projections(inputs_bytes: bytes):
    _on_path(ROOT / "models" / "nfl")
    import runit_nfl as runner
    doc = _parse(inputs_bytes)
    if not isinstance(doc.get("base"), dict):
        raise ValueError("inputs_shape")
    forecasts, _audit = runner.build_forecasts(doc["base"], doc.get("adjustments") or ())
    return {game: [pts[0], pts[1]] for game, pts in sorted(forecasts.items())}


def _execute_nfl(doc, inputs_bytes):
    _on_path(ROOT / "models" / "nfl")
    import runit_nfl as runner
    if not isinstance(doc.get("base"), dict):
        raise ValueError("inputs_shape")
    if "board" not in doc:
        return {
            "runner": "runit_nfl.build_forecasts",
            "hold": "PRICING_NOT_WIRED",
            "projections": _nfl_projections(inputs_bytes),
            "probabilities": None,
            "ranking": [],
            "card": None,
        }
    try:
        result = runner.run(doc["board"], doc["base"], doc.get("adjustments") or ())
    except Exception as exc:
        return {"runner": "runit_nfl.run", "hold": "NFL_RUNNER_REFUSED",
                "runner_error": type(exc).__name__, "card": None}
    base = result["forecast_audit"]["base"]
    projections = {game: [row["away_pts"], row["home_pts"]] for game, row in sorted(base.items())}
    probabilities = []
    for row in result["rows"]:
        if row.get("model_p") is None:
            continue
        probabilities.append({
            "game": row.get("game"),
            "market": row.get("market"),
            "model_p": round(float(row["model_p"]), 6),
            "status": row.get("status"),
        })
    return {
        "runner": "runit_nfl.run",
        "hold": "PAPER_NOT_CERTIFIED",
        "projections": projections,
        "probabilities": probabilities,
        "ranking": [],
        "card": None,
        "validated_count": len(result["card"]),
        "experimental_count": len(result["experimental_card"]),
    }


def _execute_cbb(doc):
    missing = [name for name in CBB_FIELDS if name not in doc]
    if missing:
        return {"runner": "cbb_run_it.build", "hold": "CBB_PRIVATE_CAPTURE_REQUIRED",
                "missing": missing, "card": None}
    _on_path(ROOT / "models" / "cbb")
    import cbb_run_it as runner
    args = dict(doc)
    args["now_utc"] = _when(args["now_utc"])
    with tempfile.TemporaryDirectory() as work:
        args["work"] = work
        card, _names, _extra = runner.build(**{key: args[key] for key in CBB_FIELDS}, work=work)
    return {
        "runner": "cbb_run_it.build",
        "hold": "PAPER_NOT_CERTIFIED",
        "projections": None,
        "probabilities": None,
        "ranking": [],
        "card": None,
        "card_sha256": card.get("card_sha256"),
        "official_counted_seen": card.get("official_counted"),
    }


def _no_network(*_args, **_kwargs):
    raise RuntimeError("WEATHER_NOT_IN_INPUTS")


def _execute_cfb(doc):
    if not isinstance(doc.get("intake"), dict) or not isinstance(doc.get("cap"), dict) or "now_utc" not in doc:
        return {"runner": "cfb_run_it.run", "hold": "CFB_INTAKE_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "cfb")
    import cfb_run_it as runner
    try:
        runner.run(doc["intake"], doc["cap"], _when(doc["now_utc"]), weather_fetch=_no_network,
                   allow_no_injury_feed=False)
    except Exception as exc:
        return {"runner": "cfb_run_it.run", "hold": "CFB_RUNNER_REFUSED",
                "runner_error": type(exc).__name__, "card": None}
    return {"runner": "cfb_run_it.run", "hold": "PAPER_NOT_CERTIFIED", "card": None}


def _execute_mlb(doc):
    if "games" not in doc:
        return {"runner": "sportsedge_mlb_model.run_card", "hold": "MLB_INPUT_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "mlb")
    import sportsedge_mlb_model as runner
    with tempfile.TemporaryDirectory() as work:
        try:
            kept, _markdown = runner.run_card(doc, out_dir=work)
        except Exception as exc:
            return {"runner": "sportsedge_mlb_model.run_card", "hold": "MLB_RUNNER_REFUSED",
                    "runner_error": type(exc).__name__, "card": None}
    return {
        "runner": "sportsedge_mlb_model.run_card",
        "hold": "PAPER_NOT_CERTIFIED" if kept else "MLB_UNPRICED",
        "ranking": [],
        "card": None,
        "row_count": len(kept),
    }


def _execute_pga(doc, odds_bytes: bytes):
    if not isinstance(doc.get("snapshot"), dict):
        return {"runner": "snapshot_gate.validate_snapshot", "hold": "PGA_SNAPSHOT_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "pga")
    import snapshot_gate as gate
    # The caller cannot self-attest the provider. Verification stays false.
    result = gate.validate_snapshot(doc["snapshot"], odds_bytes, provider_verified=False)
    return {
        "runner": "snapshot_gate.validate_snapshot",
        "hold": "PGA_PROVIDER_NOT_VERIFIED",
        "gate_status": result.get("status"),
        "gate_reasons": result.get("reasons"),
        "card": None,
    }


def _execute(sport, doc, odds_bytes, inputs_bytes):
    if sport == "NFL":
        return _execute_nfl(doc, inputs_bytes)
    if sport == "CBB":
        return _execute_cbb(doc)
    if sport == "CFB":
        return _execute_cfb(doc)
    if sport == "MLB":
        return _execute_mlb(doc)
    return _execute_pga(doc, odds_bytes)


def dispatch(sport, *, model_sha256, odds_snapshot_sha256, inputs_sha256, seed,
             odds_bytes=None, inputs_bytes=None, registry_dir, agent_id=None,
             now_utc=None, max_age_seconds=None):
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
        "agent_id": agent_id,
    }
    if agent_id not in AUTHORIZED:
        return _hold("UNAUTHORIZED_AGENT", **base)
    if not isinstance(registry_dir, (str, Path)) or not str(registry_dir):
        return _hold("MISSING_REGISTRY", **base)
    registry = Path(registry_dir)
    registry.mkdir(parents=True, exist_ok=True)
    os.chmod(registry, 0o700)
    if sport not in WIRED:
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
    ok, actual = _verified_model(sport, model_sha256)
    base["model_sha256_actual"] = actual
    if not ok:
        return _store(registry, base, _hold("MODEL_PIN_MISMATCH", **base))
    base["model_verified"] = True
    if inputs_bytes is None or _sha256(bytes(inputs_bytes)) != inputs_sha256:
        return _store(registry, base, _hold("INPUTS_MISMATCH", **base))
    try:
        doc = _parse(bytes(inputs_bytes))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return _store(registry, base, _hold("INPUTS_SHAPE", **base))
    lock = _lock(registry)
    try:
        prior = _prior(registry, base)
        if prior is not None:
            return prior
        if _stale(doc, now_utc, max_age_seconds):
            return _store(registry, base, _hold("STALE_CAPTURE", **base))
        try:
            produced = _execute(sport, doc, bytes(odds_bytes), bytes(inputs_bytes))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return _store(registry, base, _hold("INPUTS_SHAPE", **base))
        body = dict(base)
        body.update(produced)
        if "PAPER_NOT_CERTIFIED" == produced.get("hold"):
            reasons = ["PAPER_NOT_CERTIFIED"]
        else:
            reasons = [produced.get("hold") or "HOLD"]
        body.pop("hold", None)
        return _store(registry, base, _hold(reasons[0], hold_reasons=reasons, **body))
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


def _stale(doc, now_utc, max_age_seconds) -> bool:
    if max_age_seconds is None or now_utc is None or "captured_utc" not in doc:
        return False
    captured = _when(doc["captured_utc"])
    return (now_utc - captured).total_seconds() > max_age_seconds


def _lock(registry: Path):
    handle = open(registry / ".lock", "a+")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    return handle


def _prior(registry: Path, base: dict):
    path = registry / _request_key(base["sport"], base["model_sha256"], base["odds_snapshot_sha256"],
                                   base["inputs_sha256"], base["seed"])
    if not path.exists():
        return None
    return _read_existing(path, _hold("REGISTRY_TAMPER", **base))


def _store(registry: Path, base: dict, receipt: dict) -> dict:
    path = registry / _request_key(base["sport"], base["model_sha256"], base["odds_snapshot_sha256"],
                                   base["inputs_sha256"], base["seed"])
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
        tampered = _hold("REGISTRY_TAMPER")
        tampered["duplicate"] = False
        return tampered
    claimed = got.get("receipt_sha256")
    check = _sha256(_canonical({k: v for k, v in got.items() if k != "receipt_sha256"}))
    if claimed != check:
        tampered = _hold("REGISTRY_TAMPER", sport=fallback.get("sport"), agent_id=fallback.get("agent_id"))
        tampered["duplicate"] = False
        return tampered
    got["duplicate"] = True
    got["official_counted"] = 0
    got["approved_stake_u"] = 0
    return got
