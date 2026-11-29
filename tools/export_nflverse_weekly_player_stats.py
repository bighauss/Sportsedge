#!/usr/bin/env python3
"""Data only: nflverse weekly stats + PFR snap counts, no model."""
import argparse, hashlib, io, json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
import pandas as pd

BASE="https://github.com/nflverse/nflverse-data/releases/download/"
STATS=["targets","receptions","receiving_yards","carries","rushing_yards","attempts","completions","passing_yards","passing_tds"]
SNAPS=["offense_snaps","offense_pct","defense_snaps","defense_pct","st_snaps","st_pct"]
KEY=["game_id","team","player_id"]
ALIASES={"OAK":"LV","SD":"LAC","STL":"LA","LAR":"LA","WSH":"WAS","JAC":"JAX"}
def sha(b): return hashlib.sha256(b).hexdigest()
def fetch(url,receipts,parquet=True):
    with urlopen(Request(url,headers={"User-Agent":"SportsEdge-research-export"}),timeout=120) as r:
        b=r.read()
    df=pd.read_parquet(io.BytesIO(b)) if parquet else pd.read_csv(io.BytesIO(b),dtype={"game_id":str})
    receipts.append({"url":url,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"sha256":sha(b),"bytes":len(b),"rows":len(df),"columns":list(df.columns)})
    return df
def require(df,cols,source):
    absent=set(cols)-set(df.columns)
    if absent: raise ValueError(f"{source}: missing columns {sorted(absent)}")
