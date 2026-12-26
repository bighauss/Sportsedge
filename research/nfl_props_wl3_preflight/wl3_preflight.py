"""Run before WL3 FORWARD, one regular season game per invocation. No network."""
import argparse, csv, hashlib, io, json, re
from pathlib import Path
from datetime import datetime

def stamp(t):
    d = datetime.fromisoformat(t.replace('Z','+00:00'))
    if not d.tzinfo:
        raise ValueError("TIMEZONE_REQUIRED")
    return d

def check(rows, game, starters, outs):
    matches = [r for r in rows if r['game_id']==game and r['game_type']=='REG']
    if len(matches)!=1:
        raise ValueError('AMBIGUOUS_OR_UNKNOWN_GAME')
    r = matches[0]
    listed = {r[s+'_team']:r[s+'_qb_id'] for s in ('away','home')}
    if len(listed)!=2 or not all(listed):
        raise ValueError('BAD_MATCHUP')
    for data in (starters,outs):
        if not isinstance(data,dict) or set(data)-set(listed):
            raise ValueError('BAD_TEAM_MAPPING')
    ids = set()
    inactive = set()
    def valid(x):
        return isinstance(x,str) and re.fullmatch(r'[0-9]{2}-[0-9]{7}',x)
    for team, fallback in listed.items():
        qb = starters.get(team,fallback)
        if not valid(qb) or qb in ids:
            raise ValueError('UNVERIFIED_OR_DUPLICATE_STARTER')
        ids.add(qb)
        group = outs.get(team,[])
        if not isinstance(group,list) or not all(valid(p) for p in group):
            raise ValueError('BAD_INACTIVE_LIST')
        if len(set(group))!=len(group) or inactive.intersection(group):
            raise ValueError('DUPLICATE_INACTIVE')
        inactive.update(group)
    if ids & inactive:
        raise ValueError('STARTER_LISTED_OUT')
    return dict(teams=len(ids),overrides=len(starters),inactive_lists=len(outs),inactive_count=len(inactive))

def unique(items):
    d = dict(items)
    if len(d)!=len(items):
        raise ValueError("DUPLICATE_JSON_KEY")
    return d

def main():
    a = argparse.ArgumentParser()
    for name in ('games','starters','outs'):
        a.add_argument('--'+name,required=name=='games')
        a.add_argument('--'+name+'-utc')
    for name in ('game','asof-utc','kickoff-utc'):
        a.add_argument('--'+name,required=True)
    x = a.parse_args()
    cutoff = stamp(x.asof_utc)
    if cutoff>=stamp(x.kickoff_utc):
        raise ValueError('RUN_TOO_LATE')
    hashes = {}
    def load(name):
        path = getattr(x,name)
        if path is None:
            return {}
        t = getattr(x,name+'_utc')
        if not t or stamp(t)>cutoff:
            raise ValueError('MISSING_OR_FUTURE_CAPTURE')
        b = Path(path).read_bytes()
        hashes[name] = hashlib.sha256(b).hexdigest()
        s = b.decode('utf-8-sig')
        return csv.DictReader(io.StringIO(s)) if name=='games' else json.loads(s,object_pairs_hook=unique)
    stats = check(load('games'),x.game,load('starters'),load('outs'))
    print(json.dumps(dict(status='IDENTITY_CHECK_ONLY',sha256=hashes,**stats)))

if __name__=='__main__':
    main()
