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
                "p_a": 0.45, "p_b": 0.55, "p_push": 0.0, "market_a": 0.5, "ev_a": -0.14, "ev_b": 0.05, "price_a": "-110",
                "price_b": "-110"}], "skipped": [{"reason": "NO_MODEL: x"}]}


def test_prop_ev_and_skips():
    rows, sk = R.prop_rows(U1)
    over = [r for r in rows if "Over" in r["what"]][0]
    assert abs(over["ev"] - (0.6 * (100 / 110) - 0.4)) < 1e-9 and over["nv"] == 0.5
    assert sk == {"NO_PLAYER": 1, "PRICE_INVALID": 1}


def test_game_both_sides_and_ranked_output():
    md = R.render(U1, D2)
    assert "LV@KC FG spread +7.5 away" in md and "EXPERIMENTAL" in md
    first = md.split("| 1 |")[1].split("\n")[0]
    assert "A Over" in first          # highest EV first
    assert "'NO_MODEL': 1" in md


def test_challenger_board_is_labelled_and_default_card_is_not():
    assert "Challenger run" not in R.render(U1, D2)
    assert "not production D2:** NEUTRAL_X" in R.render(U1, {**D2, "venue_challenger": "NEUTRAL_X"})


def test_one_sided_is_k_plus_ladder():
    # DK one-sided rung "250+" = at least 250: P = P(>250) + P(=250); vig basis as runit_ledger (1.045)
    rows, sk = R.prop_rows([{"player": "Q", "market": "pass_yds", "line": "250", "status": "PROJECTED",
                             "p_over": "0.50", "p_under": "0.45", "p_push": "0.05", "price_over": "-110", "price_under": ""}])
    assert sk == {} and len(rows) == 1 and "250+" in rows[0]["what"]
    assert abs(rows[0]["p"] - 0.55) < 1e-9 and abs(rows[0]["ev"] - (0.55 * (1 + 100 / 110) - 1)) < 1e-9
    assert abs(rows[0]["nv"] - (110 / 210) / 1.045) < 1e-9


def test_large_model_market_gap_is_withheld_not_ranked():
    d2 = {"rows": [{"home": "MIA", "away": "CHI", "market": "moneyline", "period": "FG", "side": "home", "line": "",
                    "p_a": 0.33, "p_b": 0.67, "p_push": 0.0, "market_a": 0.09, "ev_a": 2.6, "ev_b": -0.3, "price_a": "990",
                    "price_b": "-1500"}], "skipped": []}
    md = R.render([], d2)
    ranked = md.split("### Withheld")[0]
    assert "CHI@MIA" not in ranked.split("|---|")[-1]
    assert "### Withheld" in md and "CHI@MIA FG moneyline home" in md.split("### Withheld")[1]


def test_hold_starts_just_above_the_risk_policy_12_points():
    def ranked(p):
        d2 = {"rows": [{**D2["rows"][0], "p_a": p, "p_b": round(1 - p, 4)}], "skipped": []}
        return "LV@KC" in R.render([], d2).split("### Withheld")[0]
    assert ranked(0.62) and not ranked(0.63) and not ranked(0.37)


def test_selection_rows_render_one_sided():
    d2 = {"rows": [{"home": "KC", "away": "LV", "market": "race_to", "period": "FG", "side": "", "line": "",
                    "selection": "home", "params": "points=10", "p_a": 0.6, "p_b": 0.4, "p_push": 0.0, "market_a": 0.55,
                    "ev_a": 0.1, "ev_b": None, "price_a": "-120", "price_b": ""}], "skipped": []}
    rows, _ = R.game_rows(d2)
    assert len(rows) == 1 and "race_to home (points=10)" in rows[0]["what"]


def test_hold_teams_withholds_game_and_prop_rows():
    u1 = [{**U1[0], "team": "KC"}, {**U1[0], "player": "Z", "team": "DEN"}]
    md = R.render(u1, D2, hold_teams=["KC"])
    ranked = md.split("### Withheld")[0]
    assert "LV@KC" not in ranked and "A Over" not in ranked and "Z Over" in ranked
    assert "QB change not modelled (KC): 4 sides" in md


def test_hold_teams_fails_closed_on_unnormalised_or_missing_team():
    u1 = [{**U1[0], "team": " no "}, {**U1[0], "player": "N", "team": ""}, {**U1[0], "player": "Z", "team": "DEN"}]
    md = R.render(u1, {}, hold_teams=["NO"])
    ranked = md.split("### Withheld")[0]
    assert "A Over" not in ranked and "N Over" not in ranked and "Z Over" in ranked
    assert "QB change not modelled (NO): 4 sides" in md

