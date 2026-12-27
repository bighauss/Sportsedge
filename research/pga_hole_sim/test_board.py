"""Made-up golf board, end to end: hole simulation -> rules module -> price_board. Synthetic, offline, PAPER / 0u."""
from functools import partial

import numpy as np
import pytest

from research.pga_hole_sim import pricing as px
from research.pga_hole_sim.engine import COMPLETED, UNOFFICIAL, Cut, simulate_event
from research.pga_hole_sim.test_engine_pricing import ASOF, event, field, hand
from sportsedge.grading.extra_markets import settle_any
from sportsedge.sim.price_board import price_board, profit_draws

GOLF = {"PGA": px.board_settler}


def row(market, player="p00", line="", a="+150", b="", period="FG", opponents="", **kw):
    return {"sport": "PGA", "away": "", "home": "", "market": market, "line": line, "price_a": a, "price_b": b,
            "period": period, "player": player, "player_id": player, "opponents": opponents, "dk_event_id": "syn",
            "tip_utc": "2026-12-27T00:00:00Z", "captured_utc": "2026-12-26T01:00:00Z", **kw}


def one(d, r, settler=px.board_settler):
    return price_board({"syn": d}, [r], settlers={"PGA": settler})["rows"][0]


@pytest.fixture(scope="module")
def draws():
    # no-shows but no mid-round withdrawals: every row is decided by the rules
    return simulate_event(event(cuts=(Cut(2, 20),)), field(p_no_start=.03), n=3000, seed=21, asof_utc=ASOF)


def test_whole_board_prices_and_matches_a_plain_reading_of_the_draws(draws):
    d, n = draws, draws.n
    ids = d.player_ids
    c = lambda p, s, per="FG": d.col(p, s, per)
    on = c("p00", "STARTED") == 1
    fin = np.stack([c(p, "FINISH") for p in ids])

    def top(k):
        f, tied = fin[0], (fin == fin[0]).sum(0)
        paid = np.clip(k - f + 1, 0, tied) / tied
        return np.where(on & (f < UNOFFICIAL), paid, 0).mean()

    r1 = np.stack([np.where(c(p, "ROUND_STATE", "R1") == COMPLETED, c(p, "STROKES", "R1"), 999) for p in ids])
    trio = r1[:3]
    trio_on = (trio < 999).all(0)
    both = on & (c("p01", "STARTED") == 1)
    a = np.array([c("p00", "ROUNDS"), -c("p00", "STROKES")])
    b = np.array([c("p01", "ROUNDS"), -c("p01", "STROKES")])
    ahead = np.where(a[0] != b[0], a[0] > b[0], a[1] > b[1])
    s, bird, bog = (c("p00", x, "R1") for x in ("STROKES", "BIRDIES", "BOGEYS"))
    want = [
        (row("outright"), c("p00", "WIN").mean(), (~on).mean()),
        *((row(f"top_{k}"), top(k), (~on).mean()) for k in (5, 10, 20, 40)),
        (row("make_cut", a="-300", b="+220"), c("p00", "MADE_CUT").mean(), (~on).mean()),
        (row("matchup", b="-170", opponents="p01"), (both & ahead).mean(), (~both | (a == b).all(0)).mean()),
        (row("three_ball", opponents="p01|p02", period="R1"),
         np.where(trio_on & (trio[0] == trio.min(0)), 1 / (trio == trio.min(0)).sum(0), 0).mean(), (~trio_on).mean()),
        (row("first_round_leader", a="+4000"),
         np.where(on & (r1[0] == r1.min(0)), 1 / (r1 == r1.min(0)).sum(0), 0).mean(), (~on).mean()),
        (row("round_strokes", line="70.5", b="-170", period="R1"), (on & (s > 70.5)).mean(), (~on).mean()),
        (row("birdies", line="4", b="-170", period="R1"), (on & (bird > 4)).mean(), (~on | (bird == 4)).mean()),
        (row("birdies_or_better", line="3.5", period="R1"),
         (on & (bird + c("p00", "EAGLES", "R1") > 3.5)).mean(), (~on).mean()),
        (row("birdies_at_least", line="4", period="R1"), (on & (bird >= 4)).mean(), (~on).mean()),
        (row("bogeys", line="2.5", b="-170", period="R1"), (on & (bog > 2.5)).mean(), (~on).mean()),
    ]
    out = price_board({"syn": d}, [w[0] for w in want], settlers=GOLF)
    assert out["counts"] == {"PRICED": len(want), "NO_MODEL": 0, "NO_PRICE": 0, "WITHHELD": 0}
    assert out["denominator"] == len(want) and out["stake_u"] == 0
    for (r, win, push), got in zip(want, out["rows"]):
        x = got["sides"][0]
        assert (x["p_win"], x["p_push"]) == (pytest.approx(win), pytest.approx(push)), r["market"]
        dec = 1 + (float(r["price_a"]) / 100 if r["price_a"][0] == "+" else 100 / -float(r["price_a"]))
        assert x["ev_model"] == pytest.approx(win * dec + push - 1), r["market"]
        assert got["stake_u"] == 0 and got["status"] == "PAPER_0U_UNVALIDATED"
        if len(got["sides"]) == 2:                      # two sides of one bet use up every draw once
            assert x["p_win"] + got["sides"][1]["p_win"] + push == pytest.approx(1), r["market"]
    assert on.mean() < 1 and c("p39", "ROUND_STATE", "R3").min() == 0
    side, _, profit = profit_draws(d, want[6][0], "PLAYER", settlers=GOLF)
    assert profit.shape == (n,) and profit.mean() == pytest.approx(side["ev_model"])


