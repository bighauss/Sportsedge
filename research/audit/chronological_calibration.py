"""Chronological probability calibration research for binary full-game winners.

Uses the paired_forecast_benchmark JSONL contract. No source attestation,
production model modifications, price decisions or staking.
"""
import argparse
import bisect
import json
import math

from paired_forecast_benchmark import prepare_rows, stamp, version_groups, LOG_EPS, SPORTS


def _clip(p):
    return min(1-1e-12, max(1e-12, p))


def _logit(p):
    p = _clip(p)
    return math.log(p/(1-p))


def _sigmoid(x):
    if x >= 0:
        return 1/(1+math.exp(-x))
    z = math.exp(x)
    return z/(1+z)


def fit_sigmoid(pairs):
    """Regularized nondecreasing logistic recalibration of probability logits."""
    xy = [(_logit(p), y) for p,y in pairs]
    n = len(xy)
    if not n or len({y for _,y in xy}) < 2:
        raise ValueError("both training outcomes required")
    a,b = 1.,0.
    penalty = 1/n
    def objective(a,b):
        return sum(max(z,0)-y*z+math.log1p(math.exp(-abs(z)))
                   for x,y in xy for z in (a*x+b,))/n + penalty*((a-1)**2+b*b)/2
    for _ in range(200):
        ga,gb = penalty*(a-1), penalty*b
        haa,hbb,hab = penalty,penalty,0.
        for x,y in xy:
            p = _sigmoid(a*x+b)
            q = p*(1-p)/n
            ga += (p-y)*x/n
            gb += (p-y)/n
            haa += q*x*x
            hbb += q
            hab += q*x
        if max(abs(ga if a > 0 or ga < 0 else 0),abs(gb)) < 1e-8:
            return a,b
        det = haa*hbb-hab*hab
        if det <= 0:
            raise ValueError("invalid calibration Hessian")
        da,db = (hbb*ga-hab*gb)/det,(haa*gb-hab*ga)/det
        if a == 0 and da > 0:
            da,db = 0.,gb/hbb
        old = objective(a,b)
        for k in range(40):
            step = .5**k
            na,nb = max(0.,a-step*da),b-step*db
            if objective(na,nb) <= old + 1e-15:
                if max(abs(na-a),abs(nb-b)) < 1e-10:
                    return na,nb
                a,b = na,nb
                break
        else:
            raise ValueError("calibration line search failed")
    raise ValueError("calibration did not converge")


def fit_isotonic(pairs):
    """Pooled adjacent violators, with tied forecasts grouped before pooling."""
    groups = {}
    for p,y in pairs:
        total,n = groups.get(p,(0,0))
        groups[p] = (total+y,n+1)
    blocks = []
    for p,(total,n) in sorted(groups.items()):
        blocks.append([p,total,n])
        while len(blocks)>1 and blocks[-2][1]*blocks[-1][2] > blocks[-1][1]*blocks[-2][2]:
            hi,s,n = blocks.pop()
            _,s0,n0 = blocks.pop()
            blocks.append([hi,s+s0,n+n0])
    if not blocks:
        raise ValueError("empty calibration training")
    return [(p,s/n) for p,s,n in blocks]


def isotonic_predict(blocks,p):
    i = min(bisect.bisect_left([x for x,_ in blocks],p),len(blocks)-1)
    return blocks[i][1]


def metrics(pairs):
    if not pairs:
        return None
    n=len(pairs)
    bins=[[0,0.,0] for _ in range(10)]
    for p,y in pairs:
        b=bins[min(9,int(p*10))]
        b[0]+=1; b[1]+=p; b[2]+=y
    return {"n":n,"brier":sum((p-y)**2 for p,y in pairs)/n,
            "log_loss":-sum(math.log(max(LOG_EPS,p if y else 1-p)) for p,y in pairs)/n,
            "ece_10":sum(abs(s-o) for _,s,o in bins)/n}


