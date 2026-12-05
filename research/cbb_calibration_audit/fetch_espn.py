"""Fetch ESPN public scoreboard (linescores) + ESPN core odds (DraftKings provider 100 and any others) per game.
Raw responses are stored verbatim; no values are derived from later information."""
import json, os, sys, time, urllib.request, concurrent.futures as cf
from datetime import date, timedelta
B='https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball'
C='https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball'
R=__import__("os").environ.get("CBB_ESPN_RAW","/workspace/cbb_audit_grok/espn_raw")
def get(u):
    for k in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30))
        except Exception as e:
            err=e; time.sleep(1+2*k)
    return {'_error':str(err)}
def day(d):
    p=f'{R}/sb/{d}.json'
    if not os.path.exists(p):
        x=get(f'{B}/scoreboard?dates={d}&groups=50&limit=500')
        if '_error' in x: return []
        json.dump(x,open(p,'w'))
    x=json.load(open(p)); return [e['id'] for e in x.get('events',[])]
def odds(i):
    p=f'{R}/odds/{i}.json'
    if os.path.exists(p): return
    x=get(f'{C}/events/{i}/competitions/{i}/odds')
    if '_error' not in x: json.dump(x,open(p,'w'))
os.makedirs(f'{R}/sb',exist_ok=True); os.makedirs(f'{R}/odds',exist_ok=True)
spans=[(date(2024,11,4),date(2025,3,16)),(date(2025,11,3),date(2026,3,15)),(date(2026,11,2),date(2026,12,1))]
days=[s+timedelta(n) for s,e in spans for n in range((e-s).days+1)]
with cf.ThreadPoolExecutor(6) as ex: ids=[i for L in ex.map(lambda d: day(d.strftime('%Y%m%d')),days) for i in L]
print('days',len(days),'events',len(ids),flush=True)
with cf.ThreadPoolExecutor(8) as ex: list(ex.map(odds,ids))
print('odds files',len(os.listdir(f'{R}/odds')))