def unique(df,key,source):
    if df[key].isna().any().any(): raise ValueError(f"{source}: null keys")
    d=df[df.duplicated(key,keep=False)]
    if len(d): raise ValueError(f"{source}: duplicate keys {d[key].head(10).to_dict('records')}")
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    receipts=[]
    players=fetch(BASE+"players/players.parquet",receipts)
    require(players,["gsis_id","pfr_id"],"players")
    pairs=players[["gsis_id","pfr_id"]].dropna().drop_duplicates()
    ambiguous=pairs[pairs.duplicated("pfr_id",keep=False)]
    idmap=pairs[~pairs.pfr_id.isin(ambiguous.pfr_id)].set_index("pfr_id").gsis_id
    schedules=fetch("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv",receipts,False)
    require(schedules,["game_id","season","week","game_type","gameday","home_score","away_score","home_team","away_team"],"schedule")
    final=schedules[schedules.season.between(2023,2026)&schedules.home_score.notna()&schedules.away_score.notna()].copy()
    unique(final,["game_id"],"completed schedule")
    games=final.set_index("game_id")
    frames=[]
    diagnostics={}
    for season in range(2023,2027):
        stats=fetch(BASE+f"stats_player/stats_player_week_{season}.parquet",receipts)
        snaps=fetch(BASE+f"snap_counts/snap_counts_{season}.parquet",receipts)
        if "team" not in stats and "recent_team" in stats: stats=stats.rename(columns={"recent_team":"team"})
        require(stats,KEY+["season","week","season_type","opponent_team","position","player_name"]+STATS,f"stats {season}")
        require(snaps,["game_id","season","week","team","pfr_player_id","player","position"]+SNAPS,f"snaps {season}")
        stats=stats[stats.season.eq(season)].copy()
        snaps=snaps[snaps.season.eq(season)].copy()
        stats["team"]=stats.team.replace(ALIASES)
        stats["opponent_team"]=stats.opponent_team.replace(ALIASES)
        snaps["team"]=snaps.team.replace(ALIASES)
        # Only final games. Report source rows that lack a completed schedule match.
        # No current partial game box data is silently admitted.
        stat_unfinished=stats[~stats.game_id.isin(games.index)]
        snap_unfinished=snaps[~snaps.game_id.isin(games.index)]
        stats=stats[stats.game_id.isin(games.index)].copy()
        snaps=snaps[snaps.game_id.isin(games.index)].copy()
        # Source includes rows without player IDs (e.g. team/unidentified stats).
        # Quarantine rather than invent a player identity or discard silently.
        invalid_stats=stats[stats[KEY].isna().any(axis=1)].copy()
        stats=stats[~stats[KEY].isna().any(axis=1)].copy()
        invalid_snaps=snaps[snaps[["game_id","team","pfr_player_id"]].isna().any(axis=1)].copy()
        snaps=snaps[~snaps[["game_id","team","pfr_player_id"]].isna().any(axis=1)].copy()
        unique(stats,KEY,f"stats {season}")
        unique(snaps,["game_id","team","pfr_player_id"],f"snaps {season}")
        snaps["player_id"]=snaps.pfr_player_id.map(idmap)
        unresolved=snaps[snaps.player_id.isna()].copy()
        mapped=snaps[snaps.player_id.notna()].copy()
        unique(mapped,KEY,f"mapped snaps {season}")
        for f in (stats,snaps):
            expected=f.game_id.map(games.season)
            if not expected.eq(f.season).all(): raise ValueError("season mismatch")
            if not f.game_id.map(games.week).eq(f.week).all(): raise ValueError("week mismatch")
            h=f.game_id.map(games.home_team).replace(ALIASES)
            a=f.game_id.map(games.away_team).replace(ALIASES)
            if not (f.team.eq(h)|f.team.eq(a)).all(): raise ValueError("team mismatch")
        keep=KEY+["pfr_player_id","player","position"]+SNAPS
        merged=stats[KEY+["season","week","season_type","opponent_team","position","player_name"]+STATS].merge(mapped[keep],on=KEY,how="outer",validate="one_to_one",indicator=True,suffixes=("","_snap"))
        merged["stats_present"]=merged._merge.ne("right_only")
        merged["snap_present"]=merged._merge.ne("left_only")
        # Retain snap-only participants; unknown offensive stats stay null, not fabricated zeros.
        merged["position"]=merged.position.fillna(merged.position_snap)
        merged["player_name"]=merged.player_name.fillna(merged.player)
        # Preserve unmatched PFR rows with a clearly separate identity namespace.
        u=unresolved[keep].copy()
        u["player_id"]=pd.NA
        u["player_name"]=u.player
        u["stats_present"]=False
        u["snap_present"]=True
        merged=pd.concat([merged,u],ignore_index=True)
        merged["season"]=merged.game_id.map(games.season)
        merged["week"]=merged.game_id.map(games.week)
        merged["gameday"]=merged.game_id.map(games.gameday)
        merged["game_type"]=merged.game_id.map(games.game_type)
        home=merged.game_id.map(games.home_team).replace(ALIASES)
        away=merged.game_id.map(games.away_team).replace(ALIASES)
        merged["opponent_team"]=merged.opponent_team.fillna(pd.Series(away.where(merged.team.eq(home),home),index=merged.index))
        merged["player_key"]=merged.player_id.astype("string").where(merged.player_id.notna(),"pfr:"+merged.pfr_player_id.astype("string"))
        merged["snap_share"]=merged.offense_pct
        unique(merged,["game_id","team","player_key"],f"export {season}")
        for c in ["offense_pct","defense_pct","st_pct"]:
            if not merged[c].dropna().between(0,1).all(): raise ValueError(f"invalid snap fraction {c}")
        diagnostics[str(season)]={"stats_rows":len(stats),"snap_rows":len(snaps),"quarantined_stats_null_key":len(invalid_stats),"quarantined_snap_null_key":len(invalid_snaps),"quarantined_stats_records":json.loads(invalid_stats[KEY+["player_name","position"]+STATS].to_json(orient="records")),"quarantined_snap_records":json.loads(invalid_snaps[["game_id","team","pfr_player_id","player"]+SNAPS].to_json(orient="records")),"export_rows":len(merged),"matched":int((merged.stats_present&merged.snap_present).sum()),"stats_without_snap":int((merged.stats_present&~merged.snap_present).sum()),"snap_without_stats":int((~merged.stats_present&merged.snap_present).sum()),"unmapped_pfr_rows":len(unresolved),"excluded_stats_nonfinal_or_unmatched":len(stat_unfinished),"excluded_snap_nonfinal_or_unmatched":len(snap_unfinished),"excluded_stats_game_ids":sorted(set(stat_unfinished.game_id.dropna())),"excluded_snap_game_ids":sorted(set(snap_unfinished.game_id.dropna())),"null_counts":{c:int(merged[c].isna().sum()) for c in STATS+SNAPS}}
        if not len(stats) or not len(snaps): raise ValueError(f"empty season {season}")
        frames.append(merged)
    out=pd.concat(frames,ignore_index=True)
    cols=["game_id","gameday","season","week","game_type","team","opponent_team","player_id","pfr_player_id","player_key","player_name","position","stats_present","snap_present"]+STATS+SNAPS+["snap_share"]
    unique(out,["game_id","team","player_key"],"combined export")
    out=out[cols].sort_values(["season","week","game_id","team","player_key"])
    path=args.out/"nflverse_weekly_player_stats_2023_2026.csv"
    out.to_csv(path,index=False,lineterminator="\n")
    manifest={"status":"EXPORTED_RESEARCH","mode":"PAPER / 0u / NON_COUNTED","retrieved_utc":datetime.now(timezone.utc).isoformat(),"csv":path.name,"csv_sha256":sha(path.read_bytes()),"rows":len(out),"duplicate_keys":0,"columns":cols,"sources":receipts,"season_diagnostics":diagnostics,"ambiguous_pfr_ids":sorted(ambiguous.pfr_id.unique().tolist()),"join":"nflverse GSIS to PFR ID via players crosswalk, exact game_id and normalized team; no name guessing","snap_share":"offense_pct (fraction 0–1); defense and special teams separately","missing_policy":"null means no source observation; not zero. Snap-only rows retained, including unresolved PFR namespace. Do not use same-week outcomes as pregame predictors.","coverage":"completed regular/postseason games as published; current historical snapshot, not point-in-time archive","attribution":"nflverse player stats; Pro Football Reference via nflverse snap counts; nflverse players crosswalk and nfldata schedule","license":"nflverse-data CC BY 4.0 https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md; underlying source terms apply","transformations":"selection, identifier crosswalk, team alias normalization, full outer join; null-key source records quarantined in sidecar"}
    path.with_suffix(".json").write_text(json.dumps(manifest,indent=2,default=str)+"\n")
    print(json.dumps({"csv_sha256":manifest["csv_sha256"],"rows":len(out),"season_diagnostics":diagnostics},indent=2,default=str))
if __name__=="__main__": main()
