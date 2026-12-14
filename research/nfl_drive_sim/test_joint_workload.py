import pytest

from research.nfl_drive_sim.drive_opportunities import Event
from research.nfl_drive_sim.joint_workload import run, Team
from research.nfl_usage_props.inactive_allocation import Share

HOME, OUT, AWAY = "00-0031200", "00-0031201", "00-0031202"
TIMES = dict(observed_utc="2026-12-20T23:00:00Z",
             cutoff_utc="2026-12-21T01:00:00Z", kickoff_utc="2026-12-21T01:15:00Z")
TEAMS = (Team((Share(HOME,"WR","ACTIVE",(2,0,0,0)), Share(OUT,"WR","INACTIVE",(1,0,0,0))),
              (3,0,0,0), frozenset((HOME,OUT))),
         Team((Share(AWAY,"RB","ACTIVE",(0,2,0,0)),), (0,2,0,0), frozenset((AWAY,))))
A=("game","A",1)
B=("game","B",2)
TAPES={A:(Event(1,attempts=1,targets=1,offense_points=7,terminal="TD"),),
       B:(Event(1,carries=1,terminal="PUNT"),)}
TRACE=[dict(source=A,team_index=0,effective_elapsed=5,category="TD",offense_points=7,opponent_points=0),
       dict(source=B,team_index=1,effective_elapsed=5,category="PUNT",offense_points=0,opponent_points=0)]
OFFERS=[(HOME,"targets",1), (OUT,"targets",0.5), (AWAY,"carries",0.5)]


def test_exact_push_and_discrete_conservation():
    r=run([(TRACE,(7,0))],TAPES,TEAMS,OFFERS,seed=62,**TIMES)
    assert r["counts"] == [(0,1,0),None,(1,0,0)]
    assert r["draws"]==1


def test_incomplete_batch_cannot_price_selected_draws():
    with pytest.raises(ValueError,match="SCORE_MISMATCH"):
        run([(TRACE,(7,0)),(TRACE,(0,7))],TAPES,TEAMS,OFFERS,seed=62,**TIMES)
    with pytest.raises(ValueError,match="MISSING_VERIFIED_PLAY_TAPE"):
        run([(TRACE,(7,0))],{},TEAMS,OFFERS,seed=62,**TIMES)


def test_no_supported_pool_means_no_invented_player_split():
    changed=(Team((Share(HOME,"WR","ACTIVE",(0,0,0,0)),), (0,0,0,0), frozenset((HOME,))), TEAMS[1])
    with pytest.raises(ValueError,match="NO_BASELINE_TEAM_POOL"):
        run([(TRACE,(7,0))],TAPES,changed,OFFERS[:1],seed=0,**TIMES)
