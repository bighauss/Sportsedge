import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edge_audit as A  # noqa: E402


def sim(h, a):
    return {"pts": [[h, 0, 0, 0, 0], [a, 0, 0, 0, 0]]}


def test_spread_sides_push_and_novig():
    g = {"final": (24, 21)}
    sims = [sim(24, 20), sim(20, 24), sim(24, 21), sim(30, 10)]
    mk = {"market": "spread", "line": 3.0, "price_home": -110, "price_away": -110}
    home, away = A.side_rows(g, sims, mk)
    assert home[1] == 0.5 and home[5] == 0.25 and away[1] == 0.25  # >3: 2 of 4; ==3: 1 of 4
    assert abs(home[2] - 0.5) < 1e-9
    assert home[4] is None and away[4] is None  # 24-21 pushes at 3


def test_total_result_and_buckets():
    g = {"final": (30, 20)}
    sims = [sim(30, 20)] * 3 + [sim(10, 10)]
    over, under = A.side_rows(g, sims, {"market": "total", "line": 44.5, "price_over": -110, "price_under": -110})
    assert over[4] is True and under[4] is False and over[1] == 0.75
    rows = [{"edge": 0.25, "model_p": 0.75, "market_p": 0.5, "price": -110, "won": True},
            {"edge": 0.25, "model_p": 0.75, "market_p": 0.5, "price": -110, "won": False}]
    top = [b for b in A.summarize(rows) if b["edge_bucket"] == "0.15-1.00"][0]
    assert top["n"] == 2 and top["actual_win_rate"] == 0.5 and abs(top["roi_per_bet"] - (-0.0455)) < 1e-3