def _cohort_calibration(events,model,market,split,min_sigmoid,min_isotonic):
    train,test=[],[]
    embargo=0
    for r in events:
        item=(r['probs'][model],r['probs'][market],r['outcome'])
        if r['final']<split:
            train.append(item)
        elif r['cutoff']>=split:
            test.append(item)
        else:
            embargo+=1
    tr=[(p,y) for p,_,y in train]
    result={'train_events':len(train),'holdout_events':len(test),'embargoed_events':embargo,
            'raw':metrics([(p,y) for p,_,y in test]),'market':metrics([(q,y) for _,q,y in test]),
            'sigmoid':{'status':'INSUFFICIENT_DATA'},'isotonic':{'status':'INSUFFICIENT_DATA'}}
    if test and len(tr)>=min_sigmoid and len({y for _,y in tr})==2:
        try:
            a,b=fit_sigmoid(tr)
            result['sigmoid']={'status':'RESEARCH_ONLY','slope':a,'intercept':b,
                               'holdout':metrics([(_sigmoid(a*_logit(p)+b),y) for p,_,y in test])}
        except ValueError as e:
            result['sigmoid']={'status':'FIT_FAILED','reason':str(e)}
    if test and len(tr)>=min_isotonic and len({y for _,y in tr})==2:
        blocks=fit_isotonic(tr)
        result['isotonic']={'status':'RESEARCH_ONLY','blocks':blocks,
                            'holdout':metrics([(isotonic_predict(blocks,p),y) for p,_,y in test])}
    return result


def evaluate(rows,model,market,split_utc,min_sigmoid=100,min_isotonic=500):
    """Train only on prior final releases, separately by exact source-version pair."""
    if (type(min_sigmoid) is not int or type(min_isotonic) is not int
            or min_sigmoid<2 or min_isotonic<min_sigmoid):
        raise ValueError("invalid training sample floors")
    names=[model,market]
    prepared=prepare_rows(rows,names)
    split=stamp(split_utc)
    report={}
    for sport in SPORTS:
        events=[r for r in prepared if r['sport']==sport]
        groups=version_groups(events,names)
        cohorts=[{'source_versions':dict(zip(names,key)),
                  **_cohort_calibration(group,model,market,split,min_sigmoid,min_isotonic)}
                 for key,group in sorted(groups.items())]
        if len(cohorts)==1:
            result={k:v for k,v in cohorts[0].items() if k!='source_versions'}
        elif not cohorts:
            result=_cohort_calibration([],model,market,split,min_sigmoid,min_isotonic)
        else:
            result={k:sum(x[k] for x in cohorts) for k in ('train_events','holdout_events','embargoed_events')}
            result.update(raw=None,market=None,sigmoid={'status':'WITHHELD_MIXED_SOURCE_VERSIONS'},
                          isotonic={'status':'WITHHELD_MIXED_SOURCE_VERSIONS'})
        result.update(input_events=len(events),missing_source_events=sum(len(r['provided'])!=2 for r in events),
                      push_events=sum(r['outcome'] is None for r in events),
                      unverified_outcome_basis_events=sum(r['outcome_unverified'] for r in events),
                      unverified_probability_basis_events=sum(bool(r['unverified']) for r in events),
                      pooled_status='WITHHELD_MIXED_SOURCE_VERSIONS' if len(cohorts)>1 else 'SINGLE_COHORT_RESEARCH_ONLY',
                      by_source_version=cohorts)
        report[sport]=result
    return {'split_utc':split_utc,'training_floors':{'sigmoid':min_sigmoid,'isotonic':min_isotonic},
            'sports':report,'source_authenticated':False,'wager_eligible':False,'stake_u':0}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("jsonl")
    p.add_argument("--model",required=True)
    p.add_argument("--market",required=True)
    p.add_argument("--split-utc",required=True)
    a=p.parse_args()
    with open(a.jsonl,encoding="utf-8") as f:
        rows=[json.loads(line) for line in f if line.strip()]
    print(json.dumps(evaluate(rows,a.model,a.market,a.split_utc),indent=2))


if __name__=="__main__":
    main()