def test_special_row_labels_preserve_side_and_line():
    base = {"home": "KC", "away": "LV", "market": "team_yards", "period": "FG",
            "side": "home", "line": "280", "selection": "over", "params": "",
            "p_a": 0.6, "p_b": 0.4, "p_push": 0.0, "market_a": 0.55, "ev_a": 0.1,
            "ev_b": None, "price_a": "-120", "price_b": ""}
    rows, _ = R.game_rows({"rows": [base, {**base, "side": "away", "line": "281.5"}]})
    labels = [r["what"] for r in rows]
    assert "home" in labels[0] and "280" in labels[0]
    assert "away" in labels[1] and "281.5" in labels[1]
    assert labels[0] != labels[1]


def test_board_to_render_multi_game_spread_identity():
    # Synthetic rehearsal: board -> actual D2 pricer -> renderer. Not real odds.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nfl_drive_sim"))
    import d2_board as B

    sims = [{"pts": [[7, 7, 3, 7, 0], [3, 3, 7, 0, 0]]},
            {"pts": [[0, 3, 0, 7, 0], [7, 7, 7, 7, 0]]}]
    board = [
        {"home": "KC", "away": "LV", "market": "spread", "period": "FG",
         "side": "home", "line": "-7.5", "price_a": "-105", "price_b": "-115"},
        {"home": "DEN", "away": "LAC", "market": "spread", "period": "1H",
         "side": "away", "line": "+3", "price_a": "+120", "price_b": "-140"},
        {"home": "MIA", "away": "CHI", "market": "spread", "period": "",
         "side": "home", "line": "0", "price_a": "-110", "price_b": "-110"},
        {"home": "DEN", "away": "LAC", "market": "spread", "period": "1H",
         "side": "away", "line": "nan", "price_a": "-110", "price_b": "-110"},
    ]
    priced, skipped = B.price_board(board, lambda home, away: sims)
    assert len(priced) + len(skipped) == len(board)
    rows, skips = R.game_rows({"rows": priced, "skipped": skipped})
    assert skips == {"LINE_INVALID": 1}
    assert [r["what"] for r in rows] == [
        "LV@KC FG spread -7.5 home", "LV@KC FG spread +7.5 away",
        "LAC@DEN 1H spread +3 away", "LAC@DEN 1H spread -3 home",
        "CHI@MIA FG spread 0 home", "CHI@MIA FG spread 0 away",
    ]
    for i, p in enumerate(priced):
        a, b = rows[2 * i:2 * i + 2]
        assert (a["price"], a["p"], a["ev"]) == (p["price_a"], p["p_a"], p["ev_a"])
        assert (b["price"], b["p"], b["ev"]) == (p["price_b"], p["p_b"], p["ev_b"])
    md = R.render([], {"rows": priced, "skipped": skipped}, hold_teams=["MIA"])
    assert "QB change not modelled (MIA): 2 sides" in md
    assert "CHI@MIA" not in md.split("### Withheld")[0]


def test_renderer_refuses_invalid_price_or_probability_without_dropping_valid_rows():
    valid = {**D2["rows"][0], "p_push": 0.0}
    corrupt = [{**valid, "price_a": "NaN"},
               {**valid, "price_b": "+110.5"},
               {**valid, "p_a": float("nan")},
               {**valid, "p_push": .4}]
    rows, skipped = R.game_rows({"rows": [valid, *corrupt]})
    assert len(rows) == 2 and skipped == {"PRICE_INVALID": 2, "PROBABILITY_INVALID": 2}
    u1 = [{**U1[0], "price_over": "+110.5"}, {**U1[0], "p_over": "nan"}, U1[0]]
    rows, skipped = R.prop_rows(u1)
    assert len(rows) == 2 and skipped == {"PRICE_INVALID": 1, "PROBABILITY_INVALID": 1}


