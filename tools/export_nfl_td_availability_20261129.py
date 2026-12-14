#!/usr/bin/env python3
"""Data-only TD and availability receipts for Claude. Never infer missing data."""
import argparse, hashlib, io, json, math, traceback
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
import pandas as pd
BASE="https://github.com/nflverse/nflverse-data/releases/download/"
NOW=pd.Timestamp.now(tz="UTC")
ALIASES={"OAK":"LV","SD":"LAC","STL":"LA","LAR":"LA","WSH":"WAS","JAC":"JAX"}
def sha(b):return hashlib.sha256(b).hexdigest()
def read(url,receipts,kind="parquet"):
    with urlopen(Request(url,headers={"User-Agent":"SportsEdge-research-data"}),timeout=90) as r:
        b=r.read()
    if kind=="csv":d=pd.read_csv(io.BytesIO(b))
    elif kind=="rds":
        import tempfile,pyreadr
        with tempfile.NamedTemporaryFile(suffix=".rds") as f:
            f.write(b);f.flush();d=next(iter(pyreadr.read_r(f.name).values()))
    else:d=pd.read_parquet(io.BytesIO(b))
    receipts.append(dict(url=url,sha256=sha(b),bytes=len(b),rows=len(d),columns=list(d.columns),retrieved_utc=datetime.now(timezone.utc).isoformat()))
    return d
def require(d,cols):
    if set(cols)-set(d):raise ValueError("missing columns "+str(set(cols)-set(d)))
def write(d,path):
    d.to_csv(path,index=False,lineterminator="\n")
    b=path.read_bytes()
    if len(b)>=800000:raise ValueError(f"connector size limit: {path.name} {len(b)}")
    return dict(path="nfl/research/data/"+path.name,rows=len(d),bytes=len(b),sha256=sha(b))
def schedule(m):
    d=read("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv",m,"csv")
    require(d,["season","week","game_id","gameday","home_team","away_team","home_score","away_score"])
    return d
def td(out):
    receipts=[];s=schedule(receipts)
    finals=set(s[s.home_score.notna()&s.away_score.notna()].game_id)
    parts=[];excluded={};cols=["player_id","season","week","rushing_tds","receiving_tds"]
    for y in range(2023,2027):
        d=read(BASE+f"stats_player/stats_player_week_{y}.parquet",receipts)
        require(d,cols+["position","game_id"])
        d=d[d.position.isin(["QB","RB","WR","TE"])&d.season.eq(y)&d.game_id.isin(finals)]
        excluded[str(y)]=int(d.player_id.isna().sum())
        d=d[d.player_id.notna()][cols].copy()
        for c in cols[1:]:
            x=pd.to_numeric(d[c],errors="raise")
            if x.isna().any() or (x%1!=0).any() or (x<0).any():raise ValueError("invalid TD data "+c)
            d[c]=x.astype(int)
        if d.duplicated(cols[:3]).any():raise ValueError("duplicate player/week; cannot silently aggregate")
        if d.empty:raise ValueError(f"empty season {y}")
        parts.append(d)
    d=pd.concat(parts).sort_values(["season","week","player_id"])
    result=write(d,out/"td_compact.csv")
    return dict(status="EXPORTED",file=result,sources=receipts,excluded_null_player_id=excluded,season_rows=d.groupby("season").size().to_dict(),note="Actual source TD observations for completed games; no fabricated zeros for missing player-weeks. Current snapshot, not archived PIT.")
