"""The NFL ledger's own pricing math, checked by hand-written formulas (mutation check, Dec 26 2026).
Before this file cover(), pois_ge(), every away/Under/1H row and every frozen constant could change and no test failed.
Made-up teams and prices."""
import copy
import math
import sys
from pathlib import Path
from statistics import NormalDist

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runit_ledger as L  # noqa: E402

G = dict(away="AAA", home="BBB", spread=-3.0, sp_a=-105, sp_h=-115, total=44, o=-112, u=-108, ml_a=150, ml_h=-170,
         h1_spread=-1.5, h1_a=-120, h1_h=100, h1_total=21.5, h1_o=-105, h1_u=-115, h1_ml_a=120, h1_ml_h=-140)
PROJ = (20.0, 26.0)              # margin BBB +6, total 46
ABBR = {"Aces": "AAA", "Bees": "BBB"}
imp = lambda o: 100 / (o + 100) if o > 0 else -o / (100 - o)
nv = lambda a, b: imp(a) / (imp(a) + imp(b))
pay = lambda o: o / 100 if o > 0 else 100 / -o


def above(mu, sd, x):
    return 1 - NormalDist(mu, sd).cdf(x)


def prop(**kw):
    return dict(dict(file="8.03.35", game=("Aces", "Bees"), player="Joe Doe", line=50, odds=-110), **kw)


def test_frozen_constants():
    assert (L.SD_MARGIN, L.SD_TOTAL, L.SD_1H, L.H1_TIE, L.BLEND_MODEL, L.ONE_SIDED_VIG) == (13.5, 13.0, 9.5, .07, .3, 1.045)
    assert (L.EV_MIN, L.EV_MAX, L.OVERROUND_RANGE, L.IMAGE_TOP_N, L.IMAGE_MAX_PROPS_PER_GAME) == (.02, .25, (-.005, .25), 20, 3)
    assert {k: v[1:] for k, v in L.PROP_MARKETS.items()} == {
        "8.03.30": (.28, .6, "n"), "8.03.35": (.65, .6, "n"), "8.03.40": (.5, .6, "n"), "8.03.46": (.45, .6, "n"),
        "8.03.53": (0, 1.0, "p"), "8.03.59": (.5, .6, "n")}


def test_every_game_row_against_hand_formulas():
    rows = {(r["market"], r["selection"]): r for r in L.game_rows(G, PROJ)}
    q = above(3.0, 9.5, 0)                       # first half margin is half of 6
    push3 = above(6, 13.5, 2.5) - above(6, 13.5, 3.5)
    push44 = above(46, 13, 43.5) - above(46, 13, 44.5)
    want = {
        ("Spread", "BBB -3"): (above(6, 13.5, 3.5), push3, nv(-115, -105), -115),
        ("Spread", "AAA +3"): (1 - above(6, 13.5, 2.5), push3, nv(-105, -115), -105),
        ("Total", "Over 44"): (above(46, 13, 44.5), push44, nv(-112, -108), -112),
        ("Total", "Under 44"): (1 - above(46, 13, 43.5), push44, nv(-108, -112), -108),
        ("Moneyline", "BBB ML"): (above(6, 13.5, 0), 0, nv(-170, 150), -170),
        ("Moneyline", "AAA ML"): (1 - above(6, 13.5, 0), 0, nv(150, -170), 150),
        ("1H Spread", "BBB 1H -1.5"): (above(3, 9.5, 1.5), 0, nv(100, -120), 100),
        ("1H Spread", "AAA 1H +1.5"): (1 - above(3, 9.5, 1.5), 0, nv(-120, 100), -120),
        ("1H Total", "1H Over 21.5"): (above(23, 9.5, 21.5), 0, nv(-105, -115), -105),
        ("1H Total", "1H Under 21.5"): (1 - above(23, 9.5, 21.5), 0, nv(-115, -105), -115),
        ("1H ML", "BBB 1H ML"): (q * .93, .07, nv(-140, 120), -140),
        ("1H ML", "AAA 1H ML"): ((1 - q) * .93, .07, nv(120, -140), 120)}
    assert set(rows) == set(want)
    for key, (win, push, market, odds) in want.items():
        r = rows[key]
        assert (r["model_p"], r["p_push"], r["market_p"]) == pytest.approx((win, push, market), abs=1e-12), key
        assert r["odds"] == odds and r["p_push"] == pytest.approx(push, abs=1e-12)
        assert r["raw_ev"] == pytest.approx(win * pay(odds) - (1 - win - push)), key
        b = .3 * win + .7 * market * (1 - push)
        assert r["blended_ev"] == pytest.approx(b * pay(odds) - (1 - b - push)), key
    assert {k[1] for k, r in rows.items() if r["status"]} == {"Under 44", "1H Under 21.5"}
    assert {r["filter_basis"] for r in rows.values() if "filter_basis" in r} == {"v3_note_1dp"}


