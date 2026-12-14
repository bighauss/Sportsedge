#!/usr/bin/env python3
"""Research adapter for upstream WalrusQuant bayesratings.pipeline.run_model.
No substitute, no test scoring. Upstream AGPL-3.0; separate checkout.
"""
import argparse, hashlib, json, math
from pathlib import Path
import numpy as np
import pandas as pd
from bayesratings.pipeline import run_model
from bayesratings.ratings import get_bt_model
from bayesratings.weights import league_fit_kwargs
from bayesratings.hybrid import points_model_for

ALIAS={"OAK":"LV","SD":"LAC","STL":"LA"}
FIELDS=["game_id","season","week","home_team","away_team","pred_home_win_prob","pred_home_pts","pred_away_pts","pred_margin","pred_total","margin_sd","fit_cutoff_utc"]
CANDIDATES=(120,180,240)
SEED=20261129
def load(path):
    df=pd.read_csv(path,dtype={"game_id":str})
    df=df[df.season.between(2015,2025)&df.home_score.notna()&df.away_score.notna()].copy()
    if df.game_id.duplicated().any(): raise ValueError("duplicate game_id")
    df["date"]=pd.to_datetime(df.gameday,format="%Y-%m-%d")
    df["kickoff"]=pd.to_datetime(df.gameday+" "+df.gametime,format="%Y-%m-%d %H:%M").dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    df["neutral"]=(df.location=="Neutral").astype(int)
    for c in ("home_team","away_team"): df[c]=df[c].replace(ALIAS)
    return df.sort_values(["date","kickoff","game_id"]).reset_index(drop=True)
def weekly(df,start,end):
    for (s,w),slate in df[df.season.between(start,end)].groupby(["season","week"],sort=True):
        cutoff=slate.kickoff.min()
        first=slate.date.min()
        train=df[(df.date<first)&(df.season>=s-3)].copy()
        if not len(train) or not (train.kickoff<cutoff).all(): raise ValueError("cutoff violation")
        yield s,w,cutoff,train,slate
def forecast(model,train,slate,half):
    cols=["season","date","home_team","away_team","home_score","away_score","neutral"]
    sched=slate[cols].copy().reset_index(drop=True)
    sched[["home_score","away_score"]]=np.nan
    kw=league_fit_kwargs("nfl")
    kw["half_life_days"]=half
    result=run_model(train[cols],schedule=sched,stan_model=model,
                     points_model=points_model_for("nfl"),evaluate=False,
                     iter=1000,warmup=500,chains=4,parallel_chains=4,seed=SEED,**kw)
    fit=result["fit"]
    div=int(fit.method_variables()["divergent__"].sum())
    summary=fit.summary()
    rhat=float(summary["R_hat"].dropna().max())
    if not math.isfinite(rhat): raise ValueError("nonfinite Rhat")
    out=result["forecast"]
    if out is None or len(out)!=len(slate): raise ValueError("forecast coverage mismatch")
    for col in ("home_team","away_team"):
        if out[col].tolist()!=sched[col].tolist(): raise ValueError("forecast order mismatch")
    for col in ("home_prob","home_spread","home_total_pred","away_total_pred","total_pred"):
        if not np.isfinite(out[col]).all(): raise ValueError("invalid forecast "+col)
    if not out.home_prob.between(0,1,inclusive="neither").all(): raise ValueError("invalid probability")
    # Upstream forecast publishes no game-level predictive margin SD.
    # Its sigma_margin is a likelihood noise parameter, not hybrid forecast SD.
    return out,{"divergences":div,"max_rhat":rhat,"n_fit_games":result["n_fit_games"]}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--history",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--upstream-sha",required=True)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    df=load(args.history)
    # R2 report's exact cohort counts; count match alone does not prove identity.
    if len(df)!=3028 or len(df[df.season.between(2021,2025)])!=1424:
        raise ValueError(f"R2 cohort count mismatch: all={len(df)}, test={len(df[df.season.between(2021,2025)])}")
    model=get_bt_model()
    scores={}
    diagnostics=[]
    # Only tuning years are scored, for selecting half-life. Test results are never scored.
    for half in CANDIDATES:
        loss=[]
        for s,w,cutoff,train,slate in weekly(df,2018,2020):
            out,d=forecast(model,train,slate,half)
            truth=(slate.home_score>slate.away_score).to_numpy(float)
            loss.extend((out.home_prob.to_numpy()-truth)**2)
            diagnostics.append(dict(phase="tune",half_life=half,season=int(s),week=int(w),cutoff=str(cutoff),**d))
            print("tune",half,s,w,d,flush=True)
        scores[half]=float(np.mean(loss))
    best=min(CANDIDATES,key=lambda h:scores[h])
    config={"upstream_sha":args.upstream_sha,"history_sha256":hashlib.sha256(args.history.read_bytes()).hexdigest(),"history_rows":len(df),"tune":"2018-2020","test":"2021-2025","tune_brier":scores,"selected_half_life":best,"seed":SEED,"iter":1000,"warmup":500,"chains":4,"model":"upstream Bayesian Bradley-Terry Stan team pipeline, no Elo/player overlays","cutoff":"R2 day-strict; earliest kickoff UTC recorded","margin_sd":"not provided for hybrid forecast; blank","cohort_identity":"counts checked; exact R2 Drive extract byte hash / IDs need independent comparison"}
    (args.out/"bayesratings_frozen_config.json").write_text(json.dumps(config,indent=2))
    rows=[]
    for s,w,cutoff,train,slate in weekly(df,2021,2025):
        out,d=forecast(model,train,slate,best)
        diagnostics.append(dict(phase="test",half_life=best,season=int(s),week=int(w),cutoff=str(cutoff),**d))
        print("test",s,w,d,flush=True)
        for (_,g),(_,p) in zip(slate.iterrows(),out.iterrows()):
            rows.append(dict(game_id=g.game_id,season=s,week=w,home_team=g.home_team,away_team=g.away_team,
                pred_home_win_prob=p.home_prob,pred_home_pts=p.home_total_pred,pred_away_pts=p.away_total_pred,
                pred_margin=-p.home_spread,pred_total=p.total_pred,margin_sd="",fit_cutoff_utc=cutoff.isoformat()))
    result=pd.DataFrame(rows,columns=FIELDS)
    expected=set(df[df.season.between(2021,2025)].game_id)
    if result.game_id.duplicated().any() or set(result.game_id)!=expected: raise ValueError("test coverage mismatch")
    path=args.out/"bayesratings_walkforward_2021_2025.csv"
    if path.exists(): raise FileExistsError(path)
    result.to_csv(path,index=False)
    (args.out/"bayesratings_fit_diagnostics.json").write_text(json.dumps(diagnostics,indent=2))
    print("CSV SHA256",hashlib.sha256(path.read_bytes()).hexdigest(),"rows",len(result),flush=True)
if __name__=="__main__": main()
