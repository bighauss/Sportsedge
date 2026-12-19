import math
import grade_cli as G


def test_score_counts_and_logloss():
    rows = [dict(p_over="0.6", p_under="0.4", over_price="-110", under_price="-110")] * 3
    s = G.score(rows, ["OVER", "UNDER", "PLAYER_NOT_IN_ESPN_BOX"])
    assert s["counts"] == {"OVER": 1, "UNDER": 1, "PUSH": 0, "held": 1} and s["graded"] == 2
    assert abs(s["logloss_dk_novig"] - math.log(2)) < 1e-5
    assert abs(s["logloss_u1"] - (-(math.log(.6) + math.log(.4)) / 2)) < 1e-5


def test_holds_never_scored():
    rows = [dict(p_over="0.9", p_under="0.1", over_price="+100", under_price="-120")]
    s = G.score(rows, ["NO_GRADER:anytime_td"])
    assert s["graded"] == 0 and s["logloss_u1"] is None and s["u1_minus_dk"] is None
