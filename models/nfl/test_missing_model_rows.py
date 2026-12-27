"""A row with no model probability must never reach the card or displace a priced one."""
import pytest
from models.nfl import runit_nfl as R


BASE = {"AAA@BBB": {"ratings_half_present": True}}
GAMES = {"AAA@BBB": dict(away="AAA", home="BBB", spread=-3.0, total=44.0)}
FORECASTS = {"AAA@BBB": (21.0, 23.0)}


def row(model_p, ev, status="on_card", odds=100, sel="AAA +3.0"):
    return dict(game="AAA@BBB", market="Spread", kind="game", selection=sel, odds=odds, market_p=.5, model_p=model_p,
                p_push=0.0, blended_ev=ev, raw_ev=ev, qualifies=status == "on_card", status=status)


@pytest.mark.parametrize("status", ["on_card", "deduped_same_signal"])
@pytest.mark.parametrize("order", [1, -1])
def test_missing_model_row_never_wins_the_signal(status, order):
    bad, good = row(None, .20, status), row(.55, .05, "deduped_same_signal")
    R.apply_policy([bad, good][::order], GAMES, FORECASTS, BASE)
    assert not bad["qualifies"] and not bad["card_eligible"] and bad["status"] == "NO_MODEL"
    assert good["qualifies"] and good["card_eligible"] and good["status"] == "on_card"


@pytest.mark.parametrize("status", ["NO_PRICE", "negative_ev"])
def test_unqualified_missing_model_row_keeps_its_reason(status):
    r = row(None, -1.0, status)
    R.apply_policy([r], GAMES, FORECASTS, BASE)
    assert r["status"] == status and not r["card_eligible"]


def test_priced_rows_still_dedupe_best_first():
    a, b = row(.56, .08), row(.55, .05)
    R.apply_policy([b, a], GAMES, FORECASTS, BASE)
    assert (a["status"], b["status"]) == ("on_card", "deduped_same_signal")


@pytest.mark.parametrize("p,push", [(1.0, 0.0), (.5000000005, .5)])
@pytest.mark.parametrize("market_p", [.5, .95])
def test_certain_win_at_the_edge_of_the_probability_check_is_held(p, push, market_p):
    # ChatGPT's two boundary cases on #875 (comment 8125028261)
    r = dict(row(p, .05), market="Moneyline", selection="AAA ML", p_push=push, market_p=market_p, pricing="R2_KEYWEIGHTED")
    R.apply_policy([r], GAMES, FORECASTS, BASE)
    assert r["policy_holds"] and not r["card_eligible"]
