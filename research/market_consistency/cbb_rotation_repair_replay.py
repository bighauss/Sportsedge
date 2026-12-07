"""Reproduce and structurally repair the frozen CBB synthetic rotation fixture."""
import argparse, json
from datetime import date,timedelta
from pathlib import Path
import numpy as np
from cbb_player_support_replay import replay
from cbb_rotation_scoring_candidate import reconcile_minutes,allocate_scoring
from player_support_contract import cbb_team


def compare(bundle):
    baseline=replay(bundle) # verifies both frozen source hashes
    from engine import cbb_players as mod
    logs={str(i):[dict(date=(date(2026,11,1)+timedelta(days=j)).isoformat(),
        game_id=str(j),player=str(i),team="T",opponent="X",
        minutes=(30 if i<5 else 25) if j<10 else 25,
        points=10,fg3m=1,rebounds=3,assists=2,steals=1,blocks=1,turnovers=1)
        for j in range(20)] for i in range(8)}
    n=50000
    _,sims,_=mod.project_team_players("T",{str(i):str(i) for i in range(8)},logs,
        "2026-12-07",rng=np.random.default_rng(99),n_sims=n)
    raw=np.column_stack([sims[str(i)]["minutes"] for i in range(8)])
    ot=np.zeros(n,dtype=int)
    minutes=reconcile_minutes(raw,np.ones_like(raw,dtype=bool),ot)
    score=np.full(n,80)
    scoring=allocate_scoring(minutes,score,np.full(n,23),np.full(n,8),
        np.full(n,10),np.ones((8,3)),np.random.default_rng(100))
    players={str(i):{"minutes":minutes[:,i],"points":scoring["points"][:,i],
        "fg3m":scoring["fg3m"][:,i]} for i in range(8)}
    check=cbb_team(players.keys(),players,score,ot)
    return {"baseline":baseline,"synthetic_inputs_only":True,
        "candidate":{"draws":n,"team_minutes_min_max":[float(minutes.sum(axis=1).min()),float(minutes.sum(axis=1).max())],
        "exact_minutes_draws":int(np.isclose(minutes.sum(axis=1),200,rtol=0,atol=1e-8).sum()),
        "exact_score_draws":int((scoring["points"].sum(axis=1)==score).sum()),
        "points_below_three_times_made_threes":int((scoring["points"]<3*scoring["fg3m"]).sum()),
        "support_pass":bool(check["pass"])}}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle",type=Path,required=True)
    r=compare(ap.parse_args().bundle.resolve())
    print(json.dumps(r,indent=2))
    raise SystemExit(0 if r["candidate"]["support_pass"] else 1)
