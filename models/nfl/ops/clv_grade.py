"""CLV + grading for every saved row (games + props). PAPER.
usage:
  python clv_grade.py close  record.csv closing.json   # adds close_odds, clv_pct (no-vig vs no-vig)
  python clv_grade.py grade  record.csv results.json   # adds result W/L/P, units at 1u flat
closing.json: {"row_id": {"odds": -115, "opp_odds": -105}}
results.json: {"row_id": {"stat": 54}}  or games {"row_id": {"home": 24, "away": 17}}"""
import csv,json,sys
def imp(o): o=float(o); return 100/(o+100) if o>0 else -o/(-o+100)
def novig(a,b): pa,pb=imp(a),imp(b); return pa/(pa+pb)
def dec(o): o=float(o); return 1+(o/100 if o>0 else 100/-o)
def settle(r,res):
    side,line=r['side'],r.get('line') or ''
    if 'stat' in res:
        v=float(res['stat'])
        if r['market']=='Anytime TD': return 'W' if (v>=1)==(side=='Yes') else 'L'
        L=float(line)
        if v==L: return 'P'
        return 'W' if (v>L)==(side=='Over') else 'L'
    h,a=float(res['home']),float(res['away'])
    m=r['market'].replace('1H ','')
    if m=='Total':
        t=h+a;L=float(line)
        return 'P' if t==L else ('W' if (t>L)==(side=='Over') else 'L')
    mar=(h-a) if r['team_is_home']=='1' else (a-h)
    if m=='ML': return 'W' if mar>0 else ('P' if mar==0 else 'L')
    x=mar+float(line); return 'P' if x==0 else ('W' if x>0 else 'L')
mode,rec,src=sys.argv[1:4];rows=list(csv.DictReader(open(rec)));J=json.load(open(src))
for r in rows:
    j=J.get(r['row_id'])
    if not j: continue
    if mode=='close':
        r['close_odds']=j['odds']
        if j.get('opp_odds') and r.get('opp_odds'):
            r['clv_pct']=round(100*(novig(j['odds'],j['opp_odds'])-novig(r['odds'],r['opp_odds'])),2)
    else:
        r['result']=settle(r,j);r['units']={'W':round(dec(r['odds'])-1,3),'L':-1,'P':0}[r['result']]
keys=list(dict.fromkeys(k for r in rows for k in r))
w=csv.DictWriter(open(rec,'w'),keys);w.writeheader();w.writerows(rows)
g=[r for r in rows if r.get('result')];print('graded',len(g),'W',sum(r['result']=='W' for r in g),'L',sum(r['result']=='L' for r in g),'units',round(sum(float(r['units']) for r in g),2))
c=[float(r['clv_pct']) for r in rows if r.get('clv_pct')];print('CLV rows',len(c),'avg',round(sum(c)/len(c),2) if c else None)
