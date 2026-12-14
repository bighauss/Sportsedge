from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from research.nfl_usage_props import private_pairs as P

PID = "00-1234567"
PAIR = {"offer_id":"pair-1", "book":"DK", "game_id":"g", "dk_event_id":"dk-1",
        "team":"BUF", "gsis_id":PID,"period":"FG","capture_kind":"MAIN",
        "market":"receptions","line":"3.0","price_over":-110,"price_under":-110,
        "settlement":"DK_FG_STAT_OU","captured_utc":"2026-12-14T00:10:00Z"}
ROSTER = {"BUF":{"roster_roles":{PID:"WR"},"inactive_ids":()}}
ENGINE = SimpleNamespace(meta={PID:{"team":"BUF"}},project=lambda *_: ({"rec":3.5}, {}))


def price(rows, roster=ROSTER, engine=ENGINE):
    return P.price(rows,game_id="g",dk_event_id="dk-1",observed_utc="2026-12-14T00:15:00Z",
        decision_utc="2026-12-14T00:20:00Z",kickoff=datetime(2026,12,14,1,20,tzinfo=timezone.utc),
        bound_roster=roster,engine=engine,params=P.U.DEFAULT)


def test_exact_two_sided_pair_uses_real_u1_integer_push():
    over, under = price([PAIR])
    assert over["status"] == under["status"] == "PAPER_PRICED"
    assert over["market_p_novig"] == under["market_p_novig"] == .5
    assert over["p_push"] == under["p_push"] > 0
    assert over["p_win"]+under["p_win"]+over["p_push"] == pytest.approx(1)
    assert over["approved_stake_u"] == under["approved_stake_u"] == 0


def test_malformed_duplicate_cannot_let_its_twin_through():
    out = price([PAIR, PAIR | {"offer_id":"pair-2","line":3,"price_under":None}])
    assert len(out) == 4
    assert {r["reason"] for r in out} == {"DUPLICATE_PAIR_ALL_COPIES_HELD"}


@pytest.mark.parametrize("changes,reason", [
    ({"dk_event_id":"other"},"PAIR_EVENT_OR_BOOK_MISMATCH"),
    ({"captured_utc":"2026-12-14T00:18:00Z"},"PAIR_CAPTURE_CLOCK"),
    ({"price_under":None},"NO_VALID_TWO_SIDED_PRICE"),
    ({"settlement":"UNKNOWN"},"PROP_SETTLEMENT_UNVERIFIED"),
    ({"period":"1H"},"NO_FULL_GAME_MAIN_PROP_MODEL"),
    ({"market":"anytime_td","line":3.5},"BINARY_TOUCHDOWN_LINE_INVALID"),
])
def test_failures_preserve_both_attempts(changes, reason):
    rows = price([PAIR | changes])
    assert len(rows) == 2 and all(r["status"] == "HELD" and r["reason"] == reason for r in rows)
    assert all("paper_ev" not in r for r in rows)


def test_roster_inactives_and_unverified_starter_never_price():
    for roster, reason in [
        ({"BUF":{"roster_roles":{PID:"WR"},"inactive_ids":(PID,)}},"OFFICIALLY_INACTIVE"),
        ({"BUF":{"roster_roles":{PID:"WR"},"inactive_ids":("00-9999999",)}},"UNVALIDATED_INACTIVE_TEAM_WORKLOAD"),
        ({"BUF":{"roster_roles":{PID:"QB"},"inactive_ids":()}},"STARTING_QB_NOT_VERIFIED_FOR_PRICING"),
    ]:
        assert {r["reason"] for r in price([PAIR],roster)} == {reason}
    traded = SimpleNamespace(meta={PID:{"team":"NYJ"}},project=lambda *_: (_ for _ in ()).throw(AssertionError()))
    assert {r["reason"] for r in price([PAIR],engine=traded)} == {"NO_U1_PLAYER_PROJECTION"}
