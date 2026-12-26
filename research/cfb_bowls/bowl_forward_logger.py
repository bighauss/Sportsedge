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

Audit fixes 2026-12-26 (research code only):
- registration may not predate the design file's commit (REGISTRATION_UTC);
- the write itself must happen before kickoff (``logged_utc`` from the wall clock, or an injected
  ``now_utc`` in tests), so a backdated ``captured_utc`` cannot slip in a late entry;
- every forecast names its ``side``; ``p_model``/``p_market_novig`` are the probability that side wins;
- ``settle_outcome``/``record_settlement`` grade from final scores (pushes, OT, 1H excluding OT,
  cancelled games as VOID); duplicate identities are compared after normalisation;
- Holm-Bonferroni runs over the 4 preregistered primary families whatever has data; the C431-A
  shadow is reported but not in the family set.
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
# Design section 4: Holm across the 4 primary families; C431-A is a shadow of BOWL_TOTAL_FROZEN.
PRIMARY_FAMILIES = ("BOWL_SPREAD", "BOWL_ML", "BOWL_TOTAL_FROZEN", "BOWL_1H")
SHADOW_FAMILIES = ("BOWL_TOTAL_C431A",)
# Design: "Registration Timestamp: the git commit timestamp of this file" (d5ac5e57, 2026-12-23T19:42:24-06:00).
REGISTRATION_UTC = "2026-12-24T01:42:24+00:00"
SIDES_BY_FAMILY = {
    "BOWL_SPREAD": ("HOME", "AWAY"),
    "BOWL_ML": ("HOME", "AWAY"),
    "BOWL_TOTAL_FROZEN": ("OVER", "UNDER"),
    "BOWL_TOTAL_C431A": ("OVER", "UNDER"),
    "BOWL_1H": ("HOME", "AWAY", "OVER", "UNDER"),  # HOME/AWAY = 1H spread, OVER/UNDER = 1H total
}
VOID_STATUSES = frozenset({"CANCELED", "CANCELLED"})
KILL_ECE = 0.06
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


def _now(now_utc: str | None) -> dt.datetime:
    if now_utc is None:
        return dt.datetime.now(dt.timezone.utc)
    return _parse_utc(now_utc, "now_utc")


