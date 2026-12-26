#!/usr/bin/env python3
"""Preregistered CFB Bowl-Game Forward-Validation Logger & Chronological Evaluator. PAPER / 0u.

Enforces strict point-in-time (PIT) integrity for live 2026-27+ bowl games:
- Append-only SHA-256 hash-chained JSONL log (never edits prior entries).
- Rejects missing/malformed timestamps, post-kickoff captures (captured_utc >= kickoff_utc),
  missing source SHA-256 receipts, non-finite probabilities, or invalid American odds.
- Never manufactures probabilities, quotes, timestamps, or EV.
- Computes chronological Brier, log-loss, 10-bin ECE, Wilson 95% CIs, and Holm-Bonferroni
  adjusted p-values across preregistered bowl families.
- Always stamps PAPER / 0u and MODEL_UNVALIDATED_PAPER_0U.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path

STATUS_STAMP = {
    "mode": "PAPER",
    "stake_u": 0,
    "validation_status": "MODEL_UNVALIDATED_PAPER_0U",
    "official_counted": 0,
}

BOWL_FAMILIES = frozenset({"BOWL_SPREAD", "BOWL_ML", "BOWL_TOTAL_FROZEN", "BOWL_TOTAL_C431A", "BOWL_1H"})
HEX64_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")


class ForwardValidationError(ValueError):
    """Fail-closed error for PIT, provenance, or schema violations."""


def _parse_utc(value: str, label: str) -> dt.datetime:
    if not isinstance(value, str) or not value.strip():
        raise ForwardValidationError(f"TIMESTAMP_MISSING:{label}")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        t = dt.datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ForwardValidationError(f"TIMESTAMP_INVALID:{label}") from exc
    if t.tzinfo is None:
        raise ForwardValidationError(f"TIMESTAMP_NAIVE:{label}")
    return t.astimezone(dt.timezone.utc)


def _check_prob(p, label: str) -> float:
    if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not (0.0 < p < 1.0):
        raise ForwardValidationError(f"PROB_INVALID:{label}")
    return float(p)


def _check_odds(odds, label: str) -> float:
    if isinstance(odds, bool) or not isinstance(odds, (int, float)) or not math.isfinite(odds) or abs(odds) < 100:
        raise ForwardValidationError(f"ODDS_INVALID:{label}")
    return float(odds)


def _check_sha256(digest: str, label: str) -> str:
    if not isinstance(digest, str) or not HEX64_RE.fullmatch(digest.strip().lower()):
        raise ForwardValidationError(f"RECEIPT_SHA256_INVALID:{label}")
    h = digest.strip().lower()
    return h if h.startswith("sha256:") else "sha256:" + h


def _canonical_hash(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def load_and_verify(log_path: Path) -> list[dict]:
    """Read and verify the entire SHA-256 hash chain."""
    log_path = Path(log_path)
    if not log_path.exists():
        return []
    entries = []
    prev = "GENESIS"
    for idx, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ForwardValidationError(f"JSON_CORRUPT:line_{idx}") from exc
        if not isinstance(row, dict) or row.get("prev_hash") != prev:
            raise ForwardValidationError(f"CHAIN_BROKEN:line_{idx}")
        expected = row.get("entry_hash")
        body = {k: v for k, v in row.items() if k != "entry_hash"}
        if expected != _canonical_hash(body):
            raise ForwardValidationError(f"ENTRY_HASH_MISMATCH:line_{idx}")
        prev = expected
        entries.append(row)
    return entries


def _append(log_path: Path, payload: dict) -> dict:
    log_path = Path(log_path)
    entries = load_and_verify(log_path)
    prev = entries[-1]["entry_hash"] if entries else "GENESIS"
    body = {**payload, **STATUS_STAMP, "prev_hash": prev}
    entry = {**body, "entry_hash": _canonical_hash(body)}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def record_prediction(
    log_path: Path,
    *,
    game_id: str,
    family: str,
    home_team: str,
    away_team: str,
    kickoff_utc: str,
    captured_utc: str,
    registration_utc: str,
    p_model: float,
    p_market_novig: float,
    dk_odds: float,
    source_receipt_sha256: str,
    source_url: str,
    line: float | None = None,
    neutral_site: bool = True,
) -> dict:
    """Append one PIT-verified pregame bowl prediction (never post-kickoff)."""
    if family not in BOWL_FAMILIES:
        raise ForwardValidationError(f"FAMILY_UNSUPPORTED:{family}")
    if not isinstance(game_id, str) or not game_id.strip():
        raise ForwardValidationError("GAME_ID_REQUIRED")
    if not isinstance(home_team, str) or not home_team.strip() or not isinstance(away_team, str) or not away_team.strip():
        raise ForwardValidationError("TEAM_NAMES_REQUIRED")
    if not isinstance(source_url, str) or not source_url.strip():
        raise ForwardValidationError("SOURCE_URL_REQUIRED")
    if type(neutral_site) is not bool:
        raise ForwardValidationError("NEUTRAL_SITE_NOT_BOOL")

    ko = _parse_utc(kickoff_utc, "kickoff_utc")
    cap = _parse_utc(captured_utc, "captured_utc")
    reg = _parse_utc(registration_utc, "registration_utc")

    if ko <= reg:
        raise ForwardValidationError("GAME_BEFORE_PREREGISTRATION")
    if cap >= ko:
        raise ForwardValidationError("CAPTURE_AT_OR_AFTER_KICKOFF")

    pm = _check_prob(p_model, "p_model")
    pk = _check_prob(p_market_novig, "p_market_novig")
    odds = _check_odds(dk_odds, "dk_odds")
    rec_sha = _check_sha256(source_receipt_sha256, "source_receipt_sha256")
    if line is not None and (isinstance(line, bool) or not isinstance(line, (int, float)) or not math.isfinite(line)):
        raise ForwardValidationError("LINE_INVALID")

    existing = load_and_verify(log_path)
    for e in existing:
        if e.get("type") == "BOWL_PREDICTION" and e.get("game_id") == game_id and e.get("family") == family:
            raise ForwardValidationError(f"DUPLICATE_PREDICTION:{game_id}:{family}")

    return _append(
        log_path,
        {
            "type": "BOWL_PREDICTION",
            "game_id": game_id.strip(),
            "family": family,
            "home_team": home_team.strip(),
            "away_team": away_team.strip(),
            "neutral_site": neutral_site,
            "kickoff_utc": ko.isoformat(),
            "captured_utc": cap.isoformat(),
            "registration_utc": reg.isoformat(),
            "line": float(line) if line is not None else None,
            "dk_odds": odds,
            "p_model": pm,
            "p_market_novig": pk,
            "source_receipt_sha256": rec_sha,
            "source_url": source_url.strip(),
        },
    )


def record_outcome(
    log_path: Path,
    *,
    game_id: str,
    family: str,
    outcome: str,
    settled_utc: str,
    final_receipt_sha256: str,
    second_source_confirmed: bool,
) -> dict:
    """Append one verified outcome (W/L/P) for an existing pregame bowl prediction."""
    if outcome not in ("W", "L", "P"):
        raise ForwardValidationError(f"OUTCOME_INVALID:{outcome}")
    if second_source_confirmed is not True:
        raise ForwardValidationError("SECOND_SOURCE_CONFIRMATION_REQUIRED")
    settled = _parse_utc(settled_utc, "settled_utc")
    rec_sha = _check_sha256(final_receipt_sha256, "final_receipt_sha256")

    entries = load_and_verify(log_path)
    preds = [e for e in entries if e.get("type") == "BOWL_PREDICTION" and e.get("game_id") == game_id and e.get("family") == family]
    if len(preds) != 1:
        raise ForwardValidationError(f"PREDICTION_NOT_FOUND:{game_id}:{family}")
    ko = _parse_utc(preds[0]["kickoff_utc"], "kickoff_utc")
    if settled <= ko:
        raise ForwardValidationError("SETTLED_BEFORE_KICKOFF")
    for e in entries:
        if e.get("type") == "BOWL_OUTCOME" and e.get("game_id") == game_id and e.get("family") == family:
            raise ForwardValidationError(f"DUPLICATE_OUTCOME:{game_id}:{family}")

    return _append(
        log_path,
        {
            "type": "BOWL_OUTCOME",
            "game_id": game_id,
            "family": family,
            "outcome": outcome,
            "settled_utc": settled.isoformat(),
            "final_receipt_sha256": rec_sha,
            "second_source_confirmed": True,
        },
    )


def _ece_10bin(pairs: list[tuple[float, int]]) -> float:
    if not pairs:
        return 0.0
    n = len(pairs)
    ece = 0.0
    for b in range(10):
        lo, hi = b / 10.0, (b + 1) / 10.0
        bucket = [(p, y) for p, y in pairs if (lo <= p < hi) or (b == 9 and p == 1.0)]
        if bucket:
            avg_p = sum(p for p, _ in bucket) / len(bucket)
            avg_y = sum(y for _, y in bucket) / len(bucket)
            ece += (len(bucket) / n) * abs(avg_p - avg_y)
    return round(ece, 6)


def _wilson_ci95(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    p, z = k / n, 1.96
    den = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return [round(max(0.0, center - half), 6), round(min(1.0, center + half), 6)]


def _normal_one_sided_p(diffs: list[float]) -> float:
    """One-sided paired z-test p-value for H1: mean(diff) < 0 (model beats market)."""
    n = len(diffs)
    if n < 2:
        return 1.0
    m = sum(diffs) / n
    var = sum((x - m) ** 2 for x in diffs) / (n - 1)
    if var <= 0.0:
        return 0.0 if m < 0 else 1.0
    z = m / math.sqrt(var / n)
    return round(0.5 * math.erfc(-z / math.sqrt(2.0)), 6)


def holm_bonferroni(p_values: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni step-down adjusted p-values across preregistered families."""
    m = len(p_values)
    if m == 0:
        return {}
    ordered = sorted(p_values.items(), key=lambda kv: kv[1])
    adjusted = {}
    running_max = 0.0
    for rank, (name, p) in enumerate(ordered):
        val = min(1.0, (m - rank) * p)
        running_max = max(running_max, val)
        adjusted[name] = round(running_max, 6)
    return adjusted


