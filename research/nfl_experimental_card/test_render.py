import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render as R  # noqa: E402

U1 = [{"player": "A", "market": "receiving_yards", "line": "50.5", "status": "PROJECTED",
       "p_over": "0.6", "p_under": "0.4", "price_over": "-110", "price_under": "-110"},
      {"player": "B", "market": "x", "line": "1", "status": "NO_PLAYER"},
      {"player": "C", "market": "receptions", "line": "4.5", "status": "PROJECTED",
       "p_over": "0.5", "p_under": "0.5", "price_over": "", "price_under": "-110"}]
D2 = {"rows": [{"home": "KC", "away": "LV", "market": "spread", "period": "FG", "side": "home", "line": "-7.5",
                "p_a": 0.45, "p_b": 0.55, "market_a": 0.5, "ev_a": -0.14, "ev_b": 0.05, "price_a": "-110",
                "price_b": "-110"}], "skipped": [{"reason": "NO_MODEL: x"}]}


def test_prop_ev_and_skips():
    rows, sk = R.prop_rows(U1)
    over = [r for r in rows if "Over" in r["what"]][0]
    assert abs(over["ev"] - (0.6 * (100 / 110) - 0.4)) < 1e-9 and over["nv"] == 0.5
    assert sk == {"NO_PLAYER": 1, "PRICE_INVALID": 1}


def test_game_both_sides_and_ranked_output():
    md = R.render(U1, D2)
    assert "LV@KC FG spread -7.5 away" in md and "EXPERIMENTAL" in md
    first = md.split("| 1 |")[1].split("\n")[0]
    assert "A Over" in first          # highest EV first
    assert "'NO_MODEL': 1" in md


def test_one_sided_is_k_plus_ladder():
    # DK one-sided rung "250+" = at least 250: P = P(>250) + P(=250); vig basis as runit_ledger (1.045)
    rows, sk = R.prop_rows([{"player": "Q", "market": "pass_yds", "line": "250", "status": "PROJECTED",
                             "p_over": "0.50", "p_under": "0.45", "p_push": "0.05", "price_over": "-110", "price_under": ""}])
    assert sk == {} and len(rows) == 1 and "250+" in rows[0]["what"]
    assert abs(rows[0]["p"] - 0.55) < 1e-9 and abs(rows[0]["ev"] - (0.55 * (1 + 100 / 110) - 1)) < 1e-9
    assert abs(rows[0]["nv"] - (110 / 210) / 1.045) < 1e-9


def test_large_model_market_gap_is_withheld_not_ranked():
    d2 = {"rows": [{"home": "MIA", "away": "CHI", "market": "moneyline", "period": "FG", "side": "home", "line": "",
                    "p_a": 0.33, "p_b": 0.67, "market_a": 0.09, "ev_a": 2.6, "ev_b": -0.3, "price_a": "990",
                    "price_b": "-1500"}], "skipped": []}
    md = R.render([], d2)
    ranked = md.split("### Withheld")[0]
    assert "CHI@MIA" not in ranked.split("|---|")[-1]
    assert "### Withheld" in md and "CHI@MIA FG moneyline home" in md.split("### Withheld")[1]


def test_selection_rows_render_one_sided():
    d2 = {"rows": [{"home": "KC", "away": "LV", "market": "race_to", "period": "FG", "side": "", "line": "",
                    "selection": "home", "params": "points=10", "p_a": 0.6, "p_b": 0.4, "market_a": 0.55,
                    "ev_a": 0.1, "ev_b": None, "price_a": "-120", "price_b": ""}], "skipped": []}
    rows, _ = R.game_rows(d2)
    assert len(rows) == 1 and "race_to home (points=10)" in rows[0]["what"]


def test_hold_teams_withholds_game_and_prop_rows():
    u1 = [{**U1[0], "team": "KC"}, {**U1[0], "player": "Z", "team": "DEN"}]
    d2 = {**D2, "skipped": [*D2["skipped"], {"home": "NYJ", "away": "DEN", "reason": "LINE_INVALID"}]}
    md = R.render(u1, d2, hold_teams=["KC"])
    ranked = md.split("### Withheld")[0]
    assert "LV@KC" not in ranked and "A Over" not in ranked and "Z Over" in ranked
    assert "QB change not modelled (KC): 4 sides" in md


def test_hold_teams_fails_closed_on_unnormalised_or_missing_team():
    u1 = [{**U1[0], "team": " no "}, {**U1[0], "player": "N", "team": ""}, {**U1[0], "player": "Z", "team": "DEN"}]
    md = R.render(u1, {}, hold_teams=["NO"])
    ranked = md.split("### Withheld")[0]
    assert "A Over" not in ranked and "N Over" not in ranked and "Z Over" not in ranked
    assert "QB change not modelled (NO): 6 sides" in md

def test_special_row_labels_preserve_side_and_line():
    base = {"home": "KC", "away": "LV", "market": "team_yards", "period": "FG",
            "side": "home", "line": "280", "selection": "over", "params": "",
            "p_a": 0.6, "p_b": 0.4, "market_a": 0.55, "ev_a": 0.1,
            "ev_b": None, "price_a": "-120", "price_b": ""}
    rows, _ = R.game_rows({"rows": [base, {**base, "side": "away", "line": "281.5"}]})
    labels = [r["what"] for r in rows]
    assert "home" in labels[0] and "280" in labels[0]
    assert "away" in labels[1] and "281.5" in labels[1]
    assert labels[0] != labels[1]


def test_qb_hold_covers_opponent_from_skipped_board_fixture():
    u1 = [{**U1[0], "player": "Opponent", "team": "CHI", "game": "CHI @ MIA"},
          {**U1[0], "player": "Control", "team": "DEN", "game": "DEN @ NYJ"}]
    d2 = {"rows": [], "skipped": [{"home": "MIA", "away": "CHI", "reason": "LINE_INVALID"},
                                  {"home": "NYJ", "away": "DEN", "reason": "LINE_INVALID"}]}
    md = R.render(u1, d2, hold_teams=["MIA"])
    assert "Opponent Over" not in md and "Opponent Under" not in md
    assert "Control Over" in md and "Control Under" in md
    assert "QB change not modelled (MIA): 2 sides" in md


def test_qb_hold_fails_closed_for_ambiguous_or_conflicting_fixture():
    u1 = [{**U1[0], "player": "Ambiguous", "team": "CHI"},
          {**U1[0], "player": "Conflicting", "team": "JAX", "game": "JAX @ MIA"},
          {**U1[0], "player": "Unknown", "team": "DET"},
          {**U1[0], "player": "Control", "team": "LAR", "game": "LAR @ SEA"}]
    d2 = {"rows": [], "skipped": [{"home": h, "away": a, "reason": "LINE_INVALID"}
                                 for h, a in [("MIA", "CHI"), ("NO", "CHI"), ("LV", "JAX"), ("SEA", "LA")]]}
    md = R.render(u1, d2, hold_teams=["MIA"])
    assert all(name + " Over" not in md for name in ("Ambiguous", "Conflicting", "Unknown"))
    assert "Control Over" in md
    assert "QB change not modelled (MIA): 6 sides" in md
