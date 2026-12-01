"""PAPER/0u: fixed-season pace/efficiency/HCA challenger on reconstructed reports.
No odds, production changes, or authenticated historical publication clocks.
"""
import argparse
import hashlib
import json
import math
from datetime import date
from statistics import mean

TRAIN = {2019, 2020, 2021, 2022}
TEST = {2023, 2024, 2025}

def affine(xs, ys):
    mx, my = mean(xs), mean(ys)
    den = sum((x-mx)**2 for x in xs)
    if den <= 0:
        raise ValueError("UNIDENTIFIED_SLOPE")
    b = sum((x-mx)*(y-my) for x,y in zip(xs,ys))/den
    return my-b*mx,b

def finite(x):
    if type(x) not in (int,float) or not math.isfinite(x):
        raise ValueError("NONFINITE_OR_INVALID_NUMBER")
    return x

def extract(report):
    if report["schema"] != "CBB_PUBLIC_FACTORIAL_RETRO_V1" or report["approved_stake_u"] != 0 or set(report["seasons"]) != {str(s) for s in TRAIN|TEST}:
        raise ValueError("INVALID_RECONSTRUCTED_REPORT")
    rows=[]; seen=set(); missing=0
    for s in sorted(TRAIN|TEST):
        for r in report["seasons"][str(s)]["rows"]:
            eid=r["event_id"]
            if not isinstance(eid,str) or not eid or eid in seen:
                raise ValueError("INVALID_OR_DUPLICATE_EVENT")
            seen.add(eid)
            if not r["forecasts"]:
                continue
            if r["possessions"] is None:
                missing+=1; continue
            d=date.fromisoformat(r["day"])
            if d.year not in (s-1,s) or type(r["neutral"]) is not bool:
                raise ValueError("INVALID_VENUE_OR_DATE")
            p=r["forecasts"]["additive_product"]
            pp,ap=finite(p["possessions"]),finite(r["possessions"])
            pt,at=finite(p["total"]),finite(r["total"])
            pm,am=finite(p["margin"]),finite(r["margin"])
            hca=finite(p["hca_applied"])
            if min(pp,ap,pt,at)<=0 or abs(pm)>pt or abs(am)>at or (r["neutral"] and hca!=0):
                raise ValueError("INCOHERENT_PROJECTION")
            if not math.isclose(at,r["home_points"]+r["away_points"]) or not math.isclose(am,r["home_points"]-r["away_points"]):
                raise ValueError("INCOHERENT_FINAL")
            rows.append(dict(id=eid,season=s,day=d,neutral=r["neutral"],pp=pp,ap=ap,pt=pt,at=at,pm=pm,am=am,hca=hca,pe=pt/pp,ae=at/ap))
    return rows,missing

def fit(rows):
    tr=[r for r in rows if r["season"] in TRAIN]
    if len(tr)<100:
        raise ValueError("INSUFFICIENT_TRAINING")
    pace=affine([r["pp"] for r in tr],[r["ap"] for r in tr])
    eff=affine([r["pe"] for r in tr],[r["ae"] for r in tr])
    h=[r for r in tr if not r["neutral"]]
    den=sum(r["hca"]**2 for r in h)
    if den<=0:
        raise ValueError("UNIDENTIFIED_HCA")
    scale=sum(r["hca"]*(r["am"]-r["pm"]+r["hca"]) for r in h)/den
    return dict(pace=pace,eff=eff,hca_scale=scale)

def predict(r,f):
    pp=f["pace"][0]+f["pace"][1]*r["pp"]
    pe=f["eff"][0]+f["eff"][1]*r["pe"]
    m=r["pm"]-r["hca"]+f["hca_scale"]*r["hca"]
    if min(pp,pe)<=0 or abs(m)>pp*pe:
        raise ValueError("INCOHERENT_CHALLENGER")
    return {"native":(r["pt"],r["pm"],r["pp"]),
        "pace_only":(pp*r["pe"],r["pm"],pp),
        "eff_only":(r["pp"]*pe,r["pm"],r["pp"]),
        "pace_eff":(pp*pe,r["pm"],pp),
        "hca_only":(r["pt"],m,r["pp"]),
        "joint":(pp*pe,m,pp)}

