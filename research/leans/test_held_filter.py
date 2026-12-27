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
