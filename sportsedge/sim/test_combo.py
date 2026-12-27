from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

import numpy as np
import pytest

from sportsedge.markets import allmarkets_research as AMR
from sportsedge.sim import JointDraws, Leg, NoModel
from sportsedge.sim.combo import price_combo, to_batch, to_market

T0 = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
SHA = "sha256:" + "a" * 64


def mk(sport="NFL", n=4):
    return JointDraws(sport=sport, event_id="g", n=n, seed=1, model_version="t", asof_utc="2026-01-01T12:00:00Z",
                      inputs_sha256="0" * 64)


def small():
    d = mk().add("HOME", "POINTS", [24, 20, 23, 10]).add("AWAY", "POINTS", [20, 21, 20, 20])
    return d.add("p", "REC_YDS", [60, 60, 60, 60]).add("p", "PLAYED", [1, 1, 1, 0])


LEGS = (Leg("SPREAD", "HOME", -3), Leg("OU", "OVER", 50.5, subject="p", stat="REC_YDS"))


def test_push_rules_change_the_price_and_are_required():
    d = small()                       # draws: win+win, loss, push+win, loss(+void)
    lose = price_combo(d, LEGS, rule="LOSE", price=300)
    refund = price_combo(d, LEGS, rule="REFUND", price=300)
    assert lose["ev"] == .25 * 4 - 1 and refund["ev"] == .25 * 4 + .25 - 1
    held = price_combo(d, LEGS, rule="REPRICE", price=300)
    assert held["ev"] is None and held["reason"] == "REPRICED_ODDS_UNKNOWN" and held["ev_bounds"] == (.25, 1.0)
    assert held["reduced_tickets"] == {(1,): .25}
    assert price_combo(d, LEGS, rule="REPRICE", price=300, repriced={(1,): 100})["ev"] == .25 * 4 + .25 * 2 - 1
    with pytest.raises(ValueError):
        price_combo(d, LEGS, rule=None)


def test_void_player_leg():
    d = mk().add("HOME", "POINTS", [24, 24, 24, 24]).add("AWAY", "POINTS", [20] * 4)
    d.add("p", "REC_YDS", [60, 10, 0, 0]).add("p", "PLAYED", [1, 1, 0, 0])
    r = price_combo(d, LEGS, rule="REFUND", price=100)
    assert (r["p_all_win"], r["p_reduced_win"], r["p_loss"]) == (.25, .5, .25)
    r = price_combo(d, LEGS, rule="REPRICE", price=100, void_legs=(1,), repriced={(0,): -110})
    assert r["reduced_tickets"] == {(0,): 1.0} and r["ev"] == pytest.approx(100 / 110)
    assert price_combo(d, LEGS, rule="REPRICE", price=100, void_legs=(0, 1))["ev"] == 0


def football(n=1500, sport="NFL"):
    r = np.random.default_rng(1)
    d = mk(sport, n)
    q = r.integers(0, 11, (2, 4, n))
    reg = q.sum(axis=1)
    ot = np.where((reg[0] == reg[1]) & (r.random(n) < .8), 3, 0)
    for t, side in enumerate(("HOME", "AWAY")):
        for i in range(4):
            d.add(side, "POINTS", q[t, i], f"{i + 1}Q")
        d.add(side, "POINTS", q[t, :2].sum(axis=0), "1H").add(side, "POINTS", reg[t], "REG")
    d.add("HOME", "POINTS", reg[0] + ot).add("AWAY", "POINTS", reg[1])
    return d.add("p", "RUSH_YDS", r.integers(-3, 90, n) + reg[0])


def test_bridge_settles_every_draw_like_the_draws_do():
    d = football()
    batch, notes = to_batch(d, model_sha256=SHA, generated_at_utc=T0)
    code = {"W": 1, "P": 0, "L": -1}
    for leg in (Leg("ML", "HOME"), Leg("SPREAD", "AWAY", 3), Leg("TOTAL", "UNDER", 40), Leg("TOTAL", "OVER", 20, "1H"),
                Leg("SPREAD", "HOME", -1, "3Q"), Leg("TEAM_TOTAL", "OVER", 20, subject="AWAY"),
                Leg("OU", "OVER", 50.5, subject="p", stat="RUSH_YDS")):
        m = to_market(d, leg)
        assert [code[AMR.settle(batch, o, m)] for o in batch.outcomes] == d.grade(leg).tolist(), leg
    assert notes["clamped_negative_columns"] == ([("p", "RUSH_YDS", "FG")] if (d.col("p", "RUSH_YDS") < 0).any() else [])
    with pytest.raises(ValueError, match="FULL_EVENT_SEQUENCE_MISSING"):
        AMR.settle(batch, batch.outcomes[0], AMR.Market("NFL", "g", "ATTD", "FG", "YES", player_id="p", settlement="INCLUDES_OT"))


def test_existing_sgp_gate_runs_on_bridged_draws():
    d = football()
    batch, _ = to_batch(d, model_sha256=SHA, generated_at_utc=T0)
    legs = (Leg("SPREAD", "HOME", -.5), Leg("OU", "OVER", 60.5, subject="p", stat="RUSH_YDS"))
    ms = tuple(to_market(d, x) for x in legs)
    fp = "sha256:" + sha256(json.dumps([m.identity() for m in ms], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    now = T0 + timedelta(minutes=5)
    r = AMR.price_sgp(batch, ms, 250, SHA, fp, now, now, quote_book="draftkings", event_start_at_utc=now + timedelta(hours=1))
    ours = price_combo(d, legs, rule="LOSE", price=250)
    assert r["status"] == "PAPER_0U" and r["joint_probability_unverified"] == pytest.approx(ours["p_all_win"])
    assert r["raw_ev_unverified"] == pytest.approx(ours["ev"])


def test_mlb_and_cbb_bridge_and_refusals():
    d = mk("MLB", 2)
    for side, one, f5, reg, fg in (("HOME", [0, 1], [2, 3], [4, 4], [5, 4]), ("AWAY", [0, 0], [1, 3], [4, 6], [4, 6])):
        d.add(side, "POINTS", one, "1IN").add(side, "POINTS", f5, "F5").add(side, "POINTS", reg, "REG").add(side, "POINTS", fg)
    b, _ = to_batch(d, model_sha256=SHA, generated_at_utc=T0)
    for leg in (Leg("ML", "HOME"), Leg("TOTAL", "OVER", 9), Leg("TOTAL", "OVER", 5.5, "F5"), Leg("SPREAD", "HOME", -.5, "1IN")):
        assert [{"W": 1, "P": 0, "L": -1}[AMR.settle(b, o, to_market(d, leg))] for o in b.outcomes] == d.grade(leg).tolist()
    c = mk("CBB", 1).add("HOME", "POINTS", [80]).add("AWAY", "POINTS", [70])
    with pytest.raises(NoModel):
        to_batch(c, model_sha256=SHA, generated_at_utc=T0)                  # no regulation split
    for t, reg, h1 in (("HOME", 71, 30), ("AWAY", 70, 30)):
        c.add(t, "POINTS", [reg], "REG").add(t, "POINTS", [h1], "1H")
    with pytest.raises(ValueError, match="OVERTIME_WITHOUT_REGULATION_TIE"):
        to_batch(c, model_sha256=SHA, generated_at_utc=T0)