def metrics(rows,f):
    out={}
    for r in rows:
        for name,(t,m,p) in predict(r,f).items():
            dt,dm=t-r["at"],m-r["am"]
            out.setdefault(name,[]).append((abs(dt),dt,abs(dm),(abs(dt+dm)+abs(dt-dm))/4,abs(p-r["ap"])))
    keys=("total_mae","total_bias","margin_mae","team_score_mae","pace_mae")
    return {n:dict(zip(keys,map(mean,zip(*v)))) for n,v in out.items()}

def paired_week_interval(blocks, draws=2000, seed=627):
    """Conditional paired MAE uncertainty; resample whole calendar weeks."""
    import random
    cells=[(sum(v),len(v)) for _,v in sorted(blocks.items()) if v]
    n=sum(c[1] for c in cells)
    if not n:
        return {"n":0,"weeks":0,"delta_mae":None,"ci95":None}
    delta=sum(c[0] for c in cells)/n
    if len(cells)<2:
        return {"n":n,"weeks":len(cells),"delta_mae":delta,"ci95":None}
    if draws<2:
        raise ValueError("INSUFFICIENT_DRAWS")
    rng=random.Random(seed)
    values=[]
    for _ in range(draws):
        sample=rng.choices(cells,k=len(cells))
        values.append(sum(c[0] for c in sample)/sum(c[1] for c in sample))
    values.sort()
    return {"n":n,"weeks":len(cells),"delta_mae":delta,
            "ci95":[values[int(.025*(draws-1))],values[int(.975*(draws-1))]],
            "draws":draws,"seed":seed}


