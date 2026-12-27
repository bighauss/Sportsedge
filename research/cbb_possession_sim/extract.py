"""Possession extractor for men's college basketball play-by-play. PAPER / 0u, research only.

Input: one season of the public `espn_mens_college_basketball_pbp` table (SportsDataverse, CC BY 4.0).
Output: one row per possession, with its shots by type, turnovers, offensive rebounds, free throws,
defensive fouls, the bonus state it started in and the time it used.

A possession is a run of offensive events (shot, free throw, turnover, offensive rebound) by one team
inside one period. It also ends after a turnover, or after a made basket not followed by its free throw.
Technical free throws are kept apart: they never start or end a possession.

Men's rule used here: the 7th team foul of a half is a one-and-one, the 10th is two shots, and overtime
carries on the second-half count. Fouls by the offense count toward the team total but award no shots.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

COLUMNS = ["game_id", "order_index", "period_number", "clock_minutes", "clock_seconds", "type_text",
           "text", "team_id", "scoring_play", "home_team_id", "away_team_id", "home_score", "away_score",
           "foul_class", "ft_trip_kind", "athlete_id_1"]
SHOTS = {"JumpShot", "LayUpShot", "DunkShot", "TipShot"}
RIM = {"LayUpShot", "DunkShot", "TipShot"}
BONUS, DOUBLE_BONUS = 7, 10
HALF_SECONDS, OT_SECONDS = 1200, 300


def bonus_state(team_fouls):
    """0 none, 1 one-and-one, 2 two shots, for the fouling team's count INCLUDING the new foul."""
    f = np.asarray(team_fouls)
    return np.where(f >= DOUBLE_BONUS, 2, np.where(f >= BONUS, 1, 0))


