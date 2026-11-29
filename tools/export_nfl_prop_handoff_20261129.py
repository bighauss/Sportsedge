"""Pregame research handoff: TD history and observed availability. No models."""
import hashlib, json, os
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import nflreadpy as nfl

OUT=Path("nfl/research/data")
OUT.mkdir(parents=True,exist_ok=True)
NOW=pd.Timestamp.now(tz="UTC")
CUTOFF=pd.Timestamp("2026-11-29T17:59:59Z")
TEAMS=set("ATL MIN NO CIN TEN JAX NYG IND BAL HOU NYJ MIA NE LAC SEA SF WAS ARI LV CLE CAR TB".split())
manifest={"mode":"PAPER / 0u / NON_COUNTED","observed_utc":NOW.isoformat(),"cutoff_utc":CUTOFF.isoformat(),"files":{},"errors":{}}
def frame(obj): return pd.DataFrame(obj.to_dicts())
def require(df, cols):
    missing=set(cols)-set(df.columns)
    if missing: raise ValueError("missing columns "+str(sorted(missing)))
def write(df,name):
    data=df.to_csv(index=False,lineterminator="\n").encode()
    if not len(df) or len(data)>=800000: raise ValueError(f"{name}: {len(df)} rows / {len(data)} bytes")
    (OUT/name).write_bytes(data)
    manifest["files"][name]={"rows":len(df),"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
def td():
    games=frame(nfl.load_schedules([2023,2024,2025,2026]))
    require(games,["game_id","gameday","home_score","away_score"])
    final=games[games.home_score.notna()&games.away_score.notna()&(pd.to_datetime(games.gameday,utc=True)<pd.Timestamp("2026-11-29",tz="UTC"))]
    cols=["player_id","season","week","rushing_tds","receiving_tds"]
    parts=[]
    for year in range(2023,2027):
        d=frame(nfl.load_player_stats(year))
        require(d,cols+["position","game_id"])
        d=d[d.position.isin(["QB","RB","WR","TE"])&d.game_id.isin(final.game_id)&d.player_id.notna()][cols].copy()
        if not len(d): raise ValueError(f"no completed player rows {year}")
        for c in cols[1:]:
            d[c]=pd.to_numeric(d[c],errors="raise").astype("Int64")
        if d[cols[-2:]].isna().any().any(): raise ValueError(f"missing TD observation {year}")
        if (d[cols[-2:]]<0).any().any(): raise ValueError("negative TDs")
        parts.append(d)
    d=pd.concat(parts,ignore_index=True).sort_values(cols[:3])
    if d.duplicated(cols[:3]).any(): raise ValueError("duplicate player season week")
    write(d,"td_compact.csv")
    manifest["td_source"]="nflreadpy.load_player_stats, nflverse stats_player; completed games before Nov 29 only; no fabricated zeros"
def availability():
    if NOW>CUTOFF: raise ValueError("after first kickoff cutoff; no retroactive pregame capture")
    raw=frame(nfl.load_depth_charts(2026))
    require(raw,["team","gsis_id","pos_abb","pos_rank","dt"])
    raw["stamp"]=pd.to_datetime(raw.dt,utc=True,errors="coerce")
    raw=raw[raw.team.isin(TEAMS)&raw.stamp.notna()&(raw.stamp<=NOW)]
    latest=raw.groupby("team").stamp.transform("max")
    depth=raw[raw.stamp.eq(latest)].copy()
    if set(depth.team)!=TEAMS: raise ValueError("missing depth teams: "+str(sorted(TEAMS-set(depth.team))))
    depth=depth.rename(columns={"gsis_id":"player_id"})
    depth=depth[["player_id","team","pos_abb","pos_rank","dt"]].drop_duplicates()
    unknown=int(depth.player_id.isna().sum())
    depth=depth[depth.player_id.notna()]
    injuries=frame(nfl.load_injuries(2026))
    require(injuries,["team","week","gsis_id","report_status","practice_status"])
    inj=injuries[injuries.team.isin(TEAMS)&injuries.week.eq(12)].rename(columns={"gsis_id":"player_id"})
    inj=inj[["player_id","team","report_status","practice_status"]].drop_duplicates()
    missing_teams=sorted(TEAMS-set(inj.team))
    if missing_teams: raise ValueError("missing injury team coverage: "+str(missing_teams))
    null_inj=int(inj.player_id.isna().sum())
    inj=inj[inj.player_id.notna()]
    if inj.duplicated(["player_id","team"]).any(): raise ValueError("conflicting injury observations; do not infer status")
    joined=depth.merge(inj,on=["player_id","team"],how="outer",validate="many_to_one")
    joined=joined[["player_id","team","report_status","practice_status","pos_abb","pos_rank","dt"]].sort_values(["team","player_id","pos_abb"])
    write(joined,"availability_wk12.csv")
    manifest["availability_source"]="nflreadpy.load_depth_charts and load_injuries; source report time unknown, observed-by timestamp only; missing status does not mean healthy"
    manifest["depth_teams"]=sorted(set(depth.team))
    manifest["injury_teams"]=sorted(set(inj.team))
    manifest["null_depth_ids"]=unknown
    manifest["null_injury_ids"]=null_inj
for name,fn in [("td",td),("availability",availability)]:
    try: fn()
    except Exception as e: manifest["errors"][name]=str(e)
(OUT/"nfl_prop_handoff_manifest_20261129.json").write_text(json.dumps(manifest,indent=2)+"\n")
print(json.dumps(manifest,indent=2))
