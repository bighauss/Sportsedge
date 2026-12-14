"""Metadata-only CFB historical evidence census. Never scores or promotes a model."""
from collections import Counter, defaultdict
import re

from models.cfb.cfb_matched_validation import FROZEN_SHA
from sportsedge.control_center import _utc

DATASETS = {
    "results":"Result-based training (no DK)",
    "metrics":"Pregame feature development (no DK)",
    "forecast":"Frozen score accuracy with a final (no DK)",
    "dk_quotes":"Pricing with verified matching forecast and final",
    "player_drives":"Player and drive simulation development (no DK)",
    "injuries":"Availability effects (no DK)",
    "weather":"Weather effects (no DK)",
}
_REPOST_ONLY = {"RENDERED_ONLY","UNREVIEWED","UNAVAILABLE","DERIVED_UNVERIFIED"}
_POSTGAME = {"results","player_drives"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _digest(value):
    return isinstance(value,str) and _DIGEST.fullmatch(value) is not None


def _token(value):
    return isinstance(value,str) and 0<len(value)<=160 and value == value.strip()


def _game_key(record):
    season,event = record.get("season"),record.get("event_id")
    return (season,event) if type(season) is int and 1869<=season<=2100 and _token(event) else None


def _disposition(kind, rows, game):
    if not rows:
        return "MISSING"
    if len(rows) != 1:
        return "AMBIGUOUS_EVIDENCE"
    r = rows[0]
    state = r.get("authenticity")
    if state != "REVIEWED_ORIGINAL":
        return state if isinstance(state,str) and state in _REPOST_ONLY else "AUTHENTICITY_UNDECLARED"
    if not _digest(r.get("sha256")) or not _token(r.get("source")):
        return "MISSING_ORIGINAL_PIN"
    if r.get("identity_verified") is not True:
        return "EVENT_IDENTITY_UNVERIFIED"
    try:
        observed = _utc(r["observed_utc"])
        if kind in _POSTGAME and r.get("published_utc") is None:
            if r.get("clock_basis") != "POSTGAME_OBSERVATION_UPPER_BOUND":
                return "TIMESTAMP_NOT_VERIFIED"
            published = observed  # conservative availability bound, not claimed publication
        else:
            published = _utc(r["published_utc"])
    except (ValueError,KeyError,TypeError):
        return "TIMESTAMP_NOT_VERIFIED"
    if published > observed:
        return "CLOCK_ORDER_INVALID"
    kickoff = game["kickoff_utc"]
    if kind in _POSTGAME and published <= kickoff:
        return "NOT_POSTGAME"
    if kind not in _POSTGAME:
        if game["freeze_utc"] is None:
            return "FREEZE_NOT_VERIFIED"
        if observed > game["freeze_utc"]:
            return "POST_FREEZE"
    if kind == "forecast" and not _digest(r.get("model_sha256")):
        return "FORECAST_MODEL_PIN_REQUIRED"
    if kind == "dk_quotes" and (r.get("source") not in ("DK","DraftKings")
                                or r.get("exact_pairs_verified") is not True):
        return "DK_OR_EXACT_PAIRS_UNVERIFIED"
    return "ELIGIBLE"


def _purpose(states, rows):
    good = lambda *kinds: all(states[k]=="ELIGIBLE" for k in kinds)
    have_dk = good("results","forecast","dk_quotes")
    return {
        "results_training":good("results"),"feature_development":good("metrics"),
        "feature_validation":good("results","metrics"),"score_accuracy":good("results","forecast"),
        "market_accuracy":have_dk,
        "full_board_benchmark":have_dk and rows["dk_quotes"][0].get("complete") is True
            and rows["forecast"][0]["model_sha256"]==FROZEN_SHA,
        "simulation_development":good("player_drives"),"injury_study":good("results","injuries"),
        "weather_study":good("results","weather"),
    }


def census(games, evidence, *, complete_seasons=()):
    """Count coverage within the reviewed game universe, not inferred league totals.

    Each input evidence row represents the operator-selected version of a
    dataset for one game. Two selections for the same slot are ambiguous.
    REVIEWED_ORIGINAL is a review declaration, not cryptographic authentication.
    """
    known, bucket = {},defaultdict(lambda:defaultdict(list))
    unbound = 0
    for game in games:
        key = _game_key(game)
        if not key or key in known:
            raise ValueError("INVALID_OR_DUPLICATE_EVENT")
        start = _utc(game["kickoff_utc"])
        freeze = _utc(game["freeze_utc"]) if game.get("freeze_utc") is not None else None
        if freeze is not None and freeze >= start:
            raise ValueError("FREEZE_NOT_BEFORE_KICKOFF")
        known[key] = {"kickoff_utc":start,"freeze_utc":freeze}
    for row in evidence:
        if not isinstance(row,dict):
            unbound += 1
            continue
        key,kind = _game_key(row),row.get("kind")
        if key not in known or not isinstance(kind,str) or kind not in DATASETS:
            unbound += 1
            continue
        bucket[key][kind].append(row)
    seasons = {}
    for key,game in known.items():
        year,_event = key
        s = seasons.setdefault(year,{"known_games":0,"seasonwide_coverage_known":year in complete_seasons,
                                     "datasets":{},"purposes":{}})
        s["known_games"] += 1
        rows = bucket[key]
        states = {}
        for kind in DATASETS:
            found = rows.get(kind,[])
            state = states[kind] = _disposition(kind,found,game)
            d = s["datasets"].setdefault(kind,{"eligible":0,"missing":0,"held":0,"held_reasons":Counter(),
                                               "authenticity_counts":Counter()})
            for item in found:
                label = item.get("authenticity")
                allowed = isinstance(label,str) and label in _REPOST_ONLY|{"REVIEWED_ORIGINAL"}
                d["authenticity_counts"][label if allowed else "AUTHENTICITY_UNDECLARED"] += 1
            if state in ("MISSING","ELIGIBLE"):
                d[state.lower()] += 1
            else:
                d["held"] += 1
                d["held_reasons"][state] += 1
        for purpose,eligible in _purpose(states,rows).items():
            d = s["purposes"].setdefault(purpose,{"eligible":0,"not_eligible":0})
            d["eligible" if eligible else "not_eligible"] += 1
    return {"status":"HISTORICAL_EVIDENCE_CENSUS_ONLY","seasons":dict(sorted(seasons.items())),
            "unbound_records":unbound,"provider_authentication_performed":False,"official_counted":0}
