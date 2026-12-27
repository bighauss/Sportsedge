import math, pathlib, sys
import pandas as pd
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import td_share as M

UNI = {"q": "QB", "r1": "RB", "r2": "RB", "r3": "RB", "w1": "WR", "w2": "WR", "t": "TE"}
PRIOR = {"QB": .1, "RB": .6, "WR": .2, "TE": .1}


def test_shares_sum_to_one_and_prior_mass_is_not_repeated_per_player():
    s = M.two_stage({}, UNI, PRIOR)
    assert sum(s.values()) == pytest.approx(1)
    assert sum(s[p] for p in ("r1", "r2", "r3")) == pytest.approx(.6)      # group prior once, not three times


def test_within_group_formula():
    s = M.two_stage({"r1": 6, "r2": 2}, UNI, PRIOR)
    grp = (8 + 10 * .6) / 18
    assert s["r1"] == pytest.approx(grp * (6 + 2) / (8 + 6))


def test_absent_player_share_moves_to_active_players():
    counts = {"r1": 10, "r2": 5}
    out = M.two_stage(counts, {k: v for k, v in UNI.items() if k != "r1"}, PRIOR)
    assert "r1" not in out and sum(out.values()) == pytest.approx(1)
    assert out["r2"] > M.two_stage(counts, UNI, PRIOR)["r2"]


def _world(late_td):
    """Three seasons of prior games, then two test games; `late_td` changes only the last game."""
    games, tds, opp, snapped, scorers = [], {"rush": {}, "pass": {}}, {"rush": {}, "pass": {}}, {}, {}
    for s in (2018, 2019, 2020, 2021):
        for w in (1, 2):
            gid = f"{s}_0{w}_AA_BB"
            games.append(dict(game_id=gid, season=s, season_type="REG", week=w, game_date=f"{s}-09-0{w}", home_team="BB", away_team="AA"))
            for t in ("AA", "BB"):
                last = s == 2021 and w == 2
                who = ("w" if late_td else "r") if last else "r"
                tds["rush"][gid, t], tds["pass"][gid, t] = {t + who: 1}, {t + "w": 1}
                opp["rush"][gid, t], opp["pass"][gid, t] = {t + "r": 4}, {t + "w": 3, t + "t": 1}
                snapped[gid, t] = {t + x for x in "qrwt"}
                scorers.setdefault(gid, set()).update({t + who, t + "w"})
    g = {"q": "QB", "r": "RB", "w": "WR", "t": "TE"}
    return dict(games=pd.DataFrame(games), opp=opp, tds=tds, scorers=scorers, dst={("2019_01_AA_BB", "AA")}, snapped=snapped, offense=snapped,
                active={(s, w, t): {t + x: g[x] for x in g} for s in (2018, 2019, 2020, 2021) for w in (1, 2) for t in ("AA", "BB")},
                grp={(s, t + x): g[x] for s in (2018, 2019, 2020, 2021) for t in ("AA", "BB") for x in g})


R2 = {f"2021_0{w}_AA_BB": {"AA": 20., "BB": 24.} for w in (1, 2)}


def test_team_expected_tds_are_conserved():
    df, _, _ = M.predict(_world(False), R2, 2021, 2021)
    for (g, t), x in df[df.grp != "DST"].groupby(["game_id", "team"]):
        assert x.mu.sum() == pytest.approx(R2[g][t] * .114)
    assert (df.p - (1 - (-df.mu).map(math.exp))).abs().max() < 1e-12


def test_a_game_never_uses_its_own_result():
    a, b = (M.predict(_world(x), R2, 2021, 2021)[0] for x in (False, True))
    assert (a.y != b.y).any()
    for c in ("p", "p25", "p75", "base", "own"):
        assert a[c].tolist() == b[c].tolist()


def test_baseline_is_share_of_games_not_td_count():
    _, base, _ = M.predict(_world(False), R2, 2021, 2021)
    assert base[2021]["RB"] == 1 and base[2021]["QB"] == 0 and base[2021]["DST"] == pytest.approx(1 / 12)