def availability(out):
    receipts=[];s=schedule(receipts)
    slate=s[(s.season==2026)&(s.week==12)&s.gameday.isin(["2026-11-29","2026-11-30"])]
    teams=set(slate.home_team.replace(ALIASES))|set(slate.away_team.replace(ALIASES))
    if len(teams)!=22:raise ValueError(f"expected 22 Sun+Mon teams, got {len(teams)}: {sorted(teams)}")
    fields=["player_id","team","report_status","practice_status","pos_abb","pos_rank","dt","source_type","source_week"]
    rows=[];issues=[];coverage={}
    try:
        d=read(BASE+"injuries/injuries_2026.parquet",receipts)
        require(d,["gsis_id","team","week","report_status","practice_status"])
        d["team"]=d.team.replace(ALIASES)
        d=d[(d.week==12)&d.team.isin(teams)].copy()
        # last reported timestamp if exposed; retain source rows and conflicting statuses.
        stamp=next((c for c in ("date_modified","report_date","dt") if c in d),None)
        if stamp:
            parsed=pd.to_datetime(d[stamp],utc=True,errors="coerce")
            d=d[parsed.notna()&(parsed<=NOW)].copy()
            d["dt"]=parsed.loc[d.index].astype(str)
        else:d["dt"]=""
        d=d.rename(columns={"gsis_id":"player_id"})
        d["source_type"]="injury_report";d["source_week"]=12
        rows.append(d.reindex(columns=fields).drop_duplicates())
        coverage["injury_teams"]=sorted(d.team.unique())
        coverage["injury_null_id"]=int(d.player_id.isna().sum())
        coverage["injury_timestamp_column"]=stamp
        if not len(d):issues.append("no week 12 injury observations")
        if not stamp:issues.append("injury source has no report timestamp")
    except Exception as e:issues.append(f"injuries unavailable: {type(e).__name__}: {e}")
    try:
        try:d=read(BASE+"depth_charts/depth_charts_2026.parquet",receipts)
        except Exception as e:
            issues.append(f"depth parquet unavailable: {type(e).__name__}: {e}; trying official loader RDS asset")
            d=read(BASE+"depth_charts/depth_charts_2026.rds",receipts,"rds")
        require(d,["gsis_id","team","dt","pos_abb","pos_rank"])
        d["team"]=d.team.replace(ALIASES)
        d["stamp"]=pd.to_datetime(d.dt,utc=True,errors="coerce")
        d=d[d.team.isin(teams)&d.stamp.notna()&(d.stamp<=NOW)].copy()
        d=d[d.stamp.eq(d.groupby("team").stamp.transform("max"))].copy()
        d["dt"]=d.stamp.astype(str);d=d.rename(columns={"gsis_id":"player_id"})
        d["source_type"]="depth_chart";d["source_week"]=d["week"] if "week" in d else ""
        rows.append(d.reindex(columns=fields).drop_duplicates())
        coverage["depth_teams"]=sorted(d.team.unique())
        coverage["depth_null_id"]=int(d.player_id.isna().sum())
        coverage["depth_dates"]={k:str(v) for k,v in d.groupby("team").stamp.max().items()}
        coverage["missing_depth_teams"]=sorted(teams-set(d.team))
        if len(set(d.team))!=22:issues.append("incomplete depth team coverage")
    except Exception as e:issues.append(f"depth unavailable: {type(e).__name__}: {e}")
    if not rows:return dict(status="HOLD",issues=issues,sources=receipts,teams=sorted(teams),coverage=coverage)
    d=pd.concat(rows,ignore_index=True).sort_values(["team","source_type","player_id","pos_abb","pos_rank","dt"],na_position="last")
    result=write(d,out/"availability_wk12.csv")
    return dict(status="PARTIAL" if issues else "EXPORTED",file=result,sources=receipts,teams=sorted(teams),games=slate.game_id.tolist(),coverage=coverage,issues=issues,note="Separate injury/depth source rows; absence from reports is not proof of health, do not infer starter status from stale/unknown depth. Sun Nov 29 plus Mon Nov 30; latest depth as of retrieval UTC.")
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);p=a.parse_args();p.out.mkdir(parents=True)
    result={}
    for name,fn in (("td",td),("availability",availability)):
        try:result[name]=fn(p.out)
        except Exception as e:
            traceback.print_exc();result[name]={"status":"HOLD","error":f"{type(e).__name__}: {e}"}
    m={"retrieved_utc":NOW.isoformat(),"results":result,"mode":"PAPER / 0u / NON_COUNTED"}
    f=p.out/"td_availability_manifest.json";f.write_text(json.dumps(m,indent=2,default=str)+"\n")
    print(json.dumps(m,indent=2,default=str));print("MANIFEST SHA256",sha(f.read_bytes()))
if __name__=="__main__":main()