def seasonal_residual_audit(rows, shrink=200):
    """Train-only month effects beyond the existing affine pace/efficiency fit.

    Calendar month is known before tip. Do not substitute raw November/March
    averages for forecast residuals: team ratings already encode some drift.
    """
    from collections import defaultdict
    tr = [r for r in rows if r["season"] in TRAIN]
    te = [r for r in rows if r["season"] in TEST]
    if not tr or not te or max(r["day"] for r in tr) >= min(r["day"] for r in te):
        raise ValueError("CHRONOLOGICAL_SPLIT_REQUIRED")
    if not math.isfinite(shrink) or shrink < 0:
        raise ValueError("INVALID_SHRINKAGE")
    f = fit(tr)
    def base(r):
        return (f["pace"][0]+f["pace"][1]*r["pp"],
                f["eff"][0]+f["eff"][1]*r["pe"])
    residuals = defaultdict(list)
    for r in tr:
        p,e = base(r)
        residuals[r["day"].month].append((r["ap"]-p, r["ae"]-e))
    effects = {m: {"n":len(v),"pace":sum(x[0] for x in v)/(len(v)+shrink),
                   "combined_ppp":sum(x[1] for x in v)/(len(v)+shrink)}
               for m,v in sorted(residuals.items())}
    groups = defaultdict(list)
    blocks = defaultdict(lambda: defaultdict(list))
    for r in te:
        p,e = base(r)
        effect = effects.get(r["day"].month, {"pace":0., "combined_ppp":0.})
        q,z = p+effect["pace"],e+effect["combined_ppp"]
        if min(p,e,q,z)<=0:
            raise ValueError("INCOHERENT_SEASONAL_FORECAST")
        for name,pp,pe in (("global",p,e),("month_pace",q,e),
                           ("month_efficiency",p,z),("month_joint",q,z)):
            t=pp*pe
            # Preserve the same baseline margin for all totals variants.
            m=r["pm"]
            if abs(m)>t:
                raise ValueError("INCOHERENT_SEASONAL_MARGIN")
            rec=(abs(t-r["at"]),t-r["at"],abs(pp-r["ap"]),
                 pp-r["ap"],abs(pe-r["ae"]),
                 (abs((t+m)/2-(r["at"]+r["am"])/2)+
                  abs((t-m)/2-(r["at"]-r["am"])/2))/2)
            if name != "global":
                blocks[name][r["day"].isocalendar()[:2]].append(rec[0]-abs(p*e-r["at"]))
            groups[("all",name)].append(rec)
            groups[(str(r["day"].month),name)].append(rec)
    keys=("total_mae","total_bias","pace_mae","pace_bias","combined_ppp_mae","team_score_mae")
    metrics={}
    for (group,name),v in sorted(groups.items()):
        metrics.setdefault(group,{})[name]={"n":len(v),**dict(zip(keys,map(mean,zip(*v))))}
    # Descriptive raw outcomes on the same matched sample, not causal effects.
    raw={}
    for label,subset in (("train",tr),("evaluation",te)):
        by=defaultdict(list)
        for r in subset:
            by[(r["day"].month,"all")].append(r)
            by[(r["day"].month,"neutral" if r["neutral"] else "nonneutral")].append(r)
        raw[label]={f"{m}:{venue}":{"n":len(v),"possessions":mean(r["ap"] for r in v),
                        "points_per_100_possessions_per_team":50*sum(r["at"] for r in v)/sum(r["ap"] for r in v)}
                    for (m,venue),v in sorted(by.items())}
    return {"status":"RECONSTRUCTED_RESEARCH_ONLY","shrink":shrink,
            "train_n":len(tr),"evaluation_n":len(te),"train_month_effects":effects,
            "raw_monthly_descriptive":raw,"common_sample_metrics":metrics,
            "paired_week_intervals":{name:paired_week_interval(v) for name,v in sorted(blocks.items())},
            "limitations":["Matched complete-box sample, includes overtime; no verified Division I membership filter.",
                           "Previously examined seasons; no untouched evaluation or actual DK forecast comparison.",
                           "Month effects may reflect schedule and opponent composition; not causal."]}


def audit(report):
    rows,missing=extract(report)
    tr=[r for r in rows if r["season"] in TRAIN]
    te=[r for r in rows if r["season"] in TEST]
    if not tr or not te or max(r["day"] for r in tr)>=min(r["day"] for r in te):
        raise ValueError("CHRONOLOGICAL_SPLIT_REQUIRED")
    f=fit(tr)
    pace=[(r["pp"]-r["ap"])*(r["pe"]+r["ae"])/2 for r in te]
    eff=[(r["pe"]-r["ae"])*(r["pp"]+r["ap"])/2 for r in te]
    return dict(status="RECONSTRUCTED_RESEARCH_ONLY",approved_stake_u=0,official_counted=0,
        train_n=len(tr),evaluation_n=len(te),missing_actual_possessions=missing,
        fit=f,seasonal_residual=seasonal_residual_audit(rows),metrics=metrics(te,f),season_metrics={str(s):metrics([r for r in te if r["season"]==s],f) for s in sorted(TEST)},
        total_bias_decomposition=dict(pace=mean(pace),efficiency=mean(eff)),
        limitations=["Already examined evaluation seasons; no untouched holdout.",
          "Complete-box paired sample; retrospective raw ratings, not live CBBD or pretip archives.",
          "Box possession estimate includes overtime. Separate pace/efficiency regressions are not a possession simulation.",
          "No odds, EV, ROI, calibrated probabilities or production promotion."])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input"); a=p.parse_args()
    with open(a.input,"rb") as f: raw=f.read()
    result=audit(json.loads(raw))
    result["input_sha256"]=hashlib.sha256(raw).hexdigest()
    print(json.dumps(result,sort_keys=True,allow_nan=False,indent=2))