def test_paired_specials_preserve_both_sides_and_push_ev():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nfl_drive_sim"))
    import d2_board as B

    sims = [{"pts": [[7, 7, 3, 7, 0], [3, 3, 7, 0, 0]], "fgm": [2, 1]},
            {"pts": [[0, 3, 0, 7, 0], [7, 7, 7, 7, 0]], "fgm": [3, 0]},
            {"pts": [[7, 7, 3, 7, 0], [3, 3, 7, 0, 0]], "fgm": [1, 2]}]
    base = {"home": "KC", "away": "LV", "period": "FG", "side": "home",
            "price_a": "-105", "price_b": "-115"}
    board = [
        {**base, "market": "fg_made", "line": "2", "selection": "over",
         "original_market": "Team Field Goals"},
        {**base, "market": "odd_even", "line": "", "selection": "odd"},
        {**base, "market": "race_to", "line": "", "selection": "home", "params": "points=10"},
    ]
    # Multiway race-to is rejected; no independent complement is implied.
    sims = [dict(s, path=[]) for s in sims]
    priced, rejected = B.price_board(board, lambda home, away: sims)
    assert len(priced) == 2 and len(rejected) == 1
    assert priced[0]["p_push"] > 0
    rows, sk = R.game_rows({"rows": priced, "skipped": rejected})
    assert len(rows) == 4 and sk == {"MULTIWAY_COMPLEMENT_UNVERIFIED": 1}
    assert "fg_made home over 2" in rows[0]["what"]
    assert "fg_made home under 2" in rows[1]["what"]
    assert "odd_even" in rows[2]["what"] and "odd" in rows[2]["what"]
    assert "even" in rows[3]["what"]
    for i, result in enumerate(priced):
        a, b = rows[i * 2:i * 2 + 2]
        assert (a["price"], a["p"], a["ev"]) == (result["price_a"], result["p_a"], result["ev_a"])
        assert (b["price"], b["p"], b["ev"]) == (result["price_b"], result["p_b"], result["ev_b"])
        assert abs(b["nv"] - (1 - result["market_a"])) < 1e-10
    assert "Team Field Goals" in rows[1]["what"]


def test_paired_specials_malformed_complement_is_held():
    valid = {**D2["rows"][0], "market": "overtime", "selection": "yes",
             "side": "", "line": "", "params": ""}
    rows, sk = R.game_rows({"rows": [{**valid, "ev_b": None},
                                    {**valid, "market": "race_to", "selection": "home"}, valid]})
    assert len(rows) == 2
    assert sk == {"PROBABILITY_INVALID": 1, "SELECTION_COMPLEMENT_UNVERIFIED": 1}
    assert "overtime yes" in rows[0]["what"] and "overtime no" in rows[1]["what"]


def test_push_bearing_u1_gap_compares_decisive_probability():
    neutral = {**U1[0], "line": "50", "p_over": "0.30", "p_under": "0.30", "p_push": "0.40"}
    md = R.render([neutral], {})
    assert "Priced sides: 2 eligible" in md and "### Withheld" not in md
    asymmetric = {**neutral, "p_over": "0.48", "p_under": "0.12"}
    md = R.render([asymmetric], {})
    assert "Priced sides: 0 eligible" in md and "2 sides" in md
    rows, _ = R.prop_rows([neutral])
    assert rows[0]["p"] == .30
    assert abs(rows[0]["ev"] - (.30 * 100 / 110 - .30)) < 1e-9


def test_d2_push_gap_paired_and_one_sided():
    paired = {**D2["rows"][0], "market": "total", "line": "40",
              "p_a": .30, "p_b": .30, "p_push": .40, "ev_a": -.0273, "ev_b": -.0273}
    single = {**paired, "market": "fg_made", "selection": "over", "side": "home",
              "line": "2", "price_b": "", "ev_b": None}
    md = R.render([], {"rows": [paired, single]})
    assert "Priced sides: 3 eligible" in md and "### Withheld" not in md
    rows, _ = R.game_rows({"rows": [paired, single]})
    assert all(r["p"] == .30 and r["ev"] == -.0273 for r in rows)


def test_all_push_explicit_hold_and_binary_rung_unaffected():
    all_push = {**U1[0], "line": "50", "p_over": "0", "p_under": "0", "p_push": "1"}
    d2 = {**D2["rows"][0], "line": "0", "p_a": 0., "p_b": 0., "p_push": 1.,
          "ev_a": 0., "ev_b": 0.}
    rung = {**U1[0], "player": "Rung", "line": "50", "p_over": ".30",
            "p_under": ".50", "p_push": ".20", "price_under": ""}
    md = R.render([all_push, rung], {"rows": [d2]})
    assert "Priced sides: 1 eligible" in md
    assert "NO_DECISIVE_MASS" in md and "4 sides" in md
    assert "Rung" in md.split("### Withheld")[0]
