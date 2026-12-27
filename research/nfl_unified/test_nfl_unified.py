"""Offline tests on synthetic play-by-play. No real data, no prices."""
import numpy as np
import pandas as pd
import pytest

from research.nfl_unified import defense as DF
from research.nfl_unified import drives as D
from research.nfl_unified import engine as E
from research.nfl_unified import game as G
from research.nfl_unified import players as PL
from research.nfl_unified import synthetic as S
from research.nfl_unified import volume as V
from sportsedge.sim import Leg


@pytest.fixture(scope="module")
def data():
    qb = frozenset(S.roster(t)["QB"] for t in S.TEAMS)
    pbp = pd.concat([S.season_pbp(y, 8) for y in (2022, 2023, 2024)], ignore_index=True)
    dr, pl = D.parse(pbp, qb)
    off, dfn = S.snaps(dr)
    stats = pd.DataFrame({"game_id": dfn.game_id, "player_id": dfn.player_id, "sacks": 0.2, "tackles": 4.0, "ints": 0.05})
    press = pd.DataFrame({"game_id": dfn.game_id, "player_id": dfn.player_id, "pressures": 1.0})
    d = G.Data(dr, pl, PL.player_games(dr, pl, off), DF.player_games(stats, dfn, press), "0" * 64)
    d.pbp = pbp
    return d


def fixture(**kw):
    a, b = S.roster("AAA"), S.roster("BBB")
    skill = lambda r: tuple((p, q) for q in ("RB", "WR", "TE") for p in r[q])  # noqa: E731
    dfn = lambda r: tuple((p, ("DE", "DT", "LB", "CB", "S")[i % 5]) for i, p in enumerate(r["DEF"]))  # noqa: E731
    x = dict(game_id="g1", season=2024, home="AAA", away="BBB", mu_home=26.0, mu_away=20.0, home_qb=a["QB"], away_qb=b["QB"],
             home_skill=skill(a), away_skill=skill(b), home_def=dfn(a), away_def=dfn(b), home_k=a["K"], away_k=b["K"])
    return G.Game(**dict(x, **kw))


@pytest.fixture(scope="module")
def draws(data):
    g = fixture()
    return G.Week(data, "2024-09-20", 2024).simulate(g, n=3000, seed=5), g


def test_parse_keeps_every_point_and_yard(data):
    p, dr, pl = data.pbp, data.drives, data.plays
    final = p.groupby("game_id")[["total_home_score", "total_away_score"]].last().sum().sum()
    assert dr.off_pts.sum() + dr.def_pts.sum() == final
    assert pl.yards[pl.kind == D.CMP].sum() == p.passing_yards.sum()
    assert pl.yards[np.isin(pl.kind, (D.RUN, D.QBRUN))].sum() == p.rushing_yards.sum()
    assert dr.elapsed.min() >= 0


def test_parse_refuses_missing_columns(data):
    with pytest.raises(D.NoData):
        D.parse(data.pbp.drop(columns=["air_yards"]))


def test_draws_reconcile_and_repeat(data, draws):
    j, g = draws
    assert G.reconcile(j, g)
    again = G.Week(data, "2024-09-20", 2024).simulate(g, n=3000, seed=5)
    assert again.digest() == j.digest()
    assert G.Week(data, "2024-09-20", 2024).simulate(g, n=3000, seed=6).digest() != j.digest()


def test_team_means_follow_the_anchor(data):
    g = fixture(mu_home=20.0, mu_away=14.0)
    j = G.Week(data, "2024-09-20", 2024, {"steps": 5}).simulate(g, n=4000, seed=5)
    assert abs(j.col("HOME", "POINTS").mean() - g.mu_home) < 1.0
    assert abs(j.col("AWAY", "POINTS").mean() - g.mu_away) < 1.0


def test_later_games_cannot_change_a_projection(data):
    """Point in time: corrupt everything on or after the date and nothing moves."""
    date, g = "2024-09-12", fixture()
    a = G.Week(data, date, 2024).simulate(g, n=300, seed=3)
    dr, pl, off, dfn = (x.copy() for x in (data.drives, data.plays, data.offense, data.defense))
    late = (dr.date >= date).to_numpy()
    dr.loc[late, ["off_pts", "elapsed"]] = 0
    pl.loc[np.isin(pl.drive, dr.idx[late]), "yards"] = 99
    off.loc[off.date >= date, ["tgt", "run"]] = 50.0
    dfn.loc[dfn.date >= date, ["ss", "ts", "ps", "its", "tps_n"]] = 1.0
    b = G.Week(G.Data(dr, pl, off, dfn, data.digest), date, 2024).simulate(g, n=300, seed=3)
    assert a.digest() == b.digest()


def test_quarters_and_overtime(draws):
    j, _ = draws
    ot = j.col("HOME", "OVERTIME") == 1
    reg_tie = j.col("HOME", "POINTS", "REG") == j.col("AWAY", "POINTS", "REG")
    assert (ot == reg_tie).all()
    q = sum(j.col("HOME", "POINTS", x) for x in ("1Q", "2Q", "3Q", "4Q"))
    assert (q == j.col("HOME", "POINTS", "REG")).all()
    assert (j.col("HOME", "POINTS", "2H")[~ot] == (j.col("HOME", "POINTS", "3Q") + j.col("HOME", "POINTS", "4Q"))[~ot]).all()


