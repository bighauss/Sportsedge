"""Offline tests: board pricing, combinations, truth tables, availability and the input ablation."""
import numpy as np
import pandas as pd
import pytest

from research.nfl_unified import ablate_inputs as AB
from research.nfl_unified import inputs as IN
from research.nfl_unified import pricing as PR
from research.nfl_unified import run_eval as R
from research.nfl_unified import score_dk as SD
from research.nfl_unified import summary as S
from research.nfl_unified import truth as T
from research.nfl_unified import volume as V
from research.nfl_unified.test_nfl_unified import data, draws, fixture  # noqa: F401
from research.nfl_unified import game as G
from sportsedge.sim import Leg, combo


def row(market, line="", a=-110, b=-110, player="", **kw):
    return dict(sport="NFL", home="BBB", away="AAA", market=market, period="FG", line=line, price_a=a, price_b=b, player=player, player_id=player, **kw)


def test_every_new_market_prices_on_the_board(draws):  # noqa: F811
    j, g = draws
    wr, dfn = "AAA-WR1", g.home_def[0][0]
    rows = [row("Spread", -3.5), row("Total", 44.5), row("Moneyline"), row("TT_HOME", 23.5), row("Anytime TD", a=120, b=-150, player=wr),
            row("First TD", a=700, b="", player=wr), row("2+ TDs", a=700, b="", player=wr), row("Longest Reception", 20.5, player=wr),
            row("Longest Rush", 9.5, player="AAA-RB1"), row("Longest Completion", 30.5, player=g.home_qb), row("Completions", 19.5, player=g.home_qb),
            row("Interceptions", 0.5, player=g.home_qb) | {"market": "pass_int"}, row("Kicking Points", 7.5, player=g.home_k), row("Field Goals Made", 1.5, player=g.home_k),
            row("Tackles + Assists", 4.5, player=dfn), row("Sacks", 0.5, player=dfn), row("Defensive Interceptions", 0.5, player=dfn),
            row("Rush + Rec Yards", 60.5, player="AAA-RB1")]
    out = PR.board({"AAA@BBB": j}, rows, owner_scope=False)
    assert out["counts"]["PRICED"] == len(rows), [r["reason"] for r in out["rows"] if r["state"] != "PRICED"]
    assert all(r["stake_u"] == 0 and r["official_counted"] == 0 for r in out["rows"])


def test_unknown_player_is_no_model(draws):  # noqa: F811
    out = PR.board({"AAA@BBB": draws[0]}, [row("Receiving Yards", 40.5, player="nobody")], owner_scope=False)
    assert out["counts"]["NO_MODEL"] == 1


def test_half_a_sack_pushes_a_half_line(draws):  # noqa: F811
    j, g = draws
    p = g.home_def[0][0]
    (over, push), (under, push2) = PR.settle(j, "sacks", "FG", 0.5, p, [])
    x = j.col(p, "HALF_SACKS")
    assert (push == (x == 1)).all() and (push2 == push).all()
    assert (over == (x > 1)).all() and (under == (x < 1)).all()


def test_quarter_sack_lines_split_half_sacks_from_whole_ones(draws):  # noqa: F811
    j, g = draws
    p = g.home_def[0][0]
    x = j.col(p, "HALF_SACKS")
    out = PR.board({"AAA@BBB": j}, [row("Sacks", 0.25, player=p), row("Sacks", 0.75, player=p)], owner_scope=False)["rows"]
    for r, need in zip(out, (1, 2)):             # over 0.25 wins on half a sack, over 0.75 needs a whole one
        assert r["sides"][0]["p_win"] == pytest.approx((x >= need).mean())
        assert r["sides"][1]["p_win"] == pytest.approx((x < need).mean()) and r["sides"][0]["p_push"] == 0


def test_player_who_sits_out_is_void(data):  # noqa: F811
    g = fixture(play=(("AAA-WR1", 0.6),))
    j = G.Week(data, "2024-09-20", 2024).simulate(g, n=2000, seed=5)
    G.reconcile(j, g)
    on = j.col("AAA-WR1", "PLAYED") == 1
    assert 0.55 < on.mean() < 0.65 and j.col("AAA-WR1", "TARGETS")[~on].sum() == 0
    s = PR.board({"AAA@BBB": j}, [row("Receiving Yards", 40.5, player="AAA-WR1")], owner_scope=False)["rows"][0]["sides"][0]
    assert s["p_push"] == pytest.approx((~on).mean())
    # the others pick up what he leaves
    assert j.col("AAA-WR2", "TARGETS")[~on].mean() > j.col("AAA-WR2", "TARGETS")[on].mean()


def test_same_game_combination_uses_the_shared_draws(draws):  # noqa: F811
    j, g = draws
    legs = [Leg("OU", "OVER", 220.5, subject=g.home_qb, stat="PASS_YDS"), Leg("ML", "HOME")]
    p = combo.price_combo(j, legs, rule="LOSE")
    assert p["p_win" if "p_win" in p else "p_all_win"] == pytest.approx(j.joint(legs)["p_all_win"])


