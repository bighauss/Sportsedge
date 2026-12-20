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


def test_explicit_prop_matchup_binds_both_teams_to_existing_qb_hold():
    # Synthetic odds; a QB hold on the other team must cover the fixture.
    props = [{**U1[0], "player":"Opponent", "team":"HOU", "game":"JAC @ HOU"},
             {**U1[0], "player":"Affected", "team":"JAX", "game":"JAX@HOU"},
             {**U1[0], "player":"Unrelated", "team":"ARI", "game":"LAR @ ARI"}]
    rows, skipped = R.prop_rows(props)
    assert skipped == {}
    assert all(r["teams"] == {"JAX","HOU"} for r in rows if "Opponent" in r["what"])
    md = R.render(props, {}, hold_teams=["JAX"])
    ranked = md.split("### Withheld")[0]
    assert "Opponent Over" not in ranked and "Affected Over" not in ranked
    assert "Unrelated Over" in ranked and "QB change not modelled (JAX): 4 sides" in md


def test_explicit_prop_matchup_mismatches_and_unverified_ids_refuse():
    p = {**U1[0], "player":"Synthetic", "team":"HOU"}
    rows, skipped = R.prop_rows([
        {**p,"game":"CHI @ BUF"},
        {**p,"game":"HOU @ HOU"},
        {**p,"game":"JAX at HOU"},
        {**p,"game":"JAX @ UNKNOWN"},
        {**p,"game":""},
        {**p,"team":"", "game":"JAX @ HOU"},
        {**p,"team":"HOU", "game":"JAX @ HOU"},
    ])
    assert len(rows) == 2
    assert skipped == {"PROP_TEAM_GAME_MISMATCH":2,"PROP_GAME_UNVERIFIED":4}


def test_explicit_prop_matchup_alias_and_legacy_team_only_contract():
    p = {**U1[0], "team":"LA", "game":"ARI @ LAR"}
    rows,skipped = R.prop_rows([p,{**U1[0],"team":"DEN"}])
    assert skipped == {}
    assert rows[0]["teams"] == {"ARI","LA"}
    assert rows[2]["teams"] == {"DEN"}


def test_legacy_team_only_prop_held_when_priced_d2_matchup_touches_qb_hold():
    # D2 already has an explicit matching fixture, so holding the opponent
    # does not depend on inventing a matchup for a team-only legacy row.
    d2 = {"rows":[{**D2["rows"][0],"away":"JAX","home":"HOU"}]}
    props = [{**U1[0],"player":"LegacyOpponent","team":"HOU"},
             {**U1[0],"player":"Elsewhere","team":"DEN"}]
    md = R.render(props,d2,hold_teams=["JAX"])
    ranked = md.split("### Withheld")[0]
    assert "LegacyOpponent Over" not in ranked and "Elsewhere Over" in ranked
    assert "QB change not modelled (JAX): 4 sides" in md


def test_structured_dispositions_preserve_source_order_and_price_only_states():
    # Three rows share identical display text; only the source index can
    # distinguish the rejected matchup from the two projected quotes.
    props = [{**U1[0], "team": "KC", "game": "LV@KC"},
             {**U1[0], "team": "KC", "game": "CHI@BUF"},
             {**U1[0], "team": "KC", "game": "LV@KC", "price_under": ""}]
    d2 = {"rows": [{**D2["rows"][0], "original_market": "Alt Spread"},
                    {**D2["rows"][0], "p_a": .9, "p_b": .1},
                    {**D2["rows"][0], "price_a": "invalid"}]}
    out = {}
    md = R.render(props, d2, dispositions=out)
    assert md == R.render(props, d2)
    assert [r["status"] for r in out["U1"]] == [
        "EXPERIMENTAL_SINGLES_REVIEW_ONLY", "SKIPPED", "EXPERIMENTAL_SINGLES_REVIEW_ONLY"]
    assert out["U1"][1]["reason"] == "PROP_TEAM_GAME_MISMATCH"
    assert out["U1"][2]["sides"][0]["side"] == "at_least"
    assert [r["status"] for r in out["D2"]] == ["PARLAY_ONLY_REVIEW", "WITHHELD_MODEL_MARKET_GAP", "SKIPPED"]
    assert out["D2"][2]["reason"] == "PRICE_INVALID"
    assert all(r["official_eligible"] is False for rs in out.values() for r in rs)
