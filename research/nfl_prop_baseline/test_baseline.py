import csv, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline as B  # noqa: E402


def _summary(tmp, completed=True):
    ath = lambda n: {"athlete": {"displayName": n}}
    d = {"header": {"competitions": [{"status": {"type": {"completed": completed}}, "competitors": [
            {"homeAway": "home", "team": {"name": "Rams"}}, {"homeAway": "away", "team": {"name": "Chiefs"}}]}]},
         "boxscore": {"players": [{"statistics": [
             {"name": "passing", "labels": ["C/ATT", "YDS", "TD"], "athletes": [dict(ath("Patrick Mahomes"), stats=["28/43", "315", "0"])]},
             {"name": "rushing", "labels": ["CAR", "YDS", "TD"], "athletes": [dict(ath("Isiah Pacheco"), stats=["12", "50", "1"])]},
             {"name": "receiving", "labels": ["REC", "YDS", "TD"], "athletes": [dict(ath("Travis Kelce"), stats=["5", "60", "0"])]}]}]}}
    p = tmp / "sum_1.json"; p.write_text(json.dumps(d)); return tmp


def _cap(tmp, rows):
    p = tmp / "cap.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"])
        w.writeheader(); [w.writerow(dict(dict(team="KC", game="KC Chiefs @ LA Rams", capture_time_ct="x"), **r)) for r in rows]
    return p


def test_statuses_and_outcomes(tmp_path):
    _summary(tmp_path)
    cap = _cap(tmp_path, [
        dict(player="Patrick Mahomes", market="Passing Yards", line="299.5", over_price="-110", under_price="-110"),
        dict(player="Patrick Mahomes", market="Completions", line="28", over_price="-110", under_price="-110"),
        dict(player="Isiah Pacheco", market="Anytime TD", line="", over_price="+120", under_price="-150"),
        dict(player="Isiah Pacheco", market="Receptions", line="0.5", over_price="-110", under_price="-110"),
        dict(player="Travis Kelce", market="Rush + Rec Yards", line="59.5", over_price="-110", under_price="-110"),
        dict(player="Travis Kelce", market="Receptions", line="5.5", over_price="-110", under_price=""),
        dict(player="Rashee Rice", market="Receptions", line="4.5", over_price="-110", under_price="-110"),
    ])
    rows = B.grade_rows([cap], tmp_path)
    st = [(r["player"], r["market"], r["status"], r.get("y")) for r in rows]
    assert st == [("Patrick Mahomes", "Passing Yards", "GRADED", 1.0),
                  ("Patrick Mahomes", "Completions", "PUSH", None),
                  ("Isiah Pacheco", "Anytime TD", "GRADED", 1.0),
                  ("Isiah Pacheco", "Receptions", "GRADED", 0.0),   # in the box (rushing), no catch recorded
                  ("Travis Kelce", "Rush + Rec Yards", "GRADED", 1.0),
                  ("Travis Kelce", "Receptions", "NO_PRICE_NOT_TWO_SIDED", None),
                  ("Rashee Rice", "Receptions", "UNRESOLVED_NOT_IN_BOX", None)]  # never assumed 0
    assert abs(rows[0]["p_market"] - 0.5) < 1e-9


def test_not_final_is_not_graded(tmp_path):
    _summary(tmp_path, completed=False)
    cap = _cap(tmp_path, [dict(player="Patrick Mahomes", market="Passing Yards", line="299.5", over_price="-110", under_price="-110")])
    assert B.grade_rows([cap], tmp_path)[0]["status"] == "NO_FINAL"


def test_model_pairing_is_on_same_rows(tmp_path):
    _summary(tmp_path)
    cap = _cap(tmp_path, [dict(player="Patrick Mahomes", market="Passing Yards", line="299.5", over_price="-110", under_price="-110")])
    rows = B.grade_rows([cap], tmp_path)
    r = B.report(rows, [dict(game="KC Chiefs @ LA Rams", player="Patrick Mahomes", market="Passing Yards", line="299.5", p_over=0.7),
                        dict(game="KC Chiefs @ LA Rams", player="Nobody", market="Passing Yards", line="1.5", p_over=0.9)])
    m = r["model_vs_market"]
    assert m["n"] == 1 and m["unmatched_graded"] == 0 and abs(m["brier_model"] - 0.09) < 1e-9
    assert m["diff_ci95_game_clustered"] == "WITHHELD_FEWER_THAN_5_GAMES"