def test_poisson_and_count_props():
    for lam, k in ((1.4, 1), (1.4, 2), (2.3, 4)):
        assert L.pois_ge(lam, k) == pytest.approx(sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(k, 60)))
    r = L.prop_row(prop(file="8.03.53", line=2, odds=-110, under=-110), "AAA@BBB", (20, 26), 46)
    assert (r["model_p"], r["market_p"]) == pytest.approx((.5, .5)) and L.pois_ge(r["market_mean"], 2) == pytest.approx(.5)
    up = L.prop_row(prop(file="8.03.53", line=2, odds=-110, under=-110), "AAA@BBB", (22, 28.6), 46)
    assert up["model_mean"] == pytest.approx(r["market_mean"] * 1.1)


@pytest.mark.parametrize("code,cv", [("8.03.30", .28), ("8.03.35", .65), ("8.03.40", .5), ("8.03.46", .45), ("8.03.59", .5)])
def test_yardage_prop_against_hand_formula(code, cv):
    r = L.prop_row(prop(file=code, odds=120, under=-150), "AAA@BBB", (25, 30.2), 46)
    pm = nv(120, -150)
    m = 49.5 / (1 - cv * NormalDist().inv_cdf(pm))            # P(N(m, cv*m) > 49.5) = pm
    mm = m * (1 + .6 * (55.2 / 46 - 1))
    p = 1 - NormalDist(mm, cv * mm).cdf(49.5)
    assert (r["market_p"], r["market_mean"], r["model_mean"], r["model_p"]) == pytest.approx((pm, m, mm, p))
    assert r["raw_ev"] == pytest.approx(p * 2.2 - 1) and r["blended_ev"] == pytest.approx((.3 * p + .7 * pm) * 2.2 - 1)
    assert (r["status"] is None) == (mm >= 49.5) and r["p_push"] == 0


def test_a_one_sided_prop_takes_the_assumed_vig_off():
    r = L.prop_row(prop(odds=-150), "AAA@BBB", (20, 26), 46)
    assert r["market_p"] == pytest.approx(.6 / 1.045) and r["vig_basis"] == "assumed_one_sided_1.045"


def test_malformed_games_and_props_are_named():
    bad = lambda **kw: L._bad_game(dict(G, **kw))
    assert bad() == "" and bad(away=5) == bad(home=5) == bad(away="BBB") == "invalid_input:teams"
    assert bad(spread="-3") == "invalid_input:spread" and bad(h1_spread=float("nan")) == "invalid_input:h1_spread"
    assert bad(total=0) == bad(total=-44) == "invalid_input:total" and bad(h1_total=1) == ""
    p = lambda **kw: L._bad_prop(prop(**kw))
    assert p() == "" and p(line=1000) == p(line=1) == ""
    assert p(line=1000.5) == p(line=0) == p(line=-1) == p(line="50") == p(line=float("inf")) == "invalid_input:line"
    assert p(file=5) == p(file=["8.03.35"]) == "invalid_input:file" and p(player=7) == p(player="  ") == "invalid_input:player"
    assert p(game="AB") == p(game=("Aces",)) == p(game=("Aces", "")) == p(game=("Aces", 3)) == "invalid_input:game"
    for v in ("ab", (20,), (20, 21, 22), (20, float("nan")), (20, "26"), (-1, 20)):
        assert L._bad_proj(v) == "invalid_input:projection"
    assert L._bad_proj((0, .5)) == ""


def test_pair_range_and_favourites():
    assert L.pair_refusal(-110, -110) == "" and L.pair_refusal(-170, -170).startswith("novig_sum") and L.pair_refusal(105, 105).startswith("novig_sum")
    assert L.pair_refusal(-160, -160) == "" and L.pair_refusal(100, 101) == ""
    f = L._favourites_disagree
    assert f(-2.5, -150, 130) and f(2.5, 130, -150) and not f(-2.5, 130, -150) and not f(2, 130, -150) and not f(-7, -110, -110)


