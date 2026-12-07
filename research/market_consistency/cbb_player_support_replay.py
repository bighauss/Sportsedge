"""Reproduce CBB player physical-support failures from the frozen Dec 7 bundle.

No private data is embedded. Optional --priced points to the original priced CSV
for a read-only marginal ordering control. Synthetic historical fixture has
valid individual box scores; deliberately high older team minutes to expose
chronological selection. Never reads live/future data.
"""
import argparse
from collections import defaultdict
from datetime import date,timedelta
import csv
import hashlib
import importlib
import itertools
import json
from pathlib import Path
import sys
import numpy as np

EXPECTED={"cbb_players.py":"7d8d742b1711c04881536864c9e8b48d2517024a4a30fb0e6257319395d213a4",
          "objects.py":"a4a03591814be28c7ff2c4b69d4534039ece04621fa650363700245b34b35855"}


def marginal_control(path):
    d=defaultdict(list)
    stats={"Points","Rebounds","Assists","Threes","Points+Assists",
           "Points+Rebounds","Points+Rebounds+Assists"}
    with open(path,newline="") as f:
        for x in csv.DictReader(f):
            if x["player"] and x["market"] in stats:
                d[x["player"]].append((x["market"],int(x["line"][:-1]),float(x["model_p"])))
    tested=viol=0
    for rows in d.values():
        for (ma,ta,pa),(mb,tb,pb) in itertools.permutations(rows,2):
            if ((ma!="Threes" and mb!="Threes" and set(ma.split("+"))>=set(mb.split("+")) and ta<=tb)
                or (ma!="Threes" and "Points" in ma.split("+") and mb=="Threes" and ta<=3*tb)
                or (ma==mb=="Threes" and ta<tb)):
                if ma==mb and ta==tb: continue
                tested+=1
                viol+=int(pa+.00011<pb)
    return {"comparisons":tested,"violations":viol,"rounded_marginals_only":True}


def replay(bundle):
    hashes={n:hashlib.sha256((bundle/"engine"/n).read_bytes()).hexdigest() for n in EXPECTED}
    if hashes!=EXPECTED: raise ValueError("not the reviewed frozen source")
    sys.path.insert(0,str(bundle))
    mod=importlib.import_module("engine.cbb_players")
    if Path(mod.__file__).resolve()!=(bundle/"engine"/"cbb_players.py").resolve():
        raise ValueError("wrong imported engine")
    logs={}
    for i in range(8):
        logs[str(i)]=[dict(date=(date(2026,11,1)+timedelta(days=j)).isoformat(),
            game_id=str(j),player=str(i),team="T",opponent="X",
            minutes=(30 if i<5 else 25) if j<10 else 25,
            points=10,fg3m=1,rebounds=3,assists=2,steals=1,blocks=1,turnovers=1)
            for j in range(20)]
    as_of="2026-12-07"
    _,sims,context=mod.project_team_players("T",{str(i):str(i) for i in range(8)},
        logs,as_of,rng=np.random.default_rng(99),n_sims=50000)
    team_minutes=sum(x["minutes"] for x in sims.values())
    invalid=int(sum((x["points"]<3*x["fg3m"]).sum() for x in sims.values()))
    return {"source_sha256":hashes,"synthetic":True,"latest_10_true_team_minutes":200,
            "model_expected_team_minutes":context["expected_team_minutes"],
            "sim_team_minutes_min_max":[float(team_minutes.min()),float(team_minutes.max())],
            "exact_regulation_minutes_draws":int(np.count_nonzero(np.isclose(team_minutes,200,rtol=0,atol=1e-8))),
            "player_draws":len(sims)*50000,"points_below_three_times_made_threes":invalid}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle",type=Path,required=True)
    ap.add_argument("--priced",type=Path)
    a=ap.parse_args()
    r=replay(a.bundle.resolve())
    if a.priced: r["card_marginal_control"]=marginal_control(a.priced)
    print(json.dumps(r,indent=2))
    sys.exit(0 if r["latest_10_true_team_minutes"]==r["model_expected_team_minutes"]
             and r["exact_regulation_minutes_draws"]==50000
             and not r["points_below_three_times_made_threes"] else 1)
