"""The simulated game priced on a made-up board through the shared pricer."""
import pytest

from research.cfb_drive_sim import engine
from research.cfb_drive_sim.test_cfb_drive_sim import game, params  # noqa: F401  (fixture)
from research.cfb_drive_sim.test_cfb_drive_players import LG, RATE, TP, box
from research.cfb_drive_sim import players as P
from sportsedge.sim import price_board as PB


@pytest.fixture(scope="module")
def draws(params):  # noqa: F811
    sh, qb = P.Usage(box()).shares(1, 150.0, 2025)
    side = {"rate": RATE, "shares": sh, "qb": qb}
    return [engine.run_game(params, TP, LG, game(), [side, None], event_id="e1", n=3000, seed=s, asof_utc="2026-09-01T00:00:00+00:00")
            for s in (7, 7, 8)]


def test_same_inputs_same_digest(draws):
    assert draws[0].digest() == draws[1].digest() != draws[2].digest()


def test_board_rows_price_or_say_no_model(draws):
    base = dict(sport="CFB", home="H", away="A", dk_event_id="e1", tip_utc="2026-09-01T18:00:00+00:00", captured_utc="2026-09-01T12:00:00+00:00",
                price_a=-110, price_b=-110, period="FG", player="", line="")
    rows = [dict(base, market="SPREAD", line=-3.5), dict(base, market="ALT_TOTAL", line=55.5, price_b=""), dict(base, market="TOTAL", period="H1", line=27.5),
            dict(base, market="SPREAD", period="Q1", line=-.5), dict(base, market="Passing Yards", player="p11", line=220.5),
            dict(base, market="Anytime TD", player="p13", price_a=120, price_b=""), dict(base, market="First TD", player="p13", price_a=700, price_b=""),
            dict(base, market="Longest Reception", player="p13", line=20.5), dict(base, market="Rushing Yards", player="other side", line=40.5)]
    ids = {"p11": "11", "p13": "13"}
    key = PB.event_key(rows[0])
    out = PB.price_board({key: draws[0]}, rows, resolve_player=lambda r: ids.get(r["player"]), owner_scope=False)
    out = out["rows"] if isinstance(out, dict) else out
    assert [r["state"] for r in out] == ["PRICED"] * 7 + ["NO_MODEL"] * 2