def possessions(pbp, chances=False):
    """One row per possession. `pbp` needs COLUMNS; events must belong to complete games.

    With chances=True every offensive rebound starts a new row (its `oreb` is 1), so a possession
    with one offensive rebound gives two rows sharing `poss_id`."""
    d = pbp.sort_values(["game_id", "order_index"], kind="stable").reset_index(drop=True)
    t = d.type_text.to_numpy(object)
    text = d.text.fillna("").str.lower()
    per = d.period_number.to_numpy()
    length = np.where(per <= 2, HALF_SECONDS, OT_SECONDS)
    clock = np.clip(d.clock_minutes.to_numpy() * 60 + d.clock_seconds.to_numpy(), 0, length)
    team = d.team_id.fillna(-1).to_numpy().astype(np.int64)
    home, away = d.home_team_id.to_numpy(), d.away_team_id.to_numpy()
    game = d.game_id.to_numpy()
    known = (team == home) | (team == away)

    shot = np.isin(t, list(SHOTS))
    rim = np.isin(t, list(RIM))
    three = shot & ~rim & text.str.contains("three point", regex=False).to_numpy()
    made_text = text.str.contains(r"\bma(?:de|kes)\b", regex=True).to_numpy()
    made = d.scoring_play.to_numpy(bool) & (shot | (t == "MadeFreeThrow")) & made_text
    ft = t == "MadeFreeThrow"
    tech = ft & (d.ft_trip_kind == "technical").to_numpy()
    tov, oreb = t == "Lost Ball Turnover", t == "Offensive Rebound"
    foul = (t == "PersonalFoul") & known
    ofoul = foul & (d.foul_class == "offensive").to_numpy()

    # team fouls in the half (overtime continues the second half); technicals are not counted
    half = np.where(per == 1, 1, 2)
    f = pd.DataFrame({"g": game, "h": half, "hf": foul & (team == home), "af": foul & (team == away)})
    cum = f.groupby(["g", "h"], sort=False)[["hf", "af"]].cumsum().to_numpy()

    # Older seasons log a team "offensive rebound" between two free throws of one trip: not a rebound.
    fr = ft | oreb
    j = np.flatnonzero(fr)
    dead = np.zeros(len(d), bool)
    a, b, z = j[:-2], j[1:-1], j[2:]
    dead[b] = (ft[a] & ~made[a] & oreb[b] & ft[z] & (game[a] == game[z]) & (per[a] == per[z])
               & (team[a] == team[z]) & (team[a] == team[b]) & (clock[a] == clock[z])
               & d.athlete_id_1.isna().to_numpy()[b])
    oreb = oreb & ~dead

    off = (shot | (ft & ~tech) | tov | oreb) & known
    i = np.flatnonzero(off)
    g, p, tm, c = game[i], per[i], team[i], clock[i]
    prev_new = np.r_[True, (g[1:] != g[:-1]) | (p[1:] != p[:-1]) | (tm[1:] != tm[:-1])]
    after_tov = np.r_[False, tov[i][:-1]]
    after_make = np.r_[False, (shot & made)[i][:-1]] & ~ft[i]
    new = prev_new | after_tov | after_make
    poss_ev = np.cumsum(new) - 1
    pid_ev = np.cumsum(new | oreb[i]) - 1 if chances else poss_ev
    n = pid_ev[-1] + 1
    first = np.r_[0, np.flatnonzero(np.diff(pid_ev)) + 1]
    last = np.r_[first[1:] - 1, len(i) - 1]

    def total(mask):
        return np.bincount(pid_ev, weights=mask[i].astype(float), minlength=n).astype(np.int32)

    out = pd.DataFrame({"game_id": g[first], "period": p[first], "off": tm[first],
                        "home": home[i][first], "away": away[i][first]})
    if chances:
        out["poss_id"] = poss_ev[first]
    out["def"] = np.where(out.off == out.home, out.away, out.home)
    for name, m in (("rim", rim), ("three", three), ("mid", shot & ~rim & ~three)):
        out[name + "_a"], out[name + "_m"] = total(m), total(m & made)
    live_ft = ft & ~tech
    out["ft_a"], out["ft_m"] = total(live_ft), total(live_ft & made)
    out["tov"], out["oreb"] = total(tov), total(oreb)
    fgm_ev = shot & made
    # an and-one is a free throw directly after a made basket in the same possession
    andone = np.zeros(len(d), bool)
    andone[i[1:]] = live_ft[i[1:]] & fgm_ev[i[:-1]] & (np.diff(pid_ev) == 0)
    out["andone"] = total(andone)
    out["pts"] = 2 * (out.rim_m + out.mid_m) + 3 * out.three_m + out.ft_m

    # clock: a possession runs from the previous possession's last event to its own last event
    end = c[last]
    same = np.r_[False, (out.game_id.values[1:] == out.game_id.values[:-1])
                 & (out.period.values[1:] == out.period.values[:-1])]
    start = np.where(same, np.r_[0, end[:-1]], np.where(out.period <= 2, HALF_SECONDS, OT_SECONDS))
    out["start"], out["end"] = start, end
    out["sec"] = np.clip(start - end, 0, None)

    # score before the possession, from the possession's own points (final scores are checked apart)
    is_home = (out.off == out.home).to_numpy()
    hp, ap = np.where(is_home, out.pts, 0), np.where(is_home, 0, out.pts)
    s = pd.DataFrame({"g": out.game_id, "h": hp, "a": ap})
    cs = s.groupby("g", sort=False)[["h", "a"]].cumsum().to_numpy() - np.c_[hp, ap]
    out["margin"] = np.where(is_home, cs[:, 0] - cs[:, 1], cs[:, 1] - cs[:, 0])

    # fouls by the defense during the possession, and the count it started with
    ev = np.arange(len(d))
    slot = np.searchsorted(i[last], ev[foul])           # the possession whose last event follows it
    ok = slot < n
    fe, slot = ev[foul][ok], slot[ok]
    hit = (game[fe] == out.game_id.values[slot]) & (per[fe] == out.period.values[slot])
    fe, slot = fe[hit], slot[hit]
    by_def = (team[fe] == out["def"].values[slot]) & ~ofoul[fe]
    out["dfoul"] = np.bincount(slot[by_def], minlength=n)
    before = np.r_[0, i[last][:-1]]
    col = np.where(is_home, 1, 0)                        # the defense's column
    start_ct = cum[before, col] * (same | (out.period.values > 2))
    same_game = np.r_[False, out.game_id.values[1:] == out.game_id.values[:-1]]
    out["def_fouls"] = np.where(same_game, start_ct, 0)
    return out


def tech_points(pbp):
    """Technical free throws made, by game, period and team (outside the possession model)."""
    d = pbp[(pbp.type_text == "MadeFreeThrow") & (pbp.ft_trip_kind == "technical")]
    d = d[d.scoring_play.astype(bool)]
    return d.groupby(["game_id", "period_number", "team_id"]).size().rename("tech_ftm").reset_index()


def half_scores(pbp):
    """Running score at the end of the first half and of regulation, from the last event of each."""
    d = pbp.sort_values(["game_id", "order_index"], kind="stable")
    a = d[d.period_number == 1].groupby("game_id")[["home_score", "away_score"]].max()
    b = d[d.period_number <= 2].groupby("game_id")[["home_score", "away_score"]].max()
    a.columns, b.columns = ["home_1h", "away_1h"], ["home_reg", "away_reg"]
    return a.join(b).reset_index()


AGG = ["rim_a", "rim_m", "mid_a", "mid_m", "three_a", "three_m", "ft_a", "ft_m", "tov", "oreb", "andone",
       "pts", "dfoul", "sec"]


def team_periods(poss):
    """Sum possessions to game x period (1H, 2H, OT) x offense."""
    p = poss.assign(seg=np.where(poss.period == 1, "1H", np.where(poss.period == 2, "2H", "OT")), poss=1)
    return p.groupby(["game_id", "seg", "off", "def"], sort=False)[["poss"] + AGG].sum().reset_index()


def load(path):
    return possessions(pd.read_parquet(path, columns=COLUMNS))
