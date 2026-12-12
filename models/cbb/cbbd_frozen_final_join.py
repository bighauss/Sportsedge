"""CBB PRIVATE offline join: original frozen board + first-local-observation CBBD finals.

Joins only exact CBBD IDs, season and team IDs. ALL duplicates quarantine,
including blocked source rows. Never reconstruct forecasts or source timestamps.
Produces a complete research-only row ledger accepted by the separate
point_in_time_score_walkforward.audit; never odds, units or +EV.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from cbbd_prospective_capture import Hold, _unique_pairs, _bad_constant, utc, decoded, BASE
from torvik_cbbd_pregame_bridge import safe_path, _private_directory, _private_create
from point_in_time_score_walkforward import (
    Blocked, _hash, _parse_prediction, _parse_final
)

BOARD_STATUS = "CBB_POINT_IN_TIME_RESEARCH_ONLY_UNAUTHENTICATED_PAPER_0U"
FINALS_STATUS = "PAPER_0U_SOURCE_NOT_INDEPENDENTLY_ATTESTED"
FINAL_ROW_STATUS = "FINAL_RECEIPT_LOCAL_CAPTURE_UNAUTHENTICATED"
PUBLICATION_BASIS = "UPPER_BOUND_LOCAL_OBSERVATION_NOT_PROVIDER_PUBLICATION"


def _canonical_id(x):
    if not isinstance(x, str) or not x.isascii() or not x.isdecimal() or \
            not x or x[0] == "0" or int(x) <= 0:
        return None
    return x


def _container_checks(board, finals):
    if not isinstance(board, dict) or board.get("status") != BOARD_STATUS or \
       board.get("official") is not False or board.get("stake_u") != 0:
        raise Hold("ORIGINAL_BOARD_UNRECOGNIZED_OR_NON_PAPER")
    br = board.get("results")
    if not isinstance(br, list) or type(board.get("input_rows")) is not int or \
       board["input_rows"] != len(br):
        raise Hold("ORIGINAL_BOARD_ROW_CENSUS_MISMATCH")
    if type(board.get("season")) is not int or not 2000 <= board["season"] <= 2100:
        raise Hold("ORIGINAL_BOARD_SEASON_INVALID")
    freeze = utc(board.get("freeze_utc"), "board.freeze_utc")
    for label in ("schedule", "torvik", "crosswalk", "hca"):
        sources = board.get("source_sha256")
        if not isinstance(sources, dict):
            raise Hold("BOARD_ORIGINAL_SOURCE_DIGESTS_REQUIRED")
        try:
            _hash(sources.get(label), "board." + label)
        except Blocked as exc:
            raise Hold("BOARD_ORIGINAL_SOURCE_DIGEST_INVALID:" + label) from exc
    if type(board.get("projected_rows")) is not int or \
       board["projected_rows"] != sum(
           isinstance(r, dict) and r.get("status") == "PAPER_NON_COUNTED_UNCALIBRATED"
           for r in br):
        raise Hold("BOARD_PROJECTED_ROW_CENSUS_MISMATCH")
    for i, r in enumerate(br):
        if not isinstance(r, dict) or type(r.get("input_index")) is not int or \
           r["input_index"] != i or r.get("official") is not False or r.get("stake_u") != 0:
            raise Hold("BOARD_ROW_INDEX_OR_ADMISSION_INCONSISTENT")
        if r.get("status") not in ("BLOCKED", "PAPER_NON_COUNTED_UNCALIBRATED"):
            raise Hold("BOARD_ROW_STATUS_UNKNOWN")
    if not isinstance(finals, dict) or finals.get("format") != "CBBD_LOCAL_FINAL_RECEIPTS_V1" or \
       finals.get("status") != FINALS_STATUS or \
       finals.get("official") is not False or finals.get("stake_u") != 0:
        raise Hold("ORIGINAL_FINALS_REPORT_UNRECOGNIZED_OR_NON_PAPER")
    fr = finals.get("rows")
    if not isinstance(fr, list) or type(finals.get("row_count")) is not int or \
       finals["row_count"] != len(fr):
        raise Hold("FINALS_ROW_CENSUS_MISMATCH")
    try:
        _hash(finals.get("source_sha256"), "finals.source_sha256")
    except Blocked as exc:
        raise Hold("FINALS_SOURCE_SHA256_INVALID") from exc
    observed = utc(finals.get("local_observed_utc"), "finals.local_observed_utc")
    for i, r in enumerate(fr):
        if not isinstance(r, dict) or type(r.get("input_index")) is not int or \
           r.get("input_index") != i or r.get("official") is not False or r.get("stake_u") != 0:
            raise Hold("FINALS_ROW_INDEX_OR_ADMISSION_INCONSISTENT")
        if r.get("status") not in (FINAL_ROW_STATUS, "NOT_FINAL_OR_FUTURE_EVENT", "BLOCKED"):
            raise Hold("FINALS_ROW_STATUS_UNKNOWN")
    return br, fr, freeze, observed


def _final_verified(row, source_hash, observation):
    """Only self-consistent LOCAL normalized receipt, NOT provider attestation."""
    if row.get("status") != FINAL_ROW_STATUS:
        return None, "FINALS_SOURCE_" + row.get("status", "UNKNOWN")
    f = row.get("final")
    if not isinstance(f, dict):
        return None, "FINAL_RECEIPT_OBJECT_REQUIRED"
    if f.get("sha256") != source_hash:
        return None, "FINAL_SOURCE_DIGEST_MISMATCH"
    if f.get("publication_basis") != PUBLICATION_BASIS or \
       f.get("published_utc") != f.get("captured_utc") or \
       f.get("captured_utc") != observation:
        return None, "FINAL_LOCAL_OBSERVATION_CLOCK_MISMATCH"
    if f.get("game_id") != row.get("game_id"):
        return None, "FINAL_ROW_EVENT_ID_MISMATCH"
    return f, "FINAL_LOCALLY_OBSERVED_UNAUTHENTICATED"


def reconcile(board, finals, second_source=None):
    """Retain exactly one output for every original board input, no cherry-picking.

    second_source: cbb_second_source.espn_events(...) list. When given, a CBBD final is graded only if
    an independent ESPN completed game confirms the same home/away score; otherwise it is held.
    """
    br, fr, freeze, observed = _container_checks(board, finals)
    raw_board_ids = [_canonical_id(x.get("game_id")) for x in br]
    duplicate_board = Counter(x for x in raw_board_ids if x is not None)
    final_rows = defaultdict(list)
    orphan_invalid = 0
    for row in fr:
        ident = _canonical_id(row.get("game_id"))
        if ident is None:
            orphan_invalid += 1
        else:
            final_rows[ident].append(row)
    original_ids = set(x for x in raw_board_ids if x is not None)
    unmatched_final_rows = sum(len(items) for k,items in final_rows.items() if k not in original_ids)
    out, details = [], []
    for idx, orig in enumerate(br):
        gid = raw_board_ids[idx]
        status = "BLOCKED_ORIGINAL_ROW"
        reason = orig.get("reason", "ORIGINAL_BOARD_BLOCKED")
        final = None
        confirmation = None
        if gid is None:
            status, reason = "INVALID_BOARD_EVENT_ID", "ORIGINAL_GAME_ID_MISSING_OR_NONCANONICAL"
        elif duplicate_board[gid] > 1:
            status, reason = "DUPLICATE_ORIGINAL_BOARD_ALL_COPIES", "DUPLICATE_GAME_ID"
        elif orig.get("status") == "PAPER_NON_COUNTED_UNCALIBRATED":
            # Verify arithmetic and chronology using the SAME guard as evaluator.
            try:
                p = _parse_prediction(orig)
                if p["season"] != board["season"] or p["freeze"] != freeze:
                    raise Blocked("BOARD_SEASON_OR_FREEZE_INCONSISTENT")
            except (Blocked, TypeError, ValueError, KeyError, AttributeError) as exc:
                status, reason = "INVALID_ORIGINAL_PREDICTION", str(exc)
            else:
                matched = final_rows.get(gid, ())
                if not matched:
                    status, reason = "MISSING_FINAL_RECEIPT", "PENDING_SOURCE_EVIDENCE"
                elif len(matched) > 1:
                    status, reason = "DUPLICATE_FINAL_RECEIPT_ALL_COPIES", "NON_UNIQUE_PROVIDER_EVENT"
                else:
                    f, verification = _final_verified(
                        matched[0], finals["source_sha256"], finals["local_observed_utc"]
                    )
                    if f is None:
                        status, reason = "UNAVAILABLE_OR_INVALID_FINAL", verification
                    else:
                        try:
                            _parse_final(f, p)
                            if not (p["freeze"] < p["tip"] < observed):
                                raise Blocked("FINAL_ORIGINAL_FORECAST_CLOCK_CONFLICT")
                        except (Blocked, ValueError, KeyError, TypeError) as exc:
                            status, reason = "FINAL_IDENTITY_OR_CLOCK_BLOCKED", str(exc)
                        else:
                            if second_source is not None:
                                import cbb_second_source as SS
                                confirmation = list(SS.confirm(f["home_score"], f["away_score"], p["tip"], second_source))
                            if confirmation and confirmation[0] != "SECOND_SOURCE_AGREES":
                                status, reason = "SECOND_SOURCE_HOLD", confirmation[0]
                            else:
                                final = f
                                status, reason = "MATCHED_EXACT_PRIVATE_RESEARCH", "LOCAL_CLOCK_NOT_PROVIDER_ATTESTED"
        # No synthetic market quote is inserted, even for scored rows.
        out.append({"prediction": orig, "final": final, "quote": None})
        details.append({"input_index": idx, "game_id": gid, "join_status": status, "reason": reason,
                        "second_source": confirmation})
    summary = {
        "status": "CBB_STRICT_FINAL_JOIN_PAPER_0U_UNAUTHENTICATED",
        "official": False, "stake_u": 0,
        "original_board_input_rows": len(br),
        "ledger_rows": len(out),
        "original_board_projected_rows": board["projected_rows"],
        "matched_rows": sum(x["join_status"] == "MATCHED_EXACT_PRIVATE_RESEARCH" for x in details),
        "join_status_counts": dict(sorted(Counter(x["join_status"] for x in details).items())),
        "unmatched_final_source_rows": unmatched_final_rows,
        "unidentified_final_source_rows": orphan_invalid,
        "final_source_rows": len(fr),
        "rows": details,
        "second_source": "ESPN_SCOREBOARD" if second_source is not None else "NONE_SINGLE_SOURCE",
        "warnings": ([] if second_source is not None else ["FINALS_SINGLE_SOURCE_NOT_CROSS_CHECKED"]) + [
            "THIS_LEDGER_IS_SCORES_ONLY_NOT_AN_ODDS_OR_EV_LEDGER",
            "ORIGINAL_PROVIDER_BYTES_AND_EXTERNAL_PUBLISH_TIMES_NOT_INDEPENDENTLY_ATTESTED",
            "FINAL_PUBLICATION_IS_CONSERVATIVE_LOCAL_OBSERVATION_ONLY",
            "BLOCKED_AND_MISSING_SOURCE_ROWS_RETAINED; NO_AUTOMATIC_PROMOTION",
            "QUOTE_ALWAYS_NULL_UNTIL_SEPARATELY_AUTHENTICATED_SOURCE_JOIN",
        ],
    }
    return out, summary


def _load(path):
    raw = safe_path(path).read_bytes()
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs,
                         parse_constant=_bad_constant)
    except (UnicodeError, ValueError) as exc:
        raise Hold("INVALID_OR_DUPLICATE_JSON_SOURCE") from exc
    return obj, hashlib.sha256(raw).hexdigest()


def verify_provider_originals(finals, provider_raw, provider_manifest):
    """Verify normalized finals against original provider response BYTES.

    This establishes local byte-to-derived-row agreement only. The provider
    identity and first-publication time still need independent attestation.
    """
    if not isinstance(finals, dict):
        raise Hold("CBBD_DERIVED_FINAL_REPORT_INVALID")
    raw = safe_path(provider_raw).read_bytes()
    man, _ = _load(provider_manifest)
    if not isinstance(man, dict) or man.get("format") != "CBBD_GAMES_CAPTURE_V1" or \
       man.get("provider") != "collegebasketballdata" or \
       man.get("documented_endpoint") != BASE or \
       man.get("credential_persisted") is not False:
        raise Hold("CBBD_PROVIDER_MANIFEST_INVALID")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != man.get("source_sha256") or \
       len(raw) != man.get("source_bytes") or \
       digest != finals.get("source_sha256"):
        raise Hold("CBBD_ORIGINAL_BYTE_HASH_MISMATCH")
    provider_rows = decoded(raw)
    if len(provider_rows) != man.get("returned_rows") or \
       len(provider_rows) != finals.get("row_count") or \
       not isinstance(finals.get("rows"), list) or \
       len(provider_rows) != len(finals["rows"]):
        raise Hold("CBBD_ORIGINAL_ROW_CENSUS_MISMATCH")
    observed = man.get("local_observed_utc")
    if observed != finals.get("local_observed_utc"):
        raise Hold("CBBD_FIRST_LOCAL_OBSERVATION_MISMATCH")
    observed_dt = utc(observed, "provider.observed")
    duplicates = Counter(
        r.get("id") for r in provider_rows
        if isinstance(r, dict) and type(r.get("id")) is int and r["id"] > 0
    )
    for i, (raw_game, normalized) in enumerate(zip(provider_rows, finals["rows"])):
        if not isinstance(normalized, dict):
            raise Hold("CBBD_DERIVED_FINAL_ROW_NOT_OBJECT")
        if not isinstance(raw_game, dict):
            if normalized.get("status") == FINAL_ROW_STATUS:
                raise Hold("CBBD_NON_OBJECT_SOURCE_CANNOT_BE_FINAL")
            continue
        event_id = raw_game.get("id")
        if type(event_id) is int and event_id > 0 and \
           normalized.get("game_id") != str(event_id):
            raise Hold("CBBD_SOURCE_GAME_ID_CHANGED")
        season = raw_game.get("season")
        hid, aid = raw_game.get("homeTeamId"), raw_game.get("awayTeamId")
        home_score, away_score = raw_game.get("homePoints"), raw_game.get("awayPoints")
        try:
            tip = utc(raw_game.get("startDate"), "provider.startDate")
        except Hold:
            tip = None
        eligible = (
            type(event_id) is int and event_id > 0 and
            type(season) is int and season == man.get("season") and
            type(hid) is int and hid > 0 and type(aid) is int and aid > 0 and hid != aid and
            tip is not None and tip < observed_dt and
            raw_game.get("startTimeTbd") is False and
            raw_game.get("status") == "final" and
            type(home_score) is int and 0 <= home_score <= 250 and
            type(away_score) is int and 0 <= away_score <= 250 and
            home_score != away_score
        )
        if normalized.get("status") == FINAL_ROW_STATUS:
            if not eligible or duplicates[event_id] > 1:
                raise Hold("DERIVED_FINAL_NOT_SUPPORTED_BY_ORIGINAL_BYTES")
            f = normalized.get("final")
            if not isinstance(f, dict) or (
                f.get("game_id") != str(event_id) or
                f.get("season") != season or
                f.get("home_team_id") != str(hid) or
                f.get("away_team_id") != str(aid) or
                f.get("home_score") != home_score or
                f.get("away_score") != away_score or
                f.get("status") != "FINAL" or
                f.get("period") != "FG_INCL_OT"
            ):
                raise Hold("DERIVED_FINAL_SCORE_OR_ID_CHANGED_FROM_SOURCE")
        elif eligible and duplicates[event_id] == 1:
            raise Hold("ORIGINAL_VALID_FINAL_SUPPRESSED_IN_DERIVED_REPORT")
    return digest


def run(board_path, final_path, *, provider_raw, provider_manifest, ledger_path, audit_path, espn_scoreboards=()):
    if provider_raw is None or provider_manifest is None:
        raise Hold("ORIGINAL_CBBD_RAW_AND_MANIFEST_REQUIRED")
    src_paths = [safe_path(board_path), safe_path(final_path),
                 safe_path(provider_raw), safe_path(provider_manifest)]
    out_paths = [safe_path(ledger_path), safe_path(audit_path)]
    if len(set(src_paths + out_paths)) != 6:
        raise Hold("SOURCE_OR_OUTPUT_PATH_COLLISION")
    if any(x.exists() for x in out_paths):
        raise FileExistsError("CREATE_ONLY_OUTPUT_EXISTS")
    # Shared private directory; one finished pair or neither output. No writes
    # to historical board, original finals, or captured provider response.
    if out_paths[0].parent != out_paths[1].parent:
        raise Hold("OUTPUTS_MUST_SHARE_PRIVATE_DIRECTORY")
    _private_directory(out_paths[0].parent)
    b, bsha = _load(src_paths[0])
    f, fsha = _load(src_paths[1])
    original_provider_sha = verify_provider_originals(f, src_paths[2], src_paths[3])
    second, espn_shas = None, []
    if espn_scoreboards:
        import cbb_second_source as SS
        raws = [safe_path(x).read_bytes() for x in espn_scoreboards]
        second, espn_shas = SS.espn_events(raws), [hashlib.sha256(r).hexdigest() for r in raws]
    ledger, report = reconcile(b, f, second_source=second)
    report["espn_scoreboard_file_sha256"] = espn_shas
    report["original_frozen_board_file_sha256"] = bsha
    report["original_final_receipt_file_sha256"] = fsha
    report["original_provider_raw_file_sha256"] = original_provider_sha
    ledger_bytes = (json.dumps(ledger, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    report["ledger_sha256"] = hashlib.sha256(ledger_bytes).hexdigest()
    report_bytes = (json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    _private_create(out_paths[0], ledger_bytes)
    try:
        _private_create(out_paths[1], report_bytes)
    except BaseException:
        out_paths[0].unlink(missing_ok=True)
        raise
    return {"status": report["status"], "ledger_path": str(out_paths[0]),
            "audit_path": str(out_paths[1]), "matched_rows": report["matched_rows"],
            "total_rows": report["ledger_rows"], "approved_stake_u": 0}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frozen-board", required=True)
    p.add_argument("--finals", required=True)
    p.add_argument("--provider-raw", required=True)
    p.add_argument("--provider-manifest", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--audit", required=True)
    p.add_argument("--espn-scoreboard", action="append", default=[],
                   help="original ESPN scoreboard JSON bytes for the graded dates (second-source confirmation)")
    args = p.parse_args(argv)
    print(json.dumps(run(args.frozen_board, args.finals,
                         provider_raw=args.provider_raw,
                         provider_manifest=args.provider_manifest,
                         ledger_path=args.ledger, audit_path=args.audit,
                         espn_scoreboards=args.espn_scoreboard),
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
