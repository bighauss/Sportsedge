"""Synthetic play-by-play for the offline tests: made-up teams and players, no real data."""
import numpy as np
import pandas as pd

from . import drives as D

TEAMS = ("AAA", "BBB", "CCC", "DDD")


def roster(team):
    return {"QB": f"{team}-QB", "RB": [f"{team}-RB{i}" for i in (1, 2)], "WR": [f"{team}-WR{i}" for i in (1, 2, 3)],
            "TE": [f"{team}-TE1"], "DEF": [f"{team}-D{i}" for i in range(11)], "K": f"{team}-K"}


def season_pbp(season=2023, weeks=8, seed=1):
    """A play-by-play frame with every column `drives.parse` reads. Scores follow the plays exactly."""
    rng, rows = np.random.default_rng(seed + season), []
    for w in range(1, weeks + 1):
        o = rng.permutation(4)
        for a, b in ((o[0], o[1]), (o[2], o[3])):
            home, away = TEAMS[a], TEAMS[b]
            _game(rows, rng, season, w, home, away)
    d = pd.DataFrame(rows)
    for c in D.COLS:
        if c not in d:
            d[c] = np.nan
    return d[D.COLS]


def _game(rows, rng, season, week, home, away):
    gid, pid, drive = f"{season}_{week:02d}_{away}_{home}", 0, 0
    score = {home: 0, away: 0}
    base = dict(game_id=gid, home_team=home, away_team=away, season=season, season_type="REG", week=week, game_date=f"{season}-09-{week * 3:02d}")
    for half in (1, 2):
        t, off = 1800.0, (away, home)[half - 1]
        while t > 0:
            drive += 1
            dfn = home if off == away else away
            r, dr = roster(off), roster(dfn)
            yl, plays, res = 75, [], None
            while res is None:
                pid += 1
                left = t
                p = dict(base, play_id=pid, posteam=off, defteam=dfn, fixed_drive=drive, yardline_100=yl, down=1 + len(plays) % 3, ydstogo=10,
                         qtr=(half - 1) * 2 + (1 if left > 900 else 2), game_seconds_remaining=left + (1800 if half == 1 else 0))
                t -= float(rng.integers(15, 45))
                u = rng.random()
                tack = dict(solo_tackle_1_player_id=str(rng.choice(dr["DEF"])), solo_tackle_1_team=dfn)
                if len(plays) >= 8 or (len(plays) >= 3 and rng.random() < .25):
                    if yl <= 45 and rng.random() < .8:
                        good = rng.random() < .85
                        p.update(play_type="field_goal", field_goal_result="made" if good else "missed", kick_distance=yl + 17, kicker_player_id=r["K"], yards_gained=0)
                        score[off] += 3 * good
                        res = "Field goal" if good else "Missed field goal"
                    else:
                        p.update(play_type="punt", yards_gained=0)
                        res = "Punt"
                elif u < .05:
                    p.update(play_type="pass", sack=1, yards_gained=-6, passer_player_id=r["QB"], qb_hit=1, **tack)
                    yl += 6
                elif u < .58:
                    who = str(rng.choice(r["WR"] + r["TE"] + r["RB"], p=[.3, .2, .15, .15, .15, .05]))
                    v = rng.random()
                    p.update(play_type="pass", pass_attempt=1, passer_player_id=r["QB"], receiver_player_id=who, air_yards=float(rng.integers(-3, 30)), cpoe=0.0)
                    if v < .03:
                        p.update(interception=1, yards_gained=0)
                        res = "Turnover"
                    elif v < .65:
                        g = int(min(rng.gamma(1.5, 7.5) + 1, yl))
                        yl -= g
                        p.update(complete_pass=1, yards_gained=g, passing_yards=g, receiving_yards=g, **tack)
                    else:
                        p.update(yards_gained=0)
                else:
                    who = r["QB"] if rng.random() < .1 else str(rng.choice(r["RB"], p=[.7, .3]))
                    g = int(min(rng.gamma(1.2, 4.0) - 1, yl))
                    yl -= g
                    p.update(play_type="run", rush_attempt=1, rusher_player_id=who, yards_gained=g, rushing_yards=g, **tack)
                if yl <= 0:
                    res = "Touchdown"
                    score[off] += 6
                    k = "pass_touchdown" if p.get("complete_pass") else "rush_touchdown"
                    p.update(touchdown=1, td_team=off, **{k: 1})
                if res is None and t <= 0:
                    res = "End of half"
                p.update(total_home_score=score[home], total_away_score=score[away])
                plays.append(p)
                if res == "Touchdown":
                    pid += 1
                    good = rng.random() < .94
                    score[off] += good
                    plays.append(dict(base, play_id=pid, posteam=off, defteam=dfn, fixed_drive=drive, qtr=p["qtr"], game_seconds_remaining=p["game_seconds_remaining"],
                                      play_type="extra_point", extra_point_result="good" if good else "failed", yardline_100=15,
                                      total_home_score=score[home], total_away_score=score[away]))
            for p in plays:
                p["fixed_drive_result"] = res
            rows += plays
            off = dfn


def snaps(drives):
    """Everybody plays every game: offensive and defensive snap rows keyed by player id."""
    off, dfn = [], []
    for g in drives.drop_duplicates("game_id").itertuples():
        for t in (g.home, g.away):
            r = roster(t)
            for pos, ids in (("QB", [r["QB"]]), ("RB", r["RB"]), ("WR", r["WR"]), ("TE", r["TE"])):
                off += [dict(game_id=g.game_id, team=t, player_id=i, position=pos) for i in ids]
            for n, i in enumerate(r["DEF"]):
                dfn.append(dict(game_id=g.game_id, team=t, player_id=i, position=("DE", "DT", "LB", "CB", "S")[n % 5], defense_snaps=60 - 4 * n,
                                defense_pct=1 - .06 * n, season=g.season, date=g.date))
    return pd.DataFrame(off), pd.DataFrame(dfn)