def test_one_position_per_signal_best_blend_first():
    mk = lambda market, sel, raw, bl, **k: dict(game="A@B", kind="game", market=market, selection=sel, raw_ev=raw, blended_ev=bl,
                                                status=None, qualifies=False, **k)
    rows = [mk("Spread", "B -3", .10, .03), mk("Moneyline", "B ML", .09, .05), mk("1H Spread", "B 1H -1.5", .08, .01),
            mk("Moneyline", "A ML", .02, .001), mk("Total", "Over 44", .25, .04), mk("1H Total", "1H Over 21.5", .06, .06),
            mk("Total", "Under 44", .07, .002), mk("Alt Spread", "A +7", .2501, .05), mk("Spread", "A +3", .0199, .05),
            mk("Alt Spread", "A +9", 0.0, .05), mk("Spread", "C +3", .05, 0.0), mk("Spread", "D +3", .001, .001)]
    assert L.qualify(rows) is rows
    assert [r["status"] for r in rows] == ["deduped_same_signal", "on_card", "deduped_same_signal", "on_card", "deduped_same_signal",
                                          "on_card", "on_card", "held_outlier_ev_gt_25pct", "below_2pct", "negative_ev",
                                          "nonpositive_blended_ev", "below_2pct"]
    assert [r["qualifies"] for r in rows] == [r["status"] == "on_card" for r in rows]


def test_display_takes_twenty_by_raw_ev_and_three_props_a_game():
    rows = [dict(game=f"G{i}", kind="game", qualifies=True, raw_ev=i / 1000) for i in range(25)]
    assert L.mark_display(rows) is rows
    assert [r["display_rank"] for r in rows] == [None] * 5 + list(range(20, 0, -1))
    rows = [dict(game="G", kind="prop", qualifies=True, raw_ev=e) for e in (.03, .09, .05, .07)] + [dict(game="G", kind="game", qualifies=True, raw_ev=.01)]
    assert [r["display_rank"] for r in L.mark_display(rows)] == [None, 1, 3, 2, 4]


def test_build_keeps_rejected_rows_off_the_card_and_reads_the_default_rounding():
    rows, s = L.build_ledger([G], [prop(), prop(game=("Zeds", "Bees")), prop(game=("Aces", "Zeds"))], {"AAA@BBB": PROJ}, ABBR)
    assert s["filter_basis"] == "v3_note_1dp" and s["attempted_rows"] == len(rows) == 15
    assert [r["reject_reason"] for r in rows if r["reject_reason"] == "unknown_team"] == ["unknown_team"] * 2
    bad = copy.deepcopy(G)
    bad["o"] = 5
    for games, proj in (([G], {}), ([bad], {"AAA@BBB": PROJ})):
        rows, _ = L.build_ledger(games, [prop()], proj, ABBR)
        assert rows and all(r["qualifies"] is False and r["on_image"] is False for r in rows if r["status"] == "rejected_input")
    near = dict(G, total=44.5)                              # 44.54 against 44.5: v3 reads its own one-decimal note
    assert {r["status"] for r in L.game_rows(near, (20, 24.54)) if r["market"] == "Total"} == {"filtered_contradicts_projection"}
    assert [r["status"] for r in L.game_rows(near, (20, 24.54), False) if r["market"] == "Total"] == [None, "filtered_contradicts_projection"]


def test_ledger_refuses_a_lost_row(monkeypatch):
    monkeypatch.setattr(L, "game_rows", lambda *a, **k: [])
    with pytest.raises(AssertionError, match="denominator"):
        L.build_ledger([G], [], {"AAA@BBB": PROJ}, ABBR)


def test_whole_number_first_half_lines_refund_the_push():
    rows = {r["selection"]: r for r in L.game_rows(dict(G, h1_spread=-3, h1_total=21), PROJ)}
    for a, b, mu, x in (("1H Over 21", "1H Under 21", 23, 21), ("BBB 1H -3", "AAA 1H +3", 3, 3)):
        win, push = above(mu, 9.5, x + .5), above(mu, 9.5, x - .5) - above(mu, 9.5, x + .5)
        assert (rows[a]["model_p"], rows[a]["p_push"]) == (pytest.approx(win), pytest.approx(push))
        assert (rows[b]["model_p"], rows[b]["p_push"]) == (pytest.approx(1 - win - push), pytest.approx(push))
