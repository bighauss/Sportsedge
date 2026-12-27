"""held_filter tests. Synthetic rows only; withheld entries in the runners' (game, "<market> <pick>: <reason>") form."""
import held_filter as hf


def row(game, market, pick):
    return dict(game=game, market=market, pick=pick, odds=-110)


def test_row_hold_drops_exact_row_only():
    rows = [row("A @ B", "Spread", "A +3"), row("A @ B", "Spread", "A +3.5"), row("C @ D", "Spread", "A +3")]
    keep = hf.drop_held(rows, [["A @ B", "Spread A +3: HOLD_GAP_OVER_12: raw model p 0.700 vs no-vig 0.500"]])
    assert [(r["game"], r["pick"]) for r in keep] == [("A @ B", "A +3.5"), ("C @ D", "A +3")]


def test_hold_text_with_colon_in_market_or_pick_still_drops():
    # every_market prop rows are "Prop <Market>: <player>": the old split(": ")[0] cut the key short and kept them
    rows = [row("A @ B", "Prop Receptions: X", "X Over 4.5"), row("A @ B", "Total", "Over 40")]
    keep = hf.drop_held(rows, [("A @ B", "Prop Receptions: X X Over 4.5: kicked off before publication")])
    assert [r["market"] for r in keep] == ["Total"]


def test_game_level_hold_and_spacing():
    rows = [row("A @ B", "Total", "Over 40")]
    assert hf.drop_held(rows, [("A @ B", "LINE_VINTAGE_UNVERIFIABLE: missing")]) == rows   # not a row key
    assert hf.drop_held([row("A  @ B", "Total ", "Over  40")], [("A @ B", "Total Over 40: HOLD_GAP_UNKNOWN")]) == []


def test_nfl_row_reason_dicts_and_doc_shapes():
    # NFL runner (runit_nfl experimental_card.json): top-level "withheld": [{"row": {...}, "reason": "..."}]
    import pytest
    rows = [row("A @ B", "Spread", "A +3"), row("A @ B", "Total", "Over 40")]
    held = [dict(row=row("A @ B", "Spread", "A +3"), reason="held_outlier_ev_gt_25pct")]
    assert [r["market"] for r in hf.drop_held(rows, held)] == ["Total"]
    nfl = [dict(row=dict(game="A @ B", market="Total", selection="Over 40", odds=-110), reason="x")]
    assert [r["market"] for r in hf.drop_held(rows, nfl)] == ["Spread"]
    assert hf.withheld_of({"withheld": held}) == held                       # NFL experimental card
    assert hf.withheld_of({"card": {"withheld": [["A @ B", "x"]]}}) == [["A @ B", "x"]]   # CFB run-it doc
    for bad in ({}, {"card": {}}, {"withheld": None}):
        with pytest.raises(ValueError, match="NO_WITHHELD_LIST"):
            hf.withheld_of(bad)
    for bad in ([dict(reason="x")], [dict(row=dict(game="A @ B", market="Total"), reason="x")], [["A @ B"]], ["A @ B: x"]):
        with pytest.raises(ValueError, match="BAD_WITHHELD_ENTRY"):
            hf.drop_held(rows, bad)
