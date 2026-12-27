"""Offline tests on synthetic drives: no downloaded file, no price."""
import numpy as np
import pandas as pd
import pytest

from research.cfb_drive_sim import drive_sim as D
from research.cfb_drive_sim import evaluate_sim as E
from research.cfb_drive_sim import ratings as R

CAT_P = dict(TD=.27, FG=.09, MFG=.03, PUNT=.36, TO=.10, DOWNS=.07, EOH=.066, DEFTD=.012, SAFETY=.002)


def synth(n_games=500, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for g in range(n_games):
        season, diff = 2023 + g % 2, 0
        for half in (0, 1):
            left, home = 1800, bool((g + half) % 2)
            while left > 0:
                s = rng.normal(2.2, .5)
                p = np.array(list(CAT_P.values()))
                p[0] *= np.exp(.6 * (s - 2.2))
                p[6] = 0 if left > 200 else .3
                c = list(CAT_P)[rng.choice(9, p=p / p.sum())]
                el = left if c == "EOH" else min(left, int(rng.integers(40, 280)))
                rows.append(dict(game_id=g, season=season, home=home, cat=c, ot=False, half=half, left=left,
                                 ytg=int(rng.integers(40, 90)), el=el, diff=diff if home else -diff,
                                 op={"TD": 7, "FG": 3}.get(c, 0), dp={"DEFTD": 7, "SAFETY": 2}.get(c, 0),
                                 plays=int(el // 25 + 1), yds=int(rng.integers(0, 60)), s=s, spp=26.0, nt=False))
                diff += (rows[-1]["op"] - rows[-1]["dp"]) * (1 if home else -1)
                left -= el
                home = home if c == "DEFTD" else not home
    d = pd.DataFrame(rows)
    d["lastinhalf"] = (d.game_id != d.game_id.shift(-1)) | (d.half != d.half.shift(-1))
    ot = pd.DataFrame([dict(rows[0], game_id=9000 + i // 2, ot=True, cat=c, ytg=25)
                       for i, c in enumerate(["TD", "TD", "FG", "TD", "PUNT", "FG", "TD", "TO"] * 5)])
    return pd.concat([d, ot], ignore_index=True)


@pytest.fixture(scope="module")
def params():
    td = pd.DataFrame({"pts": [7] * 93 + [6] * 5 + [8] * 2, "diff": 0, "q4": False})
    return D.fit(synth(), td, ref_season=2024)


def game(**k):
    return dict(dict(s_home=2.2, s_away=2.2, spp_home=26.0, spp_away=26.0, neutral=False, season=2025), **k)


def test_softmax_recovers_class_shares():
    rng = np.random.default_rng(1)
    x = np.c_[np.ones(6000), rng.normal(size=6000)]
    z = x @ np.array([[.5, -.4, 0], [1.0, -.7, 0]])
    p = np.exp(z) / np.exp(z).sum(1, keepdims=True)
    y = (rng.random(6000)[:, None] > p.cumsum(1)).sum(1).clip(0, 2)
    b = D.softmax_fit(x, y, np.ones(6000), 3)
    assert np.allclose(b, [[.5, -.4, 0], [1.0, -.7, 0]], atol=.12)


def test_points_reconcile_and_never_end_level(params):
    r = D.simulate(params, [game(), game(s_home=3.0, s_away=1.4)], 3000, 5)
    pts = r["pts"].sum(3)
    assert (pts[:, :, 0] != pts[:, :, 1]).all() and (r["pts"] >= 0).all()
    reg_tie = r["pts"][..., :4].sum(3)
    assert ((reg_tie[..., 0] == reg_tie[..., 1]) == (r["pts"][..., 4].sum(2) > 0)).all()
    tds = r["otd"] + r["dtd"]
    assert (pts >= 6 * tds + 3 * r["fg"]).all()
    assert ((r["first_td"] == -1) == (tds.sum(2) == 0)).all()
    m = (pts[:, :, 0] - pts[:, :, 1]).mean(1)
    assert m[1] > m[0] + 5


def test_same_seed_same_draws_and_neutral_site_is_symmetric(params):
    a, b = (D.simulate(params, [game(neutral=True)], 4000, 9) for _ in range(2))
    assert all((a[k] == b[k]).all() for k in a)
    m = a["pts"].sum(3)[0]
    d = m[:, 0] - m[:, 1]
    assert abs(d.mean()) < 4 * d.std() / np.sqrt(len(d))


def test_missing_strength_is_refused(params):
    with pytest.raises(ValueError, match="NO_DATA"):
        D.simulate(params, [game(s_home=float("nan"))], 10, 1)


@pytest.mark.parametrize("season,rule", [(2018, (3, 99)), (2020, (3, 5)), (2021, (2, 3)), (2026, (2, 3))])
def test_overtime_rules_by_season(season, rule):
    assert D.ot_rule(season) == rule


def test_overtime_scores_are_possible(params):
    rng = np.random.default_rng(3)
    n = 4000
    pts = np.zeros((n, 2, 5), np.int32)
    out = {k: np.zeros((n, 2), np.int32) for k in ("fg", "otd", "dtd")}
    D._overtime(params, np.arange(n), np.zeros((n, 2)), np.full(n, 2025), pts, out, np.full(n, -1, np.int8), rng)
    ot = pts[:, :, 4]
    assert (ot[:, 0] != ot[:, 1]).all()
    assert set(np.abs(ot[:, 0] - ot[:, 1])) <= set(range(1, 9))


def test_joint_draws_periods_add_up(params):
    r = D.simulate(params, [game()], 2000, 4)
    j = D.to_joint(r, 0, event_id="t", seed=4, asof_utc="2026-09-01T00:00:00Z", inputs_sha256="0" * 64)
    for t in ("HOME", "AWAY"):
        j.reconcile((t, "POINTS", "REG"), [(t, "POINTS", q) for q in ("1Q", "2Q", "3Q", "4Q")])
        j.reconcile((t, "POINTS", "FG"), [(t, "POINTS", "1H"), (t, "POINTS", "2H")])
    assert (j.col("HOME", "FIRST_TD") + j.col("AWAY", "FIRST_TD")).max() == 1


def test_ratings_ignore_the_future():
    rng = np.random.default_rng(2)
    n = 900
    tg = pd.DataFrame({"o": rng.integers(0, 12, n), "d": rng.integers(0, 12, n), "neutral_site": False, "home": True,
                       "day": np.sort(rng.uniform(1000, 1100, n)), "season": 2018, "pts": rng.normal(28, 10, n)})
    kw = dict(half_life=100, season_keep=.5, ridge=1.0)
    a, _ = R.walk_forward(tg, ("pts",), [2018], **kw)
    cut = int(n * .7)
    late = tg.assign(pts=np.where(np.arange(n) >= cut, 999.0, tg.pts))
    b, _ = R.walk_forward(late, ("pts",), [2018], **kw)
    first = R.block_of(tg.day)[cut]
    same = R.block_of(tg.day) <= first
    assert np.allclose(a[same], b[same], equal_nan=True) and np.isfinite(a[same]).any()


def test_dk_table_needs_mirrored_spreads():
    x = pd.DataFrame([("A@B", "B", "spread", -3.5, None), ("A@B", "A", "spread", 3.5, None), ("A@B", "over", "total", 50, None),
                      ("A@B", "under", "total", 50, None), ("A@B", "B", "money_line", None, -150), ("A@B", "A", "money_line", None, 130)],
                     columns=["game_desc", "abbr", "market_type", "lines", "odds"]).assign(book="DraftKings", game_id=1.0)
    t = E.dk_games(x)
    assert t.dk_spread[1] == -3.5 and t.dk_total[1] == 50 and abs(t.dk_pwin[1] - .6 / (.6 + 100 / 230)) < 1e-9
    x.loc[1, "lines"] = 4.5
    assert np.isnan(E.dk_games(x).dk_spread[1])
    assert E.dk_games(x.assign(book="Bovada")).empty


def test_no_benchmark_is_no_data():
    r = pd.DataFrame({"p": [1.0], "b": [np.nan], "a": [2.0], "block": ["w1"]})
    assert E.vs(r, "p", "b", "a") == {"n": 0, "state": "NO_DATA"} == E.vs_prob(r, "p", "b", [True])


def test_talent_uses_only_classes_signed_by_the_season():
    from research.cfb_drive_sim import pregame
    r = pd.DataFrame([dict(season=y, team_id=t, grade=70.0 + 5 * t) for y in range(2018, 2022) for t in (1, 2, 3) for _ in range(6)])
    a = pregame.talent_scores(r, [2021])
    late = pd.concat([r, pd.DataFrame([dict(season=2022, team_id=1, grade=100.0)] * 50)])
    assert a == pregame.talent_scores(late, [2021]) and a[3, 2021] > a[1, 2021]
    tg = pd.DataFrame({"o": [3, 1, 3], "d": [1, 3, -1], "season": 2021, "day": [0.0, 0.0, 84.0]})
    c = pregame.talent_columns(tg, a)
    assert c.Tgap[0] == -c.Tgap[1] > 0 and c.Tfade[0] == c.Tgap[0] and c.Tfade[2] == 0 and c.Tgap[2] == a[3, 2021] + 2
