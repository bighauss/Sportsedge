import os
import pytest
from research.market_implied.nfl_prop_sensitivity import CAPTURES, audit, dispersion, summarize


def row(over="-110", under="-110", player="A", market="Receptions"):
    return dict(player=player, market=market, over_price=over, under_price=under)


def test_common_rows_and_denominators():
    result = summarize([("fixture", [row(), row(under=""), row(player=""),
                                      row(over="NaN"), row(market=""), row("+250", "-310")])])
    assert result["counts"] == dict(attempted=6, paired_all_methods=2, missing_side=1,
                                    not_player_prop=1, method_rejected=1, missing_market=1)
    assert sum(result["by_capture"]["fixture"].values()) == 6
    assert sum(sum(c.values()) for c in result["counts_by_market"].values()) == 6
    assert set(result["method_rejection_counts"].values()) == {1}
    assert result["method_range"]["max_pp"] > 0
    assert result["absolute_difference_from_power"]["power"]["max_pp"] == 0
    assert all(v["pairs"] == 2 for v in result["absolute_difference_from_power"].values())


def test_symmetric_price_and_side_swap():
    def span(r):
        return summarize([("x", [r])])["method_range"]["max_pp"]
    assert span(row()) == 0
    assert span(row("+250", "-310")) == span(row("-310", "+250"))


def test_nearest_rank_and_empty():
    assert dispersion(range(1, 21)) == dict(pairs=20, median_pp=10.5, p95_pp=19, max_pp=20)
    assert dispersion([]) == {"pairs": 0}


def test_tampered_capture_refused(tmp_path):
    (tmp_path / next(iter(CAPTURES))).write_bytes(b"synthetic replacement")
    with pytest.raises(ValueError, match="hash mismatch"):
        audit(tmp_path)


@pytest.mark.skipif(not os.getenv("SPORTSEDGE_NFL_CAPTURE_DIR"), reason="private captures not supplied")
def test_original_capture_replay():
    r = audit(os.environ["SPORTSEDGE_NFL_CAPTURE_DIR"])
    assert r["counts"] == dict(attempted=775, missing_side=224, not_player_prop=5, paired_all_methods=546)
    assert r["method_range"] == dict(pairs=546, median_pp=.093182, p95_pp=2.443083, max_pp=3.467844)
    assert r["method_rejection_counts"] == {}
    assert r["range_by_market"]["Anytime TD"]["pairs"] == 81
    assert r["counts_by_market"]["Anytime TD"]["missing_side"] == 224
