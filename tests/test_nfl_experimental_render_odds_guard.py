import pytest
from research.nfl_experimental_card.render import dec


@pytest.mark.parametrize('price', ['NaN', 'inf', '-inf', '+110.5', '-110.5', 99, -99, 0])
def test_reject_invalid_american_odds(price):
    with pytest.raises(ValueError):
        dec(price)


@pytest.mark.parametrize('price,expected', [(100, 2.0), (-100, 2.0), ('+150', 2.5), ('-200', 1.5), (-110, 1 + 100/110)])
def test_valid_american_odds(price, expected):
    assert dec(price) == pytest.approx(expected)
