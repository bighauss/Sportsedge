"""Normalize raw ESPN scoreboard + core odds into one JSONL row per completed game.
Live-odds providers (ESPN 'Live Odds' ids 59, 200) are EXCLUDED: they can be in-game prices (future information)."""
import json, glob, os
from datetime import datetime, timedelta
R=__import__("os").environ.get("CBB_ESPN_RAW","/workspace/cbb_audit_grok/espn_raw")
PREGAME={'100':'DraftKings','58':'ESPN BET'}
def am(x):
    try: return float(str(x['american']).replace('+',''))
    except Exception: return None
def season(d):
    return d.year if d.month<7 else d.year+1
rows={}
for f in sorted(glob.glob(f'{R}/sb/*.json')):
    for e in json.load(open(f)).get('events',[]):
        c=e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t={x['homeAway']:x for x in c['competitors']}
        if set(t)!={'home','away'}: continue
        ls={k:[float(p.get('value',0)) for p in t[k].get('linescores',[])] for k in t}
        when=datetime.strptime(e['date'],'%Y-%m-%dT%H:%MZ')
        r=dict(id=e['id'],utc=e['date'],day=str((when-timedelta(hours=6)).date()),season=season(when),
               neutral=bool(c.get('neutralSite')),conf=bool(c.get('conferenceCompetition')),
               season_type=e.get('season',{}).get('type'),
               home=t['home']['id'],away=t['away']['id'],hs=int(t['home']['score']),as_=int(t['away']['score']),
               periods=max(len(ls['home']),len(ls['away'])),
               h1_home=ls['home'][0] if ls['home'] else None,h1_away=ls['away'][0] if ls['away'] else None,
               d1_home=t['home']['team'].get('id') is not None, odds={})
        rows[r['id']]=r
for i,r in rows.items():
    p=f'{R}/odds/{i}.json'
    if not os.path.exists(p): continue
    for it in json.load(open(p)).get('items',[]):
        pid=it['provider']['id']
        if pid not in PREGAME: continue
        h,a=it.get('homeTeamOdds',{}),it.get('awayTeamOdds',{})
        o=dict(book=PREGAME[pid])
        for ph in ('open','close'):
            hc,ac,tc=h.get(ph,{}),a.get(ph,{}),it.get(ph,{})
            o[ph]=dict(spread_home=am(hc['pointSpread']) if 'pointSpread' in hc else None,
                       spread_home_price=am(hc['spread']) if 'spread' in hc else None,
                       spread_away_price=am(ac['spread']) if 'spread' in ac else None,
                       ml_home=am(hc['moneyLine']) if 'moneyLine' in hc else None,
                       ml_away=am(ac['moneyLine']) if 'moneyLine' in ac else None,
                       total=am(tc['total']) if 'total' in tc else None,
                       over_price=am(tc['over']) if 'over' in tc else None,
                       under_price=am(tc['under']) if 'under' in tc else None)
        r['odds'][o['book']]=o
with open('/workspace/cbb_audit_grok/games_espn.jsonl','w') as f:
    for r in sorted(rows.values(),key=lambda r:(r['utc'],r['id'])): f.write(json.dumps(r)+'\n')
import collections
c=collections.Counter((r['season'],b,o['close']['total'] is not None, o['close']['spread_home'] is not None) for r in rows.values() for b,o in r['odds'].items())
print(len(rows)); [print(k,v) for k,v in sorted(c.items())]
print(collections.Counter((r['season'],r['periods']) for r in rows.values()))
print(collections.Counter((r['season'],r['season_type']) for r in rows.values()))