def evaluate_chronological(log_path: Path, *, min_n: int = 35) -> dict:
    """Evaluate graded bowl predictions in strict kickoff order with Holm-Bonferroni correction."""
    entries = load_and_verify(log_path)
    preds = {(e["game_id"], e["family"]): e for e in entries if e.get("type") == "BOWL_PREDICTION"}
    outcomes = {(e["game_id"], e["family"]): e for e in entries if e.get("type") == "BOWL_OUTCOME"}

    by_family: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for key, pred in preds.items():
        if key in outcomes:
            by_family[pred["family"]].append((pred, outcomes[key]))

    families_out = {}
    raw_pvals = {}
    for fam in sorted(by_family):
        rows = sorted(by_family[fam], key=lambda pair: (pair[0]["kickoff_utc"], pair[0]["game_id"]))
        decided = [(p, o) for p, o in rows if o["outcome"] in ("W", "L")]
        pushes = sum(1 for _, o in rows if o["outcome"] == "P")
        n = len(decided)
        if n == 0:
            families_out[fam] = {"n_decided": 0, "n_pushes": pushes, "status": "UNDERPOWERED_HOLD"}
            continue
        ys = [1 if o["outcome"] == "W" else 0 for _, o in decided]
        brier_m = [((p["p_model"] - y) ** 2) for (p, _), y in zip(decided, ys)]
        brier_k = [((p["p_market_novig"] - y) ** 2) for (p, _), y in zip(decided, ys)]
        ll_m = [-(y * math.log(p["p_model"]) + (1 - y) * math.log(1 - p["p_model"])) for (p, _), y in zip(decided, ys)]
        ll_k = [-(y * math.log(p["p_market_novig"]) + (1 - y) * math.log(1 - p["p_market_novig"])) for (p, _), y in zip(decided, ys)]
        diffs = [bm - bk for bm, bk in zip(brier_m, brier_k)]
        pval = _normal_one_sided_p(diffs)
        raw_pvals[fam] = pval
        wins = sum(ys)
        families_out[fam] = {
            "n_decided": n,
            "n_pushes": pushes,
            "wins": wins,
            "hit_rate": round(wins / n, 6),
            "hit_rate_wilson95": _wilson_ci95(wins, n),
            "brier_model": round(sum(brier_m) / n, 6),
            "brier_market_novig": round(sum(brier_k) / n, 6),
            "delta_brier": round(sum(diffs) / n, 6),
            "logloss_model": round(sum(ll_m) / n, 6),
            "logloss_market_novig": round(sum(ll_k) / n, 6),
            "ece_10bin": _ece_10bin([(p["p_model"], y) for (p, _), y in zip(decided, ys)]),
            "p_value_raw": pval,
            "status": "UNDERPOWERED_HOLD" if n < min_n else "EVALUATED_REQUIRES_INDEPENDENT_REVIEW",
        }

    holm = holm_bonferroni(raw_pvals)
    for fam, p_adj in holm.items():
        families_out[fam]["p_value_holm"] = p_adj

    return {**STATUS_STAMP, "min_n_required": min_n, "families": families_out}