def test_truth_quarters_and_scorers():
    c = dict(game_id="g", season_type="REG", home_team="H", away_team="A", two_point_attempt=0)
    p = pd.DataFrame([
        dict(c, play_id=1, qtr=1, total_home_score=6, total_away_score=0, touchdown=1, td_team="H", td_player_id="r1", receiver_player_id="r1",
             passer_player_id="q", passing_yards=30, receiving_yards=30),
        dict(c, play_id=2, qtr=2, total_home_score=7, total_away_score=0, touchdown=0),
        dict(c, play_id=3, qtr=4, total_home_score=7, total_away_score=6, touchdown=1, td_team="A", td_player_id="r2", rusher_player_id="r2", rushing_yards=4),
    ]).reindex(columns=T.PBP)
    st = pd.DataFrame({k: 0.0 for k in [*T.SPW, "def_tackles_solo", "def_tackles_with_assist", "def_tackle_assists"]}, index=range(3))
    st["game_id"], st["player_id"], st["team"], st["season_type"] = "g", ["r1", "r2", "q"], ["H", "A", "H"], "REG"
    sn = pd.DataFrame(dict(game_id=["g"] * 3, pfr_player_id=["p1", "p2", "p3"], team=["H", "A", "H"], offense_snaps=50, defense_snaps=0, st_snaps=0, offense_pct=1.0, defense_pct=0.0))
    g, pl = T.season_truth(p, st, sn, pd.Series({"p1": "r1", "p2": "r2", "p3": "q"}))
    g, pl = g.iloc[0], pl.set_index("player_id")
    assert [g[f"HOME_{q}"] for q in ("1Q", "2Q", "3Q", "4Q", "OT")] == [6, 1, 0, 0, 0]
    assert g.AWAY_4Q == 6 and not g.ot
    assert pl.FIRST_TD.to_dict() == {"r1": 1, "r2": 0, "q": 0} and pl.LAST_TD["r2"] == 1 and pl.TDS_1H["r1"] == 1
    assert pl.LONGEST_COMPLETION["q"] == 30 and pl.LONGEST_RUSH["r2"] == 4


def test_play_chance_is_a_probability_that_rises_with_history():
    from research.nfl_unified.game import PARAMS
    x = np.array([0.0, 0.2, 0.6, 1.0])
    p, q = IN.play_chance(x, np.zeros(4), PARAMS["play"]), IN.play_chance(x, np.ones(4), PARAMS["play"])
    assert (np.diff(p) > 0).all() and ((p > 0) & (p < 1)).all() and q[-1] < p[-1]


def test_day_shocks_have_mean_zero_and_unit_scale():
    p = {"dropbacks": 0.3, "runs": -0.1, "pass_yds_eff": 1.0, "rush_yds_eff": 2.0}
    z = np.array(V.shocks(p))
    np.testing.assert_allclose(z.mean(axis=0), 0, atol=1e-12)
    assert np.sqrt((z ** 2).mean(axis=0))[V.FEATURES.index("rush_yds_eff")] == pytest.approx(2.0)


def test_crps_matches_the_definition():
    x, y = np.array([0.0, 1.0, 5.0]), 2.0
    want = np.abs(x - y).mean() - 0.5 * np.abs(x[:, None] - x[None]).mean()
    assert R.crps(x, y) == pytest.approx(want)


def test_history_is_strictly_before_the_date():
    p = pd.DataFrame(dict(game_id=["a", "b", "c"], player_id="x", season=2024, TDS=[1.0, 0.0, 9.0]))
    h = R.History(p, pd.DataFrame(dict(game_id=["a", "b", "c"], date=["2024-01-01", "2024-01-08", "2024-01-15"])))
    assert list(h.last("x", "TDS", "2024-01-15")) == [1.0, 0.0]


def test_naive_baseline_shrinks_to_the_base_rate():
    t = pd.DataFrame(dict(stat="TDS", group="WR", y=[1.0, 0.0, 0.0, 0.0], line=0.5, hits=[0, 0, 0, 16], n_hist=[0, 0, 0, 16]))
    p = S.base_p(t, S.base_table(t, 4.0))
    assert p[0] == pytest.approx(0.25) and p[3] == pytest.approx((16 + 1) / 20)


def test_ablation_finds_a_real_input_and_ignores_noise():
    rng, n = np.random.default_rng(1), 1500
    f = pd.DataFrame({"game_id": np.repeat(np.arange(n // 2), 2), "season": np.repeat([2020, 2021, 2022], n // 3), "n": 11.0})
    for c in {c for g in AB.GROUPS.values() for c in g} | {"s_" + t for t in AB.TARGETS}:
        f[c] = rng.normal(size=n)
    for t in AB.TARGETS:
        f["y_" + t] = f["s_" + (t if t != "fga" else "pace")] + rng.normal(size=n) + (0.6 * f.pressure_def if t == "sack_eff" else 0)
    r = AB.run(f, [2022])
    assert list(r[r.keep].group) == ["pressure"] and list(r[r.keep].target) == ["sack_eff"]


def test_dk_result_signs():
    tg = pd.DataFrame([dict(game_id="g", **{f"HOME_{q}": 7 for q in ("1Q", "2Q", "3Q", "4Q")}, HOME_OT=0, **{f"AWAY_{q}": 3 for q in ("1Q", "2Q", "3Q", "4Q")}, AWAY_OT=0)]).set_index("game_id")
    tp = {("g", "x"): {"TDS": 1.0, "REC_YDS": 40.0, "REC_YDS_1H": 10.0}}
    f = lambda m, raw, line="", pid="", per="FG": SD.result(dict(gid="g", market=m, raw=raw, line=line, player_id=pid, period=per), tg, tp)  # noqa: E731
    assert f("SPREAD", "Spread", -15.5) == 1 and f("SPREAD", "Spread", -16) == 0 and f("ML", "Moneyline") == 1 and f("TOTAL", "Total", 40.5) == -1
    assert f("ALT_TT_AWAY", "Alt Team Total", 11.5) == 1 and f("Receiving Yards", "Receiving Yards", 9.5, "x", "1H") == 1
    assert f("Anytime TD", "Anytime TD", "", "x") == 1 and f("Anytime TD", "Anytime TD", "", "ghost") is None
