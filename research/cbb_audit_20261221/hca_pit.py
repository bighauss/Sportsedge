"""Point-in-time HCA check, season 2026 (RESEARCH ONLY, PAPER / 0u; no model change).

Weekly freezes 2025-12-01..2026-03-09. For each freeze, fit on finals before it and project the next
7 days of non-neutral games:
  fz: venue-blind ridge ratings + HCA = mean residual of prior non-neutral finals (frozen method).
  rd: ridge ratings with an HCA column (screen.py replica).
Reports each freeze's in-sample HCA, the out-of-sample home-margin bias and MAE, and the HCA implied
by actual results and by DK lines. Inputs are private CBBD captures (same files as screen.py).
Usage: python research/cbb_audit_20261221/hca_pit.py BOXES.json LINES.json OUT.json
"""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cbb_pace_p1"))
import screen as S
games=S.load_games(json.load(open(sys.argv[1])), json.load(open(sys.argv[2])))
from collections import defaultdict
def fit(train, with_hca):
    teams=sorted({t for g in train for t in (g["h"],g["a"])}); ix={t:i for i,t in enumerate(teams)}; T=len(teams)
    X=np.zeros((2*len(train),2*T+2)); y=np.zeros(2*len(train))
    for k,g in enumerate(train):
        for j,(o,d,pts,sgn) in enumerate(((g["h"],g["a"],g["hp"],1),(g["a"],g["h"],g["ap"],-1))):
            r=2*k+j; X[r,ix[o]]=1; X[r,T+ix[d]]=1; X[r,2*T]=1
            X[r,2*T+1]=0 if (g["neutral"] or not with_hca) else sgn*.5
            y[r]=pts/g["poss"]*100
    R=np.eye(2*T+2)*3; R[2*T,2*T]=0; R[2*T+1,2*T+1]=0 if with_hca else 1e6
    return ix,T,np.linalg.solve(X.T@X+R,X.T@y)
def nm(ix,T,b,g,poss):
    eh=b[ix[g["h"]]]+b[T+ix[g["a"]]]; ea=b[ix[g["a"]]]+b[T+ix[g["h"]]]
    return (eh-ea)*poss/100
import datetime as dt
out=[]
d=dt.date(2025,12,1)
while d<=dt.date(2026,3,10):
    ds=d.isoformat(); de=(d+dt.timedelta(days=7)).isoformat()
    train=[g for g in games if g["day"]<ds]; test=[g for g in games if ds<=g["day"]<de and not g["neutral"]]
    A=fit(train,True); B=fit(train,False)
    # frozen-style: venue-blind ratings, HCA = mean residual of prior non-neutral finals
    res=[(g["hp"]-g["ap"])-nm(*B,g,g["poss"]) for g in train if not g["neutral"]]
    h_frozen=float(np.mean(res)); h_ridge=float(A[2][2*A[1]+1])*70/100
    pace=defaultdict(list)
    for g in train: pace[g["h"]].append(g["poss"]); pace[g["a"]].append(g["poss"])
    lp=np.mean([g["poss"] for g in train])
    for g in test:
        if g["h"] not in A[0] or g["a"] not in A[0] or len(pace[g["h"]])<3 or len(pace[g["a"]])<3: continue
        poss=np.mean(pace[g["h"]])*np.mean(pace[g["a"]])/lp
        act=g["hp"]-g["ap"]
        out.append(dict(day=ds,act=act,fz=nm(*B,g,poss)+h_frozen,rd=nm(*A,g,poss)+float(A[2][2*A[1]+1])*poss/100,
                        hf=h_frozen,hr=float(A[2][2*A[1]+1])*poss/100,dk=(-g["dk"][0] if g["dk"] else None)))
    print(ds,"n_train",len(train),"HCA frozen-style %.2f ridge %.2f"%(h_frozen,h_ridge))
    d+=dt.timedelta(days=7)
o=out; dkr=[r for r in o if r["dk"] is not None]
mae=lambda k,rs:np.mean([abs(r["act"]-r[k]) for r in rs]); bias=lambda k,rs:np.mean([r["act"]-r[k] for r in rs])
print("n",len(o),"dk n",len(dkr))
for k in ("fz","rd"): print(k,"bias %.2f MAE %.3f | DK games bias %.2f MAE %.3f  pred-DK %.2f"%(bias(k,o),mae(k,o),bias(k,dkr),mae(k,dkr),np.mean([r[k]-r["dk"] for r in dkr])))
print("dk bias %.2f MAE %.3f"%(bias("dk",dkr),mae("dk",dkr)))
# DK implied HCA: DK home line minus venue-blind ridge neutral margin, mean
print("DK-implied HCA (dk - ridge neutral) %.2f"%np.mean([r["dk"]-(r["rd"]-r["hr"]) for r in dkr]))
print("actual-implied HCA (act - ridge neutral) %.2f"%np.mean([r["act"]-(r["rd"]-r["hr"]) for r in o]))
json.dump(o,open(sys.argv[3],"w"))
