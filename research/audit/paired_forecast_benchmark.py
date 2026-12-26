"""Research-only paired binary forecast benchmark; no trading or stake logic.

Input JSONL: one home-win row per canonical event, with sport, event_id,
start_utc, outcome_utc, outcome (0/1), and forecasts mapping name to
{p, observed_utc}. All forecasts must precede the specified cutoff_utc,
which must precede kickoff. Source identity and settlement are caller claims.
"""
import argparse
import json
import math
from datetime import datetime
from collections import defaultdict

LOG_EPS = 1e-15
SPORTS = ("NFL","CFB","CBB")


def stamp(s):
    if not isinstance(s,str) or not s.strip():
        raise ValueError('timestamp required')
    dt = datetime.fromisoformat(s.strip().replace('Z', '+00:00'))
    if dt.utcoffset() is None:
        raise ValueError('timezone required')
    return dt


def _probability(value):
    if type(value) not in (int,float):
        raise ValueError('invalid probability')
    try:
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError('invalid probability')
    except OverflowError:
        raise ValueError('invalid probability') from None
    return float(value)


def prepare_rows(rows, names):
    if (len(names)<2 or any(not isinstance(n,str) or not n.strip() or n!=n.strip() for n in names)
            or len(set(names))!=len(names)):
        raise ValueError('at least two distinct forecast names required')
    seen, prepared = set(), []
    for row in rows:
        sport, eid = row['sport'], row['event_id']
        if sport not in SPORTS or not isinstance(eid,str) or not eid.strip():
            raise ValueError('invalid or duplicate event')
        eid=eid.strip()
        if (sport,eid) in seen:
            raise ValueError('invalid or duplicate event')
        seen.add((sport,eid))
        cutoff,start,final=map(stamp,(row['cutoff_utc'],row['start_utc'],row['outcome_utc']))
        y=row['outcome']
        basis=row.get('outcome_basis')
        if basis not in (None,'decided_or_push'):
            raise ValueError('invalid outcome basis')
        push=y=='P' and basis=='decided_or_push'
        if not cutoff < start < final or (not push and (type(y) is not int or y not in (0,1))):
            raise ValueError('invalid timing or binary outcome')
        outcome_unverified=sport=='NFL' and basis!='decided_or_push'
        probs,versions,provided,unverified,missing_clocks = {},{},set(),set(),set()
        for name in names:
            f=row['forecasts'].get(name)
            if f is None:
                continue
            provided.add(name)
            p=_probability(f['p'])
            observed=stamp(f['observed_utc'])
            if observed>cutoff:
                raise ValueError('late forecast')
            if f.get('fitted_until_utc') and stamp(f['fitted_until_utc'])>=observed:
                raise ValueError('future fit for forecast')
            for clock in ('feature_available_utc','source_published_utc'):
                if f.get(clock) and stamp(f[clock])>observed:
                    raise ValueError('future source for forecast')
            if not (f.get('feature_available_utc') or f.get('source_published_utc')):
                missing_clocks.add(name)
            version=f.get('model_sha256')
            if version is not None and (not isinstance(version,str) or len(version)!=64
                                        or any(c not in '0123456789abcdef' for c in version)):
                raise ValueError('invalid model version hash')
            versions[name]=version or ''
            pb=f.get('probability_basis')
            if pb not in (None,'conditional_on_decision','unconditional_win'):
                raise ValueError('invalid probability basis')
            push_p=_probability(f['p_push']) if f.get('p_push') is not None else None
            if push_p==1:
                raise ValueError('no decision probability')
            potential_push = sport=='NFL' or basis=='decided_or_push' or push or (push_p not in (None,0))
            if pb=='unconditional_win':
                if push_p is None and potential_push:
                    unverified.add(name);continue
                if push_p is not None:
                    if p+push_p>1:
                        raise ValueError('invalid win and push probability mass')
                    p=min(1.,p/(1-push_p))
            elif pb is None and potential_push:
                unverified.add(name);continue
            probs[name]=p
        prepared.append(dict(sport=sport,event_id=eid,cutoff=cutoff,final=final,outcome=None if push else y,
                             probs=probs,versions=versions,provided=provided,
                             unverified=unverified,missing_clocks=missing_clocks,outcome_unverified=outcome_unverified))
    return sorted(prepared,key=lambda r:(r['sport'],r['cutoff'],r['event_id']))


def score_rows(events,names):
    n=len(events)
    return {name:({'brier':sum((r['probs'][name]-r['outcome'])**2 for r in events)/n,
                   'log_loss':-sum(math.log(max(LOG_EPS,r['probs'][name] if r['outcome']
                                                else 1-r['probs'][name])) for r in events)/n}
                  if n else None) for name in names}


def version_groups(events,names):
    groups=defaultdict(list)
    for r in events:
        if r['outcome'] is not None and not r['outcome_unverified'] and len(r['probs'])==len(names):
            groups[tuple(r['versions'][name] for name in names)].append(r)
    return groups


def benchmark(rows,names):
    prepared=prepare_rows(rows,names)
    report={}
    for sport in SPORTS:
        events=[r for r in prepared if r['sport']==sport]
        groups=version_groups(events,names)
        paired=sum(map(len,groups.values()))
        cohorts=[{'source_versions':dict(zip(names,key)),'paired_events':len(group),
                  'scores':score_rows(group,names)} for key,group in sorted(groups.items())]
        report[sport]={'input_events':len(events),'paired_events':paired,
                       'push_events':sum(r['outcome'] is None for r in events),
                       'unverified_outcome_basis_events':sum(r['outcome_unverified'] for r in events),
                       'missing_by_source':{name:sum(name not in r['provided'] for r in events) for name in names},
                       'unpinned_version_by_source':{name:sum(name in r['provided'] and not r['versions'].get(name) for r in events) for name in names},
                       'missing_release_clock_by_source':{name:sum(name in r['missing_clocks'] for r in events) for name in names},
                       'unverified_probability_basis_by_source':{name:sum(name in r['unverified'] for r in events) for name in names},
                       'scores':cohorts[0]['scores'] if len(cohorts)==1 else score_rows([],names),
                       'pooled_status':'WITHHELD_MIXED_SOURCE_VERSIONS' if len(cohorts)>1 else 'SINGLE_COHORT_RESEARCH_ONLY',
                       'by_source_version':cohorts}
    return {'sports':report,'source_authenticated':False,'wager_eligible':False,'stake_u':0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jsonl')
    parser.add_argument('names', nargs='+')
    args = parser.parse_args()
    with open(args.jsonl, encoding='utf-8') as f:
        rows = [json.loads(line) for line in f if line.strip()]
    print(json.dumps(benchmark(rows, args.names), indent=2))


if __name__ == '__main__':
    main()