def _norm_id(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ForwardValidationError(f"{label}_REQUIRED")
    return value.strip()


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
    side: str,
    line: float | None = None,
    neutral_site: bool = True,
    now_utc: str | None = None,
) -> dict:
    """Append one PIT-verified pregame bowl prediction (never post-kickoff).

    ``p_model`` and ``p_market_novig`` are the probability that ``side`` wins (pushes excluded).
    ``line`` is from the selected side's perspective for spreads; it is the total for OVER/UNDER.
    """
    if family not in BOWL_FAMILIES:
        raise ForwardValidationError(f"FAMILY_UNSUPPORTED:{family}")
    game_id = _norm_id(game_id, "GAME_ID")
    if side not in SIDES_BY_FAMILY[family]:
        raise ForwardValidationError(f"SIDE_INVALID:{family}:{side}")
    if not isinstance(home_team, str) or not home_team.strip() or not isinstance(away_team, str) or not away_team.strip():
        raise ForwardValidationError("TEAM_NAMES_REQUIRED")
    if not isinstance(source_url, str) or not source_url.strip():
        raise ForwardValidationError("SOURCE_URL_REQUIRED")
    if type(neutral_site) is not bool:
        raise ForwardValidationError("NEUTRAL_SITE_NOT_BOOL")

    ko = _parse_utc(kickoff_utc, "kickoff_utc")
    cap = _parse_utc(captured_utc, "captured_utc")
    reg = _parse_utc(registration_utc, "registration_utc")
    logged = _now(now_utc)

    if reg < _parse_utc(REGISTRATION_UTC, "REGISTRATION_UTC"):
        raise ForwardValidationError("REGISTRATION_BEFORE_DESIGN_COMMIT")
    if ko <= reg:
        raise ForwardValidationError("GAME_BEFORE_PREREGISTRATION")
    if cap >= ko:
        raise ForwardValidationError("CAPTURE_AT_OR_AFTER_KICKOFF")
    if logged >= ko:
        raise ForwardValidationError("LOGGED_AT_OR_AFTER_KICKOFF")
    if cap > logged:
        raise ForwardValidationError("CAPTURE_AFTER_LOG_TIME")

    pm = _check_prob(p_model, "p_model")
    pk = _check_prob(p_market_novig, "p_market_novig")
    odds = _check_odds(dk_odds, "dk_odds")
    rec_sha = _check_sha256(source_receipt_sha256, "source_receipt_sha256")
    if line is not None and (isinstance(line, bool) or not isinstance(line, (int, float)) or not math.isfinite(line)):
        raise ForwardValidationError("LINE_INVALID")
    if family == "BOWL_ML":
        if line is not None:
            raise ForwardValidationError("LINE_NOT_ALLOWED_FOR_ML")
    elif line is None:
        raise ForwardValidationError(f"LINE_REQUIRED:{family}")
    elif side in ("OVER", "UNDER") and line <= 0:
        raise ForwardValidationError("TOTAL_LINE_NOT_POSITIVE")

    existing = load_and_verify(log_path)
    for e in existing:
        if e.get("type") == "BOWL_PREDICTION" and e.get("game_id") == game_id and e.get("family") == family:
            raise ForwardValidationError(f"DUPLICATE_PREDICTION:{game_id}:{family}")

    return _append(
        log_path,
        {
            "type": "BOWL_PREDICTION",
            "game_id": game_id,
            "family": family,
            "side": side,
            "home_team": home_team.strip(),
            "away_team": away_team.strip(),
            "neutral_site": neutral_site,
            "kickoff_utc": ko.isoformat(),
            "captured_utc": cap.isoformat(),
            "registration_utc": reg.isoformat(),
            "logged_utc": logged.isoformat(),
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
    now_utc: str | None = None,
    _final: dict | None = None,
) -> dict:
    """Append one verified outcome (W/L/P, or VOID for a cancelled game) for an existing prediction.

    Prefer ``record_settlement``, which derives the outcome from final scores.
    """
    if outcome not in ("W", "L", "P", "VOID"):
        raise ForwardValidationError(f"OUTCOME_INVALID:{outcome}")
    if second_source_confirmed is not True:
        raise ForwardValidationError("SECOND_SOURCE_CONFIRMATION_REQUIRED")
    game_id = _norm_id(game_id, "GAME_ID")
    settled = _parse_utc(settled_utc, "settled_utc")
    logged = _now(now_utc)
    if settled > logged:
        raise ForwardValidationError("SETTLED_IN_FUTURE")
    rec_sha = _check_sha256(final_receipt_sha256, "final_receipt_sha256")

    entries = load_and_verify(log_path)
    preds = [e for e in entries if e.get("type") == "BOWL_PREDICTION" and e.get("game_id") == game_id and e.get("family") == family]
    if len(preds) != 1:
        raise ForwardValidationError(f"PREDICTION_NOT_FOUND:{game_id}:{family}")
    ko = _parse_utc(preds[0]["kickoff_utc"], "kickoff_utc")
    if settled <= ko and outcome != "VOID":
        raise ForwardValidationError("SETTLED_BEFORE_KICKOFF")
    for e in entries:
        if e.get("type") == "BOWL_OUTCOME" and e.get("game_id") == game_id and e.get("family") == family:
            raise ForwardValidationError(f"DUPLICATE_OUTCOME:{game_id}:{family}")

    payload = {
        "type": "BOWL_OUTCOME",
        "game_id": game_id,
        "family": family,
        "outcome": outcome,
        "settled_utc": settled.isoformat(),
        "logged_utc": logged.isoformat(),
        "final_receipt_sha256": rec_sha,
        "second_source_confirmed": True,
        "settlement_method": "SCORES" if _final is not None else "MANUAL",
    }
    if _final is not None:
        payload["final"] = _final
    return _append(log_path, payload)


def _nonneg_int(v, label: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ForwardValidationError(f"SCORE_INVALID:{label}")
    return v


def _normalise_final(final: dict) -> dict:
    if not isinstance(final, dict):
        raise ForwardValidationError("FINAL_REQUIRED")
    status = str(final.get("status", "")).strip().upper()
    if status in VOID_STATUSES:
        return {"status": "CANCELED"}
    if status != "FINAL":
        raise ForwardValidationError(f"NOT_FINAL:{status or 'MISSING'}")
    out = {
        "status": "FINAL",
        "home_points": _nonneg_int(final.get("home_points"), "home_points"),
        "away_points": _nonneg_int(final.get("away_points"), "away_points"),
    }
    for k in ("home_line_scores", "away_line_scores"):
        ls = final.get(k)
        if ls is None:
            continue
        if not isinstance(ls, list) or len(ls) < 4:
            raise ForwardValidationError(f"LINESCORE_INVALID:{k}")
        out[k] = [_nonneg_int(x, k) for x in ls]
        if sum(out[k]) != out[k.replace("line_scores", "points")]:
            raise ForwardValidationError(f"LINESCORE_POINTS_MISMATCH:{k}")
    return out


def _grade(selected_minus_other: float) -> str:
    return "W" if selected_minus_other > 0 else ("P" if selected_minus_other == 0 else "L")


def settle_outcome(pred: dict, final: dict) -> str:
    """Grade one logged prediction from a final score dict.

    ``final``: {"status": "FINAL"|"CANCELED", "home_points", "away_points",
    "home_line_scores", "away_line_scores"}; line scores are per period, OT periods after Q4.
    Full-game markets include OT (CFB finals cannot tie, so a tied ML final fails closed);
    BOWL_1H uses Q1+Q2 only. Cancelled games are VOID. Anything not final raises NOT_FINAL.
    """
    f = _normalise_final(final)
    if f["status"] == "CANCELED":
        return "VOID"
    fam, side, line = pred["family"], pred.get("side"), pred.get("line")
    if side not in SIDES_BY_FAMILY.get(fam, ()):
        raise ForwardValidationError(f"SIDE_INVALID:{fam}:{side}")
    if fam == "BOWL_1H":
        if "home_line_scores" not in f or "away_line_scores" not in f:
            raise ForwardValidationError("LINESCORES_REQUIRED_FOR_1H")
        h, a = sum(f["home_line_scores"][:2]), sum(f["away_line_scores"][:2])
    else:
        h, a = f["home_points"], f["away_points"]
    if side in ("OVER", "UNDER"):
        diff = (h + a) - line
        return _grade(diff if side == "OVER" else -diff)
    sel, oth = (h, a) if side == "HOME" else (a, h)
    if fam == "BOWL_ML":
        if h == a:
            raise ForwardValidationError("FINAL_TIE_INVALID_FOR_ML")
        return _grade(sel - oth)
    return _grade(sel - oth + line)


def record_settlement(
    log_path: Path,
    *,
    game_id: str,
    family: str,
    final: dict,
    settled_utc: str,
    final_receipt_sha256: str,
    second_source_confirmed: bool,
    now_utc: str | None = None,
) -> dict:
    """Derive the outcome from final scores with ``settle_outcome`` and append it with the scores."""
    gid = _norm_id(game_id, "GAME_ID")
    preds = [e for e in load_and_verify(log_path)
             if e.get("type") == "BOWL_PREDICTION" and e.get("game_id") == gid and e.get("family") == family]
    if len(preds) != 1:
        raise ForwardValidationError(f"PREDICTION_NOT_FOUND:{gid}:{family}")
    outcome = settle_outcome(preds[0], final)
    return record_outcome(
        log_path,
        game_id=gid,
        family=family,
        outcome=outcome,
        settled_utc=settled_utc,
        final_receipt_sha256=final_receipt_sha256,
        second_source_confirmed=second_source_confirmed,
        now_utc=now_utc,
        _final=_normalise_final(final),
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
        voids = sum(1 for _, o in rows if o["outcome"] == "VOID")
        n = len(decided)
        if n == 0:
            families_out[fam] = {"n_decided": 0, "n_pushes": pushes, "n_void": voids, "status": "UNDERPOWERED_HOLD"}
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
        ece = _ece_10bin([(p["p_model"], y) for (p, _), y in zip(decided, ys)])
        delta_brier = round(sum(diffs) / n, 6)
        kill_flags = []
        if delta_brier > 0:
            kill_flags.append("DELTA_BRIER_POSITIVE")
        if ece > KILL_ECE:
            kill_flags.append("ECE_ABOVE_0.06")
        if n < min_n:
            status = "UNDERPOWERED_HOLD"
        elif kill_flags:
            status = "KILL_GATE"
        else:
            status = "EVALUATED_REQUIRES_INDEPENDENT_REVIEW"
        families_out[fam] = {
            "n_decided": n,
            "n_pushes": pushes,
            "n_void": voids,
            "wins": wins,
            "hit_rate": round(wins / n, 6),
            "hit_rate_wilson95": _wilson_ci95(wins, n),
            "brier_model": round(sum(brier_m) / n, 6),
            "brier_market_novig": round(sum(brier_k) / n, 6),
            "delta_brier": delta_brier,
            "logloss_model": round(sum(ll_m) / n, 6),
            "logloss_market_novig": round(sum(ll_k) / n, 6),
            "delta_logloss": round((sum(ll_m) - sum(ll_k)) / n, 6),
            "ece_10bin": ece,
            "kill_gate_flags": kill_flags,
            "p_value_raw": pval,
            "status": status,
        }

    # Fixed family set: a primary family with no graded rows enters Holm with p = 1.0, so m is
    # always 4 and cannot shrink to whichever families happen to have data.
    holm = holm_bonferroni({fam: raw_pvals.get(fam, 1.0) for fam in PRIMARY_FAMILIES})
    for fam, p_adj in holm.items():
        if fam in families_out:
            families_out[fam]["p_value_holm"] = p_adj
    for fam in SHADOW_FAMILIES:
        if fam in families_out:
            families_out[fam]["holm_note"] = "SHADOW_NOT_IN_HOLM_FAMILY_SET"

    return {**STATUS_STAMP, "min_n_required": min_n, "families": families_out}
