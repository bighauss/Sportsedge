import json
# (total, ott, t2g, app, arg, putt) hand-transcribed from sg_table_unknown_source.jpg
T={"Akshay Bhatia":(-1.01,-1.01,-.71,.13,.17,-.30),"Si Woo Kim":(.57,.04,1.00,.68,.28,-.43),
"Ryan Gerard":(1.18,.38,.97,.27,.32,.21),"Michael Brennan":(1.16,.64,.47,.21,-.37,.66),
"Sepp Straka":(-.70,-.19,.28,.17,.29,-.59),"Robert MacIntyre":(-1.23,-.28,-1.36,-.96,-.13,.14),
"J.J. Spaun":(.13,.38,.57,-.26,.45,-.44),"Jacob Bridgeman":(1.95,.26,.97,.60,.11,.98),
"Sam Burns":(.41,-.32,-.07,.47,-.22,.48),"Chris Gotterup":(.99,.47,.81,-.10,.44,.18),
"Rickie Fowler":(.46,.02,.20,.77,-.59,.26),"Keegan Bradley":(.97,.28,.98,.88,-.19,-.08),
"Justin Thomas":(.54,.34,.95,-.38,.99,-.41),"Tom Kim":(.75,.42,.68,.54,-.29,.06),
"Scottie Scheffler":(2.24,.40,1.64,1.03,.20,.60),"Xander Schauffele":(.49,.62,.47,.26,-.41,.02),
"Matt Fitzpatrick":(-.01,-.75,-.92,-.48,.31,.91),"Cameron Young":(-.18,.42,.06,-.50,.14,-.24),
"Hideki Matsuyama":(.07,.27,.87,.44,.15,-.80)}
json.dump(T,open('xtable.json','w'))
s=json.load(open('../repo/research/pga/hero_2026/artifacts/hero2026_snapshot_otis_20261203T042041Z.json'))
import sys; sys.path.insert(0,'../repo')
from research.pga.hero_2026 import build_snapshot as B
print(f"{'player':18s} xTot oTot(26) | xOTT o26 | xAPP o26 | xARG o26 | xPUT o26")
big=[]
for p in s['players']:
    if p['name'] not in T: continue
    pg=B.parse_page(open('../inputs/otis_raw/%s.html'%p['otis_slug']).read())
    r=[x for x in pg['seasons'] if x['season']=='2026'][0]
    o=[float(r[c]) for c in('sg_total','sg_off_the_tee','sg_approach','sg_around_green','sg_putting')]
    x=T[p['name']]; xs=[x[0],x[1],x[3],x[4],x[5]]
    d=[a-b for a,b in zip(xs,o)]
    print(f"{p['name']:18s} {xs[0]:5.2f} {o[0]:5.2f} | {xs[1]:5.2f} {o[1]:5.2f} | {xs[2]:5.2f} {o[2]:5.2f} | {xs[3]:5.2f} {o[3]:5.2f} | {xs[4]:5.2f} {o[4]:5.2f}")
    if abs(d[0])>0.75: big.append((p['name'],round(d[0],2)))
print('big total diffs >0.75:',big)