def test_unplayed_rounds_are_void_not_the_best_score(draws):
    """p39 often misses the cut, so R3 is stored as 0 strokes. Without a golf settler the row is refused."""
    played = draws.col("p39", "ROUND_STATE", "R3") == COMPLETED
    assert 0 < played.mean() < 1
    x = one(draws, row("round_strokes", "p39", line="90.5", b="-110", period="R3"))["sides"]
    assert x[1]["p_win"] == pytest.approx(played.mean()) and x[1]["p_push"] == pytest.approx(1 - played.mean())
    m = price_board({"syn": draws}, [row("round_strokes", "p39", line="90.5", period="R3")])["rows"][0]
    assert m["reason"] == "NO_MODEL:UNFINISHED_ROUNDS_NEED_A_GOLF_SETTLER"


def test_dead_heat_and_push_money_on_hand_built_draws():
    d = hand({"a": [(70, 70), (70, 70)], "b": [(71, 71), (71, 70)], "c": [(70, 72), (71, 71)],
              "d": [(72, 70), (75, 75)], "e": [(75, 75), (72, 72)], "f": [(76, 76), (76, 76)]})
    # draw 0: b, c, d share 2nd, so four places cover them; draw 1: d is 5th. e: 5th then 4th
    assert one(d, row("top_5", "d"))["sides"][0]["p_win"] == 1
    d2 = hand({k: [(70, 70)] for k in "abcdefg"})       # seven tied for five places
    x = one(d2, row("top_5", "a", a="+100"))["sides"][0]
    assert x["p_win"] == pytest.approx(5 / 7) and x["ev_model"] == pytest.approx(5 / 7 * 2 - 1)
    x = one(d2, row("matchup", "a", opponents="b", b="-110"))["sides"]
    assert (x[0]["p_win"], x[0]["p_push"], x[1]["p_push"]) == (0, 1, 1) and x[0]["ev_model"] == pytest.approx(0)


def test_undecided_and_unknown_rows_are_refused_with_a_reason():
    d = simulate_event(event(), field(p_wd_round=.05), n=1000, seed=22, asof_utc=ASOF)
    assert one(d, row("make_cut"))["state"] == "PRICED"                    # YES is decided after a withdrawal
    assert "RULE_GAP_IN_0.0" in one(d, row("make_cut", b="+200"))["reason"]     # NO is not
    r = row("round_strokes", line="70.5", b="-110", period="R1")
    assert "RULE_GAP" in one(d, r)["reason"]
    x = one(d, r, partial(px.board_settler, max_rule_gap=.2))
    unfinished = (d.col("p00", "ROUND_STATE", "R1") != COMPLETED).mean()
    assert x["state"] == "PRICED" and x["sides"][0]["p_push"] == pytest.approx(unfinished) and unfinished > 0
    for r, why in ((row("outright", "ghost"), "NOT_IN_SIMULATED_FIELD"), (row("outright", ""), "NOT_RESOLVED"),
                   (row("matchup", opponents="ghost"), "NOT_IN_SIMULATED_FIELD"),
                   (row("matchup", opponents="p00"), "SAME_PLAYER"),
                   (row("three_ball", opponents="p01|p02"), "GOLF_MARKET"),
                   (row("three_ball", opponents="p01", period="R1"), "GOLF_MARKET"),
                   (row("birdies", line="14.5"), "GOLF_MARKET"), (row("hole_in_one", line="0.5"), "GOLF_MARKET"),
                   (row("outright", b="-200"), "NO_SIDE_NOT_COVERED")):
        got = one(d, r)
        assert got["state"] == "NO_MODEL" and why in got["reason"], r["market"]
    no_cut = simulate_event(event(cuts=()), field(), n=50, seed=1, asof_utc=ASOF)
    assert "EVENT_HAS_NO_CUT" in one(no_cut, row("make_cut"))["reason"]


def test_prices_repeat_and_do_not_depend_on_field_order():
    rows = [row("outright"), row("top_10"), row("matchup", opponents="p03"), row("birdies", line="3.5", period="R2")]
    run = lambda g: price_board({"syn": simulate_event(event(), g, n=600, seed=5, asof_utc=ASOF)}, rows, settlers=GOLF)
    assert run(field()) == run(field()[::-1])


