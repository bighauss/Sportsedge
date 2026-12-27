"""Offline tests of the player layer on synthetic box scores."""
import numpy as np
import pandas as pd
import pytest

from research.cfb_drive_sim import players as P
from sportsedge.sim import JointDraws, Leg

TP = {"prate": [1.0, -.04, 0.0], "prate_sd": .4, "pyds": [.58, -4.0], "pyds_sd": 40.0, "cp": [.84, .02, .1], "cp_sd": .09,
      "ptd": [.88, -.01], "pint": .63, "plays": .98}
LG = {"start": [[.9] * 400, [1.0] * 400, [.8] * 400], "ypc": 4.4, "ypc_qb": 2.4, "ypr": 12.0, "rtd": .045, "retd": .085}
RATE = {"e_prate": .47, "e_ypa": 7.3, "e_ypc": 4.4, "e_cp": .61}


def box(games=6):
    rows = []
    for g in range(games):
        for pid, v in {11: dict(pa=30, cmp=19, pyds=230, ptd=2, pint=1, ra=6, ryds=15), 12: dict(ra=18, ryds=90, rtd=1, rec=2, reyds=10),
                       13: dict(rec=8, reyds=120, retd=1), 14: dict(rec=6, reyds=70, retd=1), 15: dict(rec=3, reyds=30),
                       16: dict(ra=8, ryds=35), -1: dict(ra=1, ryds=-2)}.items():
            rows.append(dict(dict.fromkeys(P.BOX, 0), game_id=g, team_id=1, pid=pid, name=f"p{pid}", season=2025, day=100.0 + 7 * g, home=True, **v))
    return pd.DataFrame(rows)


def sim(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    otd = rng.poisson(3, (n, 2))
    dtd = rng.binomial(1, .1, (n, 2))
    pts = np.zeros((n, 5, 2), int)
    pts[:, 0] = 7 * (otd + dtd)
    pts = pts.transpose(0, 2, 1)
    total = (otd + dtd).sum(1)
    side = np.concatenate([otd, dtd], 1)
    u = rng.random(n) * np.maximum(total, 1)
    first = np.where(total > 0, (u[:, None] >= side.cumsum(1)).sum(1), -1)
    return {"pts": pts.transpose(0, 2, 1), "plays": rng.integers(55, 85, (n, 2)), "yds": rng.integers(180, 560, (n, 2)),
            "otd": otd, "dtd": dtd, "to": rng.poisson(1.2, (n, 2)), "first_td": first}


@pytest.fixture(scope="module")
def drawn():
    r = sim()
    sh, qb = P.Usage(box()).shares(1, 150.0, 2025)
    return r, sh, qb, P.split_team(np.random.default_rng(1), TP, LG, r, 0, RATE, sh, qb)


def test_players_plus_other_equal_the_team_in_every_draw(drawn):
    r, sh, qb, o = drawn
    n = len(r["plays"])
    j = JointDraws(sport="CFB", event_id="x", n=n, seed=0, model_version="t", asof_utc="t", inputs_sha256="0" * 64)
    j.add("HOME", "TDS", r["otd"][:, 0] + r["dtd"][:, 0]).add("HOME", "FIRST_TD", np.isin(r["first_td"], (0, 2)))
    P.add_to_joint(j, "HOME", sh.index, o, r, 0)          # raises if any stat fails to add up
    assert (o["ryds"].sum(1) + o["reyds"].sum(1) == r["yds"][:, 0]).all()
    assert (o["pyds"].sum(1) == o["reyds"].sum(1)).all() and (o["cmp"].sum(1) == o["rec"].sum(1)).all()
    assert (o["ptd"].sum(1) == o["retd"].sum(1)).all()
    assert (o["cmp"] + o["pint"] <= o["pa"]).all() and (o["ptd"] <= o["cmp"]).all() and all((o[k] >= 0).all() for k in ("ra", "rec", "reyds", "td"))
    assert ((o["reyds"] == 0) | (o["rec"] > 0) | (np.arange(o["rec"].shape[1]) == o["rec"].shape[1] - 1)).all()
    both = j.joint([Leg("AT_LEAST", "YES", 250, subject=str(qb), stat="PASS_YDS"), Leg("AT_LEAST", "YES", 80, subject="13", stat="REC_YDS")])
    assert both["p_all_win"] > both["p_independent"]
    assert ((j.col("12", "FIRST_TD") == 1) <= (j.col("12", "TDS") > 0)).all()


def test_named_starter_takes_the_quarterback_role(drawn):
    r, _, _, o = drawn
    sh, qb = P.Usage(box()).shares(1, 150.0, 2025, starter=99)
    assert qb == 99 and 99 in sh.index
    new = P.split_team(np.random.default_rng(1), TP, LG, r, 0, RATE, sh, qb)
    i, k = list(sh.index).index(99), list(P.Usage(box()).shares(1, 150.0, 2025)[0].index).index(11)
    assert abs(new["pa"][:, i].mean() - o["pa"][:, k].mean()) < .5
    assert new["ra"][:, i].mean() > .6 * o["ra"][:, k].mean()


def test_shares_never_read_the_game_itself_or_later():
    b = box()
    b.loc[b.day >= 121, ["ra", "rec"]] = 500
    a, _ = P.Usage(b).shares(1, 121.0, 2025)
    c, _ = P.Usage(b[b.day < 121]).shares(1, 121.0, 2025)
    assert a.equals(c)
    assert P.Usage(b).shares(1, 100.0, 2025) is None and P.Usage(b).shares(2, 150.0, 2025) is None
