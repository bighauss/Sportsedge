"""Pinned, point-in-time CFB result warehouse and existing ratings-engine adapter."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path

from models.cfb.cfb_evidence_registry import _disposition, _game_key, _token
from sportsedge.control_center import _utc
from sportsedge.control_center_pipeline import _json, _pack


def _bind(game, record, artifacts):
    key = record["sha256"]
    raw = artifacts.get(key)
    if not isinstance(raw,bytes) or len(raw) > 65536 or sha256(raw).hexdigest()!=key:
        return None,"RESULT_BYTES_MISSING_OR_CHANGED"
    try:
        payload = _json(raw)
        if (not isinstance(payload,dict) or set(payload)!={
            "season","event_id","home_id","away_id","kickoff_utc","neutral",
            "home_points","away_points","status"
        } or _game_key(payload)!=_game_key(game) or
                _utc(payload["kickoff_utc"])!=game["kickoff_utc"] or
                any(payload[k]!=game[k] for k in ("home_id","away_id")) or
                payload["neutral"] is not game["neutral"]):
            return None,"RESULT_EVENT_OR_TEAM_BINDING_MISMATCH"
        h,a = payload["home_points"],payload["away_points"]
        if payload["status"]!="FINAL" or type(h) is not int or type(a) is not int or not (
                0<=h<=140 and 0<=a<=140 and h!=a):
            return None,"RESULT_NOT_VALID_MODERN_FINAL"
        return {**game,"home_points":h,"away_points":a,"available_utc":_utc(record["observed_utc"]),
                "result_sha256":key},None
    except (KeyError,ValueError,TypeError,RecursionError):
        return None,"RESULT_PAYLOAD_INVALID"


def snapshot(raw_manifest, expected_sha256, artifacts, *, as_of, exclude=()):
    """Filter result availability for one UTC fit time; ignore DK and future holdouts."""
    if not isinstance(raw_manifest,bytes) or len(raw_manifest)>64*1024*1024 or (
            sha256(raw_manifest).hexdigest()!=expected_sha256):
        raise ValueError("TRAINING_MANIFEST_PIN_MISMATCH")
    horizon = _utc(as_of)
    doc = _json(raw_manifest)
    if (not isinstance(doc,dict) or set(doc)!={"schema","games","evidence"}
            or type(doc["schema"]) is not int or doc["schema"]!=1
            or not isinstance(doc["games"],list) or not isinstance(doc["evidence"],list)
            or not isinstance(artifacts,dict)):
        raise ValueError("TRAINING_MANIFEST_INVALID")
    games = {}
    for game in doc["games"]:
        key = _game_key(game) if isinstance(game,dict) else None
        if (key is None or key in games or set(game)!={
                "season","event_id","home_id","away_id","kickoff_utc","neutral"}
                or not all(_token(game[k]) for k in ("home_id","away_id"))
                or game["home_id"]==game["away_id"] or type(game["neutral"]) is not bool):
            raise ValueError("TRAINING_EVENT_MANIFEST_INVALID")
        games[key] = {**game,"kickoff_utc":_utc(game["kickoff_utc"])}
    evidence = defaultdict(list)
    unbound = 0
    for r in doc["evidence"]:
        if not isinstance(r,dict) or r.get("kind")!="results":
            continue
        key = _game_key(r)
        if key not in games:
            unbound += 1
        else:
            evidence[key].append(r)
    exclusions = set(exclude)
    if not exclusions.issubset(games):
        raise ValueError("TRAINING_HOLDOUT_NOT_IN_MANIFEST")
    held, rows = Counter(), []
    for key,g in sorted(games.items()):
        hits = evidence[key]
        if key in exclusions:
            held["HELD_OUT_EVENT"] += 1
            continue
        reason = _disposition("results",hits,g)
        if reason!="ELIGIBLE":
            held[reason] += 1
            continue
        r = hits[0]
        # A final arriving at or after the fit cutoff is unavailable, even
        # when its game finished earlier and the data is now in the archive.
        if _utc(r["observed_utc"]) >= horizon or g["kickoff_utc"] >= horizon:
            held["RESULT_NOT_AVAILABLE_BEFORE_FIT"] += 1
            continue
        row,reason = _bind(g,r,artifacts)
        if reason:
            held[reason] += 1
        else:
            rows.append(row)
    rows.sort(key=lambda r:(r["kickoff_utc"],r["season"],r["event_id"]))
    provenance = {"manifest_sha256":expected_sha256,"as_of_utc":horizon,
                  "excluded":[list(k) for k in sorted(exclusions)],"rows":rows}
    return {**provenance,"snapshot_sha256":sha256(_pack(provenance)).hexdigest(),
            "status":"PINNED_RESEARCH_INPUT_ONLY","source_authenticated":False,
            "coverage":{"game_denominator":len(games),"admitted":len(rows),
                        "held":dict(sorted(held.items())),"unbound_results":unbound}}


def fit_ratings(raw_manifest, expected_sha256, artifacts, *, as_of, exclude=(), min_games=50):
    """Run existing opponent-adjusted ridge on revalidated results; no market data or priors."""
    if type(min_games) is not int or min_games < 1:
        raise ValueError("INVALID_MINIMUM_TRAINING_GAMES")
    s = snapshot(raw_manifest,expected_sha256,artifacts,as_of=as_of,exclude=exclude)
    summary = {"snapshot_sha256":s["snapshot_sha256"],"as_of_utc":s["as_of_utc"],
               "coverage":s["coverage"],"fitted_games":0,"source_authenticated":False,"official_counted":0,
               "min_games":min_games}
    if len(s["rows"])<min_games:
        return {**summary,"status":"HELD_INSUFFICIENT_GAMES","ratings":{}}
    from engine import sportsedge_ratings_v0_2 as legacy
    rows = [{"date":date.fromisoformat(g["kickoff_utc"][:10]),"home":g["home_id"],"away":g["away_id"],
             "hp":g["home_points"],"ap":g["away_points"],"neutral":g["neutral"],"poss":None} for g in s["rows"]]
    ratings = legacy.fit("CFB",rows,{},date.fromisoformat(s["as_of_utc"][:10]))
    ratings = {t:{"off":float(v["off"]),"dfn":float(v["dfn"]),"pace":float(v["pace"]),"gp":v["gp"]}
               for t,v in ratings.items()}
    return {**summary,"status":"FIT_RESEARCH_ONLY","fitted_games":len(rows),"ratings":ratings,
            "ratings_engine_sha256":sha256(Path(legacy.__file__).read_bytes()).hexdigest()}
