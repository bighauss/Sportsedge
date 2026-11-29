"""Inactives fast-path: drop props for OUT players, hold unders on teammates whose usage rises.
usage: python inactives_fastpath.py layer.json inactives.json out.json
inactives.json: [{"player":"Name","team":"SEA","pos":"WR"}]"""
import json,sys
L=json.load(open(sys.argv[1]));I=json.load(open(sys.argv[2]))
out_names={i['player'] for i in I};out_by=lambda t,p:[i for i in I if i['team']==t and i['pos']==p]
keep=[];dropped=[];bumped=[]
for q in L['all']:
    if q['player'] in out_names: dropped.append(q['player']);continue
    if any(out_by(q['team'],p) for p in ('WR','TE','RB')) and q['side'] in('Under','No'):
        q['flag']='TEAMMATE_OUT_usage_up_check';bumped.append(q['player'])
    keep.append(q)
keep=[q for q in keep if q['ev_adj']>0.02 and q['agrees'] and not q.get('flag')]
keep.sort(key=lambda q:-q['ev_adj'])
json.dump(dict(L,props=keep),open(sys.argv[3],'w'),default=str)
print('dropped',sorted(set(dropped)),'flagged unders',len(bumped),'card props',len(keep))