def test_missed_cut_side_and_the_grader_leave_the_same_draws_undecided():
    d = simulate_event(event(cuts=(Cut(2, 12),)), field(24, p_no_start=.05, p_wd_round=.1), n=200, seed=24, asof_utc=ASOF)
    code, seen = px.cut_codes(d, "p09", "NO"), set()
    for i in range(d.n):
        g = lambda s, per="FG": int(d.col("p09", s, per)[i])
        me = {"started": bool(g("STARTED")), "made_cut": bool(g("MADE_CUT")),
              "withdrawn": any(g("ROUND_STATE", r) == 1 for r in ("R1", "R2", "R3", "R4"))}
        rec = settle_any({"sport": "PGA", "event_id": "syn", "market": "make_cut", "side": "no", "player_id": "p09", "price": 100},
                         {"sport": "PGA", "event_id": "syn", "status": "final", "holes_completed": 72, "official_result": True, "field": {"p09": me}})
        assert {1.0: "W", 0.0: "L", px.NO_ACTION: "VOID", px.GAP: "UNGRADED"}[code[i]] == rec.result, (i, me)
        seen.add(rec.result)
    assert seen == {"W", "L", "VOID", "UNGRADED"}


def test_every_simulated_draw_settles_like_the_repo_grader():
    """Independent check: the grading module (settle_any) reads each draw as if it were a real result."""
    d = simulate_event(event(cuts=(Cut(2, 12),)), field(24, p_no_start=.05, p_wd_round=.05), n=150, seed=23, asof_utc=ASOF)
    ids, rounds = d.player_ids, ("R1", "R2", "R3", "R4")
    ask = [("outright", "FG", ()), ("top_5", "FG", ()), ("top_10", "FG", ()), ("make_cut", "FG", ()),
           ("first_round_leader", "FG", ()), ("matchup", "FG", ("p05",)), ("matchup", "R1", ("p05",)),
           ("matchup", "R3", ("p05",)), ("three_ball", "R1", ("p05", "p06")), ("round_strokes", "R2", ())]
    value = {"W": 1.0, "L": 0.0, "P": px.NO_ACTION, "VOID": px.NO_ACTION}
    codes = {}
    for m, per, opp in ask:
        for p in ("p00", "p09", "p23"):
            codes[m, per, opp, p] = {
                "outright": lambda: px.winner_codes(d, p), "top_5": lambda: px.top_k_codes(d, p, 5),
                "top_10": lambda: px.top_k_codes(d, p, 10), "make_cut": lambda: px.cut_codes(d, p),
                "first_round_leader": lambda: px.first_round_leader_codes(d, p),
                "matchup": lambda: px.matchup_codes(d, p, *opp) if per == "FG" else px.round_matchup_codes(d, p, *opp, per),
                "three_ball": lambda: px.three_ball_codes(d, p, opp, per),
                "round_strokes": lambda: px.round_ou_codes(d, p, "STROKES", per, "OVER", 71)}[m]()
    seen = set()
    for i in range(d.n):
        g = lambda p, s, per="FG": int(d.col(p, s, per)[i])
        fld = {p: {"started": bool(g(p, "STARTED")), "made_cut": bool(g(p, "MADE_CUT")),
                   "finish": g(p, "FINISH") if g(p, "FINISH") < UNOFFICIAL else None,
                   "completed_rounds": g(p, "ROUNDS"), "total_strokes": g(p, "STROKES"),
                   "rounds": {r: g(p, "STROKES", r) for r in rounds if g(p, "ROUND_STATE", r) == COMPLETED},
                   "withdrawn": any(g(p, "ROUND_STATE", r) == 1 for r in rounds)} for p in ids}
        ev = {"sport": "PGA", "event_id": "syn", "status": "final", "holes_completed": 72, "official_result": True, "field_complete": True,
              "playoff_held": any(g(p, "PLAYOFF") for p in ids), "field": fld}
        for (m, per, opp, p), code in codes.items():
            rec = settle_any({"sport": "PGA", "event_id": "syn", "market": m, "period": per, "player_id": p, "price": 100,
                              "opponents": list(opp), "line": 71, "side": "over" if m == "round_strokes" else "yes"}, ev)
            if rec.result == "UNGRADED" or code[i] == px.GAP:
                seen.add((m, per, "undecided"))
                continue
            want = (rec.profit_units + 1) / 2 if rec.result == "DEAD_HEAT" else value[rec.result]
            assert code[i] == pytest.approx(want), (i, m, per, p, rec)
            seen.add((m, rec.result))
    assert {("top_5", "DEAD_HEAT"), ("first_round_leader", "DEAD_HEAT"), ("three_ball", "DEAD_HEAT"), ("matchup", "P"),
            ("matchup", "VOID"), ("outright", "W"), ("make_cut", "W"), ("round_strokes", "P")} <= seen