def test_first_last_and_half_touchdowns(draws):
    j, g = draws
    subjects = [k[0] for k in j.keys() if k[1] == "FIRST_TD" and k[0] not in ("HOME", "AWAY", "NONE")]
    first, last = (sum(j.col(s, c) for s in subjects) for c in ("FIRST_TD", "LAST_TD"))
    none = j.col("NONE", "FIRST_TD")
    assert ((first == 1 - none) & (last == first)).all()
    one = j.col("HOME", "TDS") + j.col("AWAY", "TDS") == 1
    for s in subjects:
        assert (j.col(s, "FIRST_TD")[one] == j.col(s, "LAST_TD")[one]).all()
        assert (j.col(s, "TDS") == j.col(s, "TDS", "1H") + j.col(s, "TDS", "2H")).all()
        assert (j.col(s, "FIRST_TD") <= j.col(s, "TDS")).all()


def test_starting_quarterback_owns_the_passing_pool(draws):
    j, g = draws
    share = j.col(g.home_qb, "PASS_ATT").sum() / j.col("HOME", "PASS_ATT").sum()
    assert 0.9 < share < 1.0


def test_new_starter_gets_the_role(data):
    j = G.Week(data, "2024-09-20", 2024).simulate(fixture(home_qb="NEW-QB"), n=500, seed=5)
    assert j.col("NEW-QB", "PASS_ATT").sum() / j.col("HOME", "PASS_ATT").sum() > 0.9


def test_missing_player_gives_his_volume_away(data):
    g = fixture()
    w = G.Week(data, "2024-09-20", 2024)
    out = "AAA-WR1"
    a, b = w.simulate(g, n=2000, seed=5), w.simulate(fixture(home_skill=tuple(x for x in g.home_skill if x[0] != out)), n=2000, seed=5)
    assert b.col("AAA-WR2", "REC_YDS").mean() > a.col("AAA-WR2", "REC_YDS").mean()
    assert G.reconcile(b, fixture(home_skill=tuple(x for x in g.home_skill if x[0] != out)))


def test_kicking_and_defense_come_from_the_same_plays(draws):
    j, g = draws
    assert (j.col(g.home_k, "KICKING_POINTS") == 3 * j.col("HOME", "FG_MADE") + j.col("HOME", "XP_MADE")).all()
    dfn = [p for p, _ in g.home_def] + ["HOME_DEF_OTHER"]
    assert (sum(j.col(p, "HALF_SACKS") for p in dfn) == 2 * j.col("AWAY", "SACKED")).all()
    assert (sum(j.col(p, "DEF_INTERCEPTIONS") for p in dfn) == j.col("AWAY", "INTERCEPTIONS")).all()
    assert (sum(j.col(p, "TACKLES_ASSISTS") for p in dfn) == j.col("HOME", "TACKLES_ASSISTS")).all()


def test_longest_plays_bound_the_totals(draws):
    j, g = draws
    for p, _ in g.home_skill:
        n, y, m = (j.col(p, s) for s in ("RECEPTIONS", "REC_YDS", "LONGEST_RECEPTION"))
        assert (y <= n * m).all() and (m[n == 0] == 0).all()
    top = np.max([j.col(p, "LONGEST_RECEPTION") for p, _ in g.home_skill] + [j.col("HOME_OTHER", "LONGEST_RECEPTION")], axis=0)
    qb = np.maximum(j.col(g.home_qb, "LONGEST_COMPLETION"), j.col("HOME_QB2", "LONGEST_COMPLETION"))
    assert (top == qb).all()


def test_quarterback_and_receiver_move_together(draws):
    j, g = draws
    c = j.correlation([(g.home_qb, "PASS_YDS"), ("AAA-WR1", "REC_YDS")])[0, 1]
    assert c > 0.2
    p = j.joint([Leg("OU", "OVER", 220.5, subject=g.home_qb, stat="PASS_YDS"), Leg("OU", "OVER", 50.5, subject="AAA-WR1", stat="REC_YDS")])
    assert p["p_all_win"] > p["p_independent"]


def test_tilt_moves_the_mean_and_keeps_outcome_shares(data):
    r = V.residualise(data.features, data.cells, np.ones(len(data.drives), bool))
    w = np.ones(len(r))
    shift = np.zeros(8)
    shift[0] = 0.3
    lw = V.tilt(r, data.cells, w, shift)
    a = np.exp(lw)
    assert (a @ r[:, 0]) / a.sum() - r[:, 0].mean() == pytest.approx(0.3, abs=0.08)
    m = data.cells.max() + 1
    np.testing.assert_allclose(np.bincount(data.cells, a, m), np.bincount(data.cells, minlength=m), rtol=1e-9)


def test_pool_needs_history(data):
    with pytest.raises(D.NoData):
        E.Pool(data.drives.iloc[:0], 2024)
