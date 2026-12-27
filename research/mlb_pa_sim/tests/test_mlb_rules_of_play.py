"""Rules of play that a plausible-looking run total would hide. Synthetic fixtures only.

Each test was written because breaking the line it guards on purpose left the older tests green.
"""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from research.mlb_pa_sim import adapter, day_files, frame, sim
from research.mlb_pa_sim.etl import HR, K, S1, T3, ABSENT, pack
from research.mlb_pa_sim.tests.test_mlb_pa_sim import LG, game, tables
from research.mlb_pa_sim.tests.test_mlb_wiring import event, folder, put, refused, whole  # noqa: F401  (fixtures)
from research.mlb_pa_sim.tests.test_statcast_and_board import season

OUT = np.eye(9)[K]


def mix(**kw):
    return np.array([kw.get(k, 0.) for k in ("K", "BB", "HBP", "S1", "D2", "T3", "HR", "GO", "AO")])


def distance(**kw):
    """Tables with starters who are never taken out."""
    t = tables(**kw)
    return replace(t, sp_new=np.r_[-50.0, np.zeros(len(t.sp_new) - 1)])


def duel(home):
    """A visiting side that never reaches base against a home side with these outcome shares."""
    return game(home, away=OUT)


def test_a_home_side_that_leads_does_not_bat_in_the_ninth():
    r = sim.simulate([duel(LG)], distance(), n=1500, seed=4)
    ahead = r["per"]["F5"][0, :, 1] > 0                         # the visitors never score, so this lead lasts
    assert ahead.sum() > 300 and (r["sp"]["PITCHER_OUTS"][0, ahead, 0] == 24).all() and (r["innings"][0, ahead] == 9).all()


def test_a_walk_off_stops_at_the_winning_run_unless_it_is_a_home_run():
    r = sim.simulate([duel(mix(K=.76, S1=.12, T3=.12))], distance(), n=4000, seed=6)
    late = r["innings"][0] > 9
    assert late.sum() > 20 and (r["score"][0, late, 1] == 1).all()
    r = sim.simulate([duel(mix(K=.85, HR=.15))], distance(), n=3000, seed=6)
    late = r["innings"][0] > 9
    assert r["score"][0, late, 1].max() == 2 and late.sum() > 20      # the automatic runner scores ahead of the hitter


def test_a_walk_off_on_the_bases_stops_at_the_winning_run_too():
    both_score = (3, pack(ABSENT, 4, 4, ABSENT))                  # runners on first and second always come home together
    r = sim.simulate([duel(mix(K=.85, BB=.15))], distance(mid=both_score), n=2000, seed=6)
    late = r["innings"][0] > 9
    assert late.sum() > 20 and (r["score"][0, late, 1] == 1).all()


def test_period_scores_stop_after_the_inning_they_name():
    r = sim.simulate([game()], distance(), n=6000, seed=8)
    first, five, reg = (r["per"][k][0, :, 0].mean() for k in ("1IN", "F5", "REG"))      # visitors always bat nine times
    assert abs(five / first - 5) < .5 and abs(reg / five - 9 / 5) < .1


def test_the_automatic_runner_is_the_batter_before_the_leadoff_man():
    g = game(OUT, reg_innings=7)
    g.p[0, 3, 3:] = np.eye(9)[HR]                                 # slot four first meets a reliever leading off the eighth
    r = sim.simulate([g], tables(), n=20, seed=1)
    assert (r["score"][0] == [2, 0]).all() and (r["innings"][0] == 8).all()
    assert (r["bat"]["RUNS"][0, :, 0] == [0, 0, 1, 1, 0, 0, 0, 0, 0, 0]).all()


def test_a_lineup_read_after_the_first_pitch_is_refused_even_when_asked_later(folder):  # noqa: F811
    path, g = folder
    put(path, g, captured_utc="2023-04-06T23:30:00Z")
    assert refused(event(now_utc="2023-04-07T00:00:00Z"), path) == "LINEUP_CAPTURED_AFTER_START"


def test_a_half_inning_nobody_played_is_missing_and_not_zero():
    """Home side ahead after the top of the last inning, a game cut short, and one ended in the middle of an inning."""
    def box(*halves):
        rows, score = [], [0, 0]
        for i, t, runs in halves:
            score[0 if t else 1] += runs
            rows.append(dict(inning=i, top=t, away_post=score[0], home_post=score[1]))
        return day_files.innings(pd.DataFrame(rows))
    assert box((1, True, 0), (1, False, 2), (2, True, 1)) == [[0, 2], [1, None]]
    assert box((1, True, 0), (1, False, 0)) == [[0, 0]]


def test_history_through_a_day_leaves_out_a_game_finished_later(tmp_path):
    """A game begun on the last day but resumed afterwards is still in the future."""
    fr, days = season(), lambda d: pd.to_datetime(d, unit="D").dt.strftime("%Y-%m-%d")
    late = fr.games.game_pk.iloc[2]
    games = fr.games.assign(game_date=days(fr.games.day), final_date=days(fr.games.day)).drop(columns=["day", "known", "ump"], errors="ignore")
    games.loc[games.game_pk == late, "final_date"] = "1970-12-01"
    (tmp_path / "derived").mkdir()
    pa = fr.pa.drop(columns=["day", "known", "ump", "venue_id", "home_team_id", "away_team_id", "game_type", "bf_before", "pitcher_bats"], errors="ignore")
    none = pd.DataFrame({"game_pk": pd.Series(dtype=int)})
    for name, d in (("pa", pa), ("games", games), ("er", none), ("scored", none)):
        d.to_parquet(tmp_path / "derived" / f"{name}_2023.parquet")
    pd.DataFrame({"game_pk": games.game_pk, "official_position": "Home Plate", "official_id": 7}).to_parquet(tmp_path / "mlb_officials_2023.parquet")
    begun = int(fr.games.day.iloc[2])
    want = set(fr.games.game_pk[fr.games.day <= begun]) - {late}
    got = frame.load(str(tmp_path), [2023], through=begun)
    assert want and set(got.games.game_pk) == set(got.pa.game_pk) == want
