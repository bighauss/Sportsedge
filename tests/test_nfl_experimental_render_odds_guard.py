import pytest
from research.nfl_experimental_card.render import dec


@pytest.mark.parametrize('price', ['NaN', 'inf', '-inf', '+110.5', '-110.5', 99, -99, 0])
def test_reject_invalid_american_odds(price):
    with pytest.raises(ValueError):
        dec(price)


@pytest.mark.parametrize('price,expected', [(100, 2.0), (-100, 2.0), ('+150', 2.5), ('-200', 1.5), (-110, 1 + 100/110)])
def test_valid_american_odds(price, expected):
    assert dec(price) == pytest.approx(expected)


from research.nfl_experimental_card.render import prop_rows


@pytest.mark.parametrize("po,pu,pp", [("nan", .5, 0), (.5, "inf", 0), (-.1, 1, .1), (1.1, 0, 0), (.5, .5, -.1), (.4, .4, 0)])
def test_invalid_probability_mass_is_withheld(po, pu, pp):
    row = dict(status="PROJECTED", player="Synthetic", team="KC", market="receptions", line=4, p_over=po, p_under=pu, p_push=pp, price_over=-110, price_under=-110)
    assert prop_rows([row]) == ([], {"PROBABILITY_INVALID": 1})


def test_valid_push_probability_preserves_ev():
    row = dict(status="PROJECTED", player="Synthetic", team="KC", market="receptions", line=4, p_over=.52, p_under=.45, p_push=.03, price_over=-110, price_under=-110)
    rows, skipped = prop_rows([row])
    assert not skipped
    assert len(rows) == 2
    assert rows[0]["ev"] == pytest.approx(.52 * 100 / 110 - .45)
