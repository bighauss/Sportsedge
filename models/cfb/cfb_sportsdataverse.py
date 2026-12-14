"""SportsDataverse ESPN schedules + season affiliation, to private CFB training."""
from collections import Counter
import csv
from hashlib import sha256
import io
import re

from sportsedge.control_center import _utc
from sportsedge.control_center_pipeline import _json, _pack

_GAMES = {"game_id","season","game_date","neutral_site","home_id","away_id","status",
          "home_score","away_score","home_winner","away_winner"}
_GROUPS = {"league","season","team_id","team_id_source","subdivision_id","sources_agree"}
_RECEIPT = {"schema","season","games_sha256","groups_sha256","games_observed_utc",
            "groups_observed_utc","source_review"}
_ID = re.compile(r"[1-9][0-9]{0,11}")
_SCORE = re.compile(r"0|[1-9][0-9]{0,2}")
_MINUTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}Z")


def _hash(raw):
    return sha256(raw).hexdigest()


def _read(raw,digest,fields):
    if not isinstance(raw,bytes) or not 0<len(raw)<=32*1024*1024 or _hash(raw)!=digest:
        raise ValueError("SDV_SOURCE_BYTES_MISMATCH")
    r = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    names = r.fieldnames or []
    if not fields.issubset(names) or len(names)!=len(set(names)):
        raise ValueError("SDV_CSV_HEADER_INVALID")
    rows=list(r)
    if not rows or any(None in a or None in a.values() for a in rows):
        raise ValueError("SDV_CSV_ROWS_INVALID")
    return rows


def _start(stamp):
    if _MINUTE.fullmatch(stamp):
        stamp=stamp[:-1]+":00Z"
    return _utc(stamp)


def _shape(r):
    try:
        return (*sorted((r["home_id"],r["away_id"])),_start(r["game_date"]))
    except ValueError:
        return None


def _row(r,season,fbs,ids,shapes,observed):
    gid,h,a=r["game_id"],r["home_id"],r["away_id"]
    if not _ID.fullmatch(gid):
        return None,"INVALID_GAME_ID"
    if ids[gid]>1:
        return None,"DUPLICATE_GAME"
    if r["season"]!=season:
        return None,"WRONG_SEASON"
    if h==a or h not in fbs or a not in fbs:
        return None,"OUTSIDE_REVIEWED_FBS_PAIR"
    if r["neutral_site"] not in ("true","false"):
        return None,"VENUE_FLAG_UNVERIFIED"
    shape=_shape(r)
    if shape is None:
        return None,"KICKOFF_INVALID"
    if shapes[shape]>1:
        return None,"AMBIGUOUS_MATCHUP_AT_KICKOFF"
    kickoff=shape[-1]
    if r["status"]!="STATUS_FINAL" or not kickoff<observed:
        return None,"NOT_POSTGAME_FINAL"
    if any(not _SCORE.fullmatch(r[k]) for k in ("home_score","away_score")):
        return None,"INVALID_SCORE"
    hs,aws=int(r["home_score"]),int(r["away_score"])
    if hs==aws or max(hs,aws)>140:
        return None,"INVALID_SCORE"
    expected = ("true","false") if hs>aws else ("false","true")
    if (r["home_winner"],r["away_winner"])!=expected:
        return None,"FINAL_WINNER_CONFLICT"
    return {"season":int(season),"event_id":"espn:"+gid,"home_id":"espn:"+h,"away_id":"espn:"+a,
            "neutral":r["neutral_site"]=="true","kickoff_utc":kickoff,"home_points":hs,"away_points":aws,
            "status":"FINAL"},None


def normalize(review, expected_review_sha256, games_raw, groups_raw):
    """Consume publisher-pinned files; attest no contemporaneous pregame vintage."""
    if not isinstance(review,bytes) or len(review)>65536 or _hash(review)!=expected_review_sha256:
        raise ValueError("SDV_REVIEW_PIN_MISMATCH")
    m=_json(review)
    if (not isinstance(m,dict) or set(m)!=_RECEIPT or type(m["schema"]) is not int or m["schema"]!=1
            or type(m["season"]) is not int or not 2000<=m["season"]<=2100
            or m["source_review"]!="REVIEWED_ORIGINAL"):
        raise ValueError("SDV_REVIEW_SCHEMA_INVALID")
    season=str(m["season"])
    games=_read(games_raw,m["games_sha256"],_GAMES)
    groups=_read(groups_raw,m["groups_sha256"],_GROUPS)
    g_obs,t_obs=(_utc(m[k]) for k in ("games_observed_utc","groups_observed_utc"))
    affiliates=[g for g in groups if g["league"]=="cfb" and g["season"]==season and g["team_id_source"]=="espn"
                and _ID.fullmatch(g["team_id"])]
    counts=Counter(g["team_id"] for g in affiliates)
    fbs={g["team_id"] for g in affiliates if counts[g["team_id"]]==1 and g["subdivision_id"]=="cfb:fbs"
         and g["sources_agree"]=="true"}
    ids=Counter(r["game_id"] for r in games)
    shapes=Counter(k for r in games if (k:=_shape(r)) is not None)
    held,parsed=[],[]
    for index,r in enumerate(games):
        item,why = _row(r,season,fbs,ids,shapes,g_obs)
        if why:
            held.append({"source_index":index,"reason":why})
        else:
            parsed.append(item)
    targets,evidence,payloads=[],[],{}
    for f in sorted(parsed,key=lambda r:r["event_id"]):
        data=_pack(f)
        h=_hash(data)
        payloads[h]=data
        targets.append({k:v for k,v in f.items() if k not in ("home_points","away_points","status")})
        evidence.append({"season":f["season"],"event_id":f["event_id"],"kind":"results",
                         "source":"SportsDataverse ESPN schedule and season affiliation",
                         "authenticity":"REVIEWED_ORIGINAL","identity_verified":True,"sha256":h,
                         "published_utc":None,"observed_utc":max(g_obs,t_obs),
                         "clock_basis":"POSTGAME_OBSERVATION_UPPER_BOUND",
                         "upstream_sha256":m["games_sha256"],"crosswalk_sha256":m["groups_sha256"],
                         "review_manifest_sha256":expected_review_sha256})
    return {"manifest":_pack({"schema":1,"games":targets,"evidence":evidence}),"payloads":payloads,
            "withheld":held,"source_authenticated":False,
            "coverage":{"input_rows":len(games),"accepted_rows":len(parsed),"held_rows":len(held),
                        "reasons":dict(Counter(x["reason"] for x in held))}}
