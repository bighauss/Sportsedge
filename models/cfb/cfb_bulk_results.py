"""Normalize reviewed CFBD season archives into the private training loader."""
from collections import Counter
from hashlib import sha256

from models.cfb.cfb_pregame_assembler import event_id, team_id
from sportsedge.control_center import _utc
from sportsedge.control_center_pipeline import _json, _pack

_MAX_SOURCE = 32 * 1024 * 1024
_KEYS = {"schema","season","provider","games_sha256","teams_sha256",
         "games_observed_utc","teams_observed_utc","source_review"}


def _hash(raw):
    return sha256(raw).hexdigest()


def _id(value):
    return type(value) is int and 0 < value < 10**12


def _school(value):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=140


def _read_source(data,digest):
    if not isinstance(data,bytes) or not 0 < len(data) <= _MAX_SOURCE or _hash(data)!=digest:
        raise ValueError("CFBD_SOURCE_BYTES_MISMATCH")
    rows = _json(data)
    if not isinstance(rows,list) or not rows:
        raise ValueError("CFBD_SOURCE_SHAPE_INVALID")
    return rows


def _teams(rows):
    found = {}
    for r in rows:
        if not isinstance(r,dict) or not _id(r.get("id")) or not _school(r.get("school")) or r["id"] in found:
            raise ValueError("CFBD_TEAM_CROSSWALK_INVALID_OR_DUPLICATE")
        found[r["id"]] = r["school"].strip()
    names = Counter(n.casefold() for n in found.values())
    return {i:name for i,name in found.items() if names[name.casefold()]==1}


def _shape_key(r):
    if not isinstance(r,dict) or not all(_id(r.get(k)) for k in ("homeId","awayId")):
        return None
    try:
        return (*sorted((r["homeId"],r["awayId"])),_utc(r["startDate"]))
    except (KeyError,TypeError,ValueError):
        return None


def _game(r, season, teams, obs, id_counts, shape_counts):
    if not isinstance(r,dict) or not _id(r.get("id")):
        return None,"INVALID_GAME_ID"
    if id_counts[r["id"]] > 1:
        return None,"DUPLICATE_GAME_ID"
    if type(r.get("season")) is not int or r["season"]!=season:
        return None,"WRONG_SEASON"
    if (r.get("homeClassification"),r.get("awayClassification")) != ("fbs","fbs"):
        return None,"OUTSIDE_FBS_VS_FBS"
    for s in ("home","away"):
        i,n = r.get(s+"Id"),r.get(s+"Team")
        if not _id(i) or not _school(n) or teams.get(i)!=n.strip():
            return None,"TEAM_ID_OR_NAME_MISMATCH"
    if r["homeId"]==r["awayId"]:
        return None,"IDENTICAL_HOME_AWAY"
    if type(r.get("neutralSite")) is not bool:
        return None,"VENUE_FLAG_UNVERIFIED"
    if r.get("startTimeTBD") is not False:
        return None,"KICKOFF_UNVERIFIED"
    key = _shape_key(r)
    if key is None:
        return None,"KICKOFF_UNVERIFIED"
    if shape_counts[key]>1:
        return None,"AMBIGUOUS_MATCHUP_AT_KICKOFF"
    kickoff = key[-1]
    if r.get("completed") is not True:
        return None,"NOT_FINAL"
    if kickoff >= obs:
        return None,"NOT_POSTGAME_OBSERVATION"
    h,a = r.get("homePoints"),r.get("awayPoints")
    if type(h) is not int or type(a) is not int or not (0<=h<=140 and 0<=a<=140 and h!=a):
        return None,"INVALID_MODERN_FINAL"
    for side,score in (("home",h),("away",a)):
        periods = r.get(side+"LineScores")
        if periods is not None and (not isinstance(periods,list) or not periods or
                any(type(n) is not int or n<0 for n in periods) or sum(periods)!=score):
            return None,"LINE_SCORE_MISMATCH"
    return {"season":season,"event_id":event_id(season,r["id"]),"kickoff_utc":kickoff,
            "home_id":team_id(r["homeId"]),"away_id":team_id(r["awayId"]),"neutral":r["neutralSite"],
            "home_points":h,"away_points":a,"status":"FINAL"},None


def normalize(review, expected_review_sha256, games_raw, teams_raw):
    """Use a pinned operator review of the exact two source exports, not a key or live request."""
    if not isinstance(review,bytes) or len(review)>65536 or _hash(review)!=expected_review_sha256:
        raise ValueError("CFBD_REVIEW_PIN_MISMATCH")
    spec = _json(review)
    if (not isinstance(spec,dict) or set(spec)!=_KEYS or type(spec["schema"]) is not int or spec["schema"]!=1
            or type(spec["season"]) is not int or not 2000<=spec["season"]<=2100
            or spec["provider"]!="collegefootballdata.com"):
        raise ValueError("CFBD_REVIEW_SCHEMA_INVALID")
    if spec["source_review"]!="REVIEWED_ORIGINAL":
        raise ValueError("CFBD_SOURCE_REVIEW_REQUIRED")
    g_obs,t_obs = _utc(spec["games_observed_utc"]),_utc(spec["teams_observed_utc"])
    games = _read_source(games_raw,spec["games_sha256"])
    teams = _teams(_read_source(teams_raw,spec["teams_sha256"]))
    ids = Counter(r["id"] for r in games if isinstance(r,dict) and _id(r.get("id")))
    shapes = Counter(k for r in games if (k:=_shape_key(r)) is not None)
    withheld, accepted = [],[]
    for index,r in enumerate(games):
        result,reason = _game(r,spec["season"],teams,g_obs,ids,shapes)
        if reason:
            withheld.append({"source_index":index,"reason":reason})
        else:
            accepted.append(result)
    targets, evidence, payloads = [],[],{}
    for r in sorted(accepted,key=lambda g:(g["kickoff_utc"],g["event_id"])):
        raw = _pack(r)
        h = _hash(raw)
        payloads[h] = raw
        targets.append({k:v for k,v in r.items() if k not in {"home_points","away_points","status"}})
        evidence.append({"season":r["season"],"event_id":r["event_id"],"kind":"results",
                         "source":spec["provider"],"authenticity":"REVIEWED_ORIGINAL","identity_verified":True,
                         "sha256":h,"published_utc":None,"observed_utc":max(g_obs,t_obs),
                         "clock_basis":"POSTGAME_OBSERVATION_UPPER_BOUND",
                         "upstream_sha256":spec["games_sha256"],"crosswalk_sha256":spec["teams_sha256"],
                         "review_manifest_sha256":expected_review_sha256})
    return {"status":"CFBD_BULK_RESEARCH_INPUT_ONLY","source_authenticated":False,
            "games_sha256":spec["games_sha256"],"teams_sha256":spec["teams_sha256"],
            "manifest":_pack({"schema":1,"games":targets,"evidence":evidence}),"payloads":payloads,
            "withheld":withheld,"coverage":{"input_rows":len(games),"accepted_rows":len(targets),
            "held_rows":len(withheld),"reasons":dict(Counter(r["reason"] for r in withheld))}}
