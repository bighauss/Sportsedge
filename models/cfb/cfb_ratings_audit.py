"""Combine source manifests and audit CFB ratings before any evaluation."""
from collections import Counter, defaultdict
from hashlib import sha256
from datetime import date
import math
from statistics import mean, median

from sportsedge.control_center_pipeline import _json, _pack


def combine(batches):
    """Combine normalized provider batches; never pick a winner for duplicate IDs."""
    events,records,payloads = {},{},{}
    for batch in batches:
        m=_json(batch["manifest"])
        if m.get("schema")!=1:
            raise ValueError("BAD_NORMALIZED_MANIFEST")
        data=batch["payloads"]
        pins=[r["sha256"] for r in m["evidence"]]
        if len(pins)!=len(set(pins)) or set(pins)!=set(data) or any(
                not isinstance(b,bytes) or sha256(b).hexdigest()!=h for h,b in data.items()):
            raise ValueError("PAYLOAD_CENSUS_MISMATCH")
        roster={}
        for g in m["games"]:
            key=g["event_id"]
            if key in events:
                raise ValueError("DUPLICATE_CANONICAL_GAME")
            events[key]=g
            roster[key]=g["season"]
        seen=set()
        for r in m["evidence"]:
            key=r["event_id"]
            if key in seen or key not in roster or r["season"]!=roster[key]:
                raise ValueError("EVIDENCE_GAME_CENSUS_MISMATCH")
            seen.add(key)
            records[key]=r
        if seen!=set(roster):
            raise ValueError("EVIDENCE_GAME_CENSUS_MISMATCH")
        payloads.update(data)
    if not events:
        raise ValueError("NO_NORMALIZED_GAMES")
    return _pack({"schema":1,"games":[events[k] for k in sorted(events)],
                  "evidence":[records[k] for k in sorted(records)]}),payloads


def _shape(values):
    data=sorted(values)
    med=median(data)
    mad=median(abs(v-med) for v in data)
    return {"min":data[0],"p10":data[int(0.1*(len(data)-1))],"median":med,
            "p90":data[int(0.9*(len(data)-1))],"max":data[-1],"mad":mad}


def audit(snapshot,fit,*,min_team_games=8):
    """Game counts, opponent strength, connected components, rating extremes."""
    if type(min_team_games) is not int or min_team_games<1:
        raise ValueError("BAD_MIN_TEAM_GAMES")
    rows=snapshot["rows"]
    if not rows or fit.get("status")!="FIT_RESEARCH_ONLY" or fit.get("snapshot_sha256")!=snapshot["snapshot_sha256"] or (
            fit.get("fitted_games")!=len(rows)):
        raise ValueError("FIT_SNAPSHOT_MISMATCH")
    opp=defaultdict(list)
    by_team=defaultdict(Counter)
    for g in rows:
        h,a=g["home_id"],g["away_id"]
        for side,other in ((h,a),(a,h)):
            opp[side].append(other)
            by_team[side][g["season"]]+=1
    ratings=fit["ratings"]
    if set(ratings)!=set(opp) or any(ratings[t]["gp"]!=len(opp[t]) or not all(
            type(ratings[t][k]) in (int,float) and math.isfinite(ratings[t][k])
            for k in ("off","dfn")) for t in opp):
        raise ValueError("FIT_TEAM_CENSUS_MISMATCH")
    seen,components=set(),[]
    for key in sorted(opp):
        if key in seen:
            continue
        stack=[key]
        size=0
        while stack:
            t=stack.pop()
            if t not in seen:
                seen.add(t)
                size+=1
                stack.extend(opp[t])
        components.append(size)
    net={t:ratings[t]["off"]+ratings[t]["dfn"] for t in opp}
    teams={t:{"games":len(o),"distinct_opponents":len(set(o)),
              "games_by_season":dict(sorted(by_team[t].items())),
              "opponent_mean_net":mean(net[x] for x in o),"offense":ratings[t]["off"],
              "defense":ratings[t]["dfn"],"net":net[t],"flags":[]} for t,o in sorted(opp.items())}
    distributions={k:_shape([v[k] for v in teams.values()]) for k in (
        "opponent_mean_net","offense","defense","net")}
    for v in teams.values():
        if v["games"]<min_team_games:
            v["flags"].append("LOW_GAME_COVERAGE")
        for k,s in distributions.items():
            if s["mad"]>0 and abs(v[k]-s["median"])>3.5*1.4826*s["mad"]:
                v["flags"].append(k.upper()+"_ROBUST_OUTLIER")
    recency=None
    if isinstance(fit.get("as_of_utc"),str):
        from engine.sportsedge_ratings_v0_2 import HALF_LIFE
        day=date.fromisoformat(fit["as_of_utc"][:10])
        by_season=defaultdict(float)
        weights=[]
        for g in rows:
            w=0.5**((day-date.fromisoformat(g["kickoff_utc"][:10])).days/HALF_LIFE)
            weights.append(w)
            by_season[g["season"]]+=w
        recency={"half_life_days":HALF_LIFE,"max_game_weight":max(weights),
                 "total_pre_shrink_weight_by_season":dict(sorted(by_season.items())),
                 "all_games_weight_below_point_one":max(weights)<0.1}
    return {"status":"RETROSPECTIVE_RATINGS_DIAGNOSTIC_ONLY","validation_performed":False,
            "game_counts_by_season":dict(sorted(Counter(g["season"] for g in rows).items())),
            "components":sorted(components,reverse=True),"rated_teams":len(teams),
            "low_coverage_teams":sum(v["games"]<min_team_games for v in teams.values()),
            "distributions":distributions,"fit_recency":recency,"teams":teams}
