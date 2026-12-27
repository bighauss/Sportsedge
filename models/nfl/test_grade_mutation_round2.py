"""Grading lines that could be broken without a test noticing (mutation check, Dec 26 2026). Synthetic only."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_runit as G  # noqa: E402
from test_grade_runit import BOX, SB, event, row  # noqa: E402

FIN = G.finals(SB)            # WAS 24 (10, 7, 0, 7) at LA 20 (3, 3, 7, 7)


@pytest.mark.parametrize("sel,market,want", [
    ("WAS TT Over 23.5", "Team Total", "WIN"), ("WAS TT Over 24.5", "Team Total", "LOSS"),
    ("WAS TT Under 24.5", "Team Total", "WIN"), ("WAS TT Under 23.5", "Team Total", "LOSS"),
    ("LA TT Under 20", "Team Total", "PUSH"), ("LA TT Over 19.5", "Team Total", "WIN"),
    ("1H WAS TT Over 16.5", "1H Team Total", "WIN"), ("1H LA TT Under 5.5", "1H Team Total", "LOSS")])
def test_team_totals_grade_on_that_teams_own_points(sel, market, want):
    assert G.settle(row(sel, market), FIN)[0] == want


@pytest.mark.parametrize("sel,market", [
    ("NYJ TT Over 0.5", "Team Total"), ("WAS Over 0.5", "Team Total"), ("Over", "Total"), ("Over forty", "Total"),
    ("NYJ ML", "Moneyline"), ("WAS", "Moneyline"), ("WAS ML", "Spread"), ("WAS ML", "Winning Margin"),
    ("WAS -3.5", "Moneyline"), ("WAS -3.5 alt", "Spread"), ("WAS 3.5", "Spread"), ("WAS +3.5", "Handicap 3-way")])
def test_a_pick_that_does_not_read_cleanly_is_no_result(sel, market):
    assert G.settle(row(sel, market), FIN) == ("NO_RESULT", "UNPARSED_SELECTION")


def test_one_missing_final_score_is_no_result():
    for side in ("a", "h"):
        fin = {"WAS@LA": dict(FIN["WAS@LA"], **{side: None})}
        assert G.settle(row("WAS ML", "Moneyline"), fin) == ("NO_RESULT", "FINAL_SCORE_MISSING")


def test_props_without_boxes_or_a_readable_line():
    assert G.settle(row("Pat Passer 200+ Pass Yds", "Pass Yds", kind="prop"), FIN) == ("NO_RESULT", "NO_BOX_SCORE")
    assert G.settle(row("Pat Passer Pass Yds", "Pass Yds", kind="prop"), FIN, {}) == ("NO_RESULT", "UNSUPPORTED_PROP")


def test_units_at_plus_and_minus_prices():
    assert [G.units(o, "WIN") for o in (150, 100, -100, -200)] == [1.5, 1.0, 1.0, 0.5]
    assert [G.units(150, r) for r in ("LOSS", "PUSH", "NO_RESULT")] == [-1.0, 0.0, 0.0]


def test_a_two_period_game_that_adds_up_has_a_first_half():
    fin = G.finals({"events": [event("9", ("AAA", "away", 7, [7, 0]), ("BBB", "home", 3, [0, 3]))]})
    assert (fin["AAA@BBB"]["a1"], fin["AAA@BBB"]["h1"]) == (7, 3)


def test_the_seventh_day_counts_the_eighth_does_not_and_a_naive_run_clock_is_refused():
    asof = dt.date(2026, 11, 1)
    assert G._this_run({"date": "2026-11-08T18:00Z"}, asof) and not G._this_run({"date": "2026-11-09T18:00Z"}, asof)
    assert G._this_run({"date": "not a date"}, asof) is False
    with pytest.raises(ValueError, match="no timezone"):
        G.finals({"events": []}, asof_utc="2026-11-01T18:00:00")


def test_a_run_folder_is_graded_with_its_box_scores_and_top_ten(tmp_path):
    prop = dict(row("Pat Passer 200+ Pass Yds", "Pass Yds", odds=120, kind="prop"), experimental_rank=1)
    leans = [dict(row("WAS ML" if i < 11 else "LA ML", "Moneyline", odds=150), second_opinion_rank=i) for i in range(12, 0, -1)]
    (tmp_path / "experimental_card.json").write_text(json.dumps({"plays": [prop], "withheld": []}))
    (tmp_path / "ledger.jsonl").write_text("\n".join(map(json.dumps, leans)))
    out = G.grade_dir(tmp_path, SB, [BOX])
    assert (out["experimental_plays"][0]["result"], out["experimental_plays"][0]["units"]) == ("WIN", 1.2)
    assert out["summary"]["experimental"] == dict(W=1, L=0, P=0, NO_RESULT=0, n=1, units=1.2)
    assert out["summary"]["second_opinion_top10"] == dict(W=10, L=0, P=0, NO_RESULT=0, n=10, units=15.0)
    assert out["summary"]["second_opinion_all"]["L"] == 2


def test_units_keep_four_decimals(tmp_path):
    (tmp_path / "experimental_card.json").write_text(json.dumps({"plays": [row("WAS ML", "Moneyline", odds=-123)]}))
    (tmp_path / "ledger.jsonl").write_text("")
    assert G.grade_dir(tmp_path, SB)["experimental_plays"][0]["units"] == 0.813
