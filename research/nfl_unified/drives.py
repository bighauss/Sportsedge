"""Ordered drive and play tables from nflverse play-by-play. PAPER / 0u, research only.

One row per nflverse `fixed_drive` and one row per offensive snap, in game order, so the simulator in
`engine.py` can replay whole real drives: clock used, score, passes, runs, sacks, tackles and kicks all
come from the same historical drive. No price or betting-line column is read.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RESULT_MAP = {"Touchdown": "TD", "Field goal": "FG", "Missed field goal": "FG", "Punt": "PUNT",
              "Turnover": "TO", "Turnover on downs": "DOWNS", "End of half": "EOH",
              "Safety": "SAFETY", "Opp touchdown": "OPPTD"}
CATS = ("TD", "FG", "PUNT", "TO", "DOWNS", "EOH", "SAFETY", "OPPTD")
# play kinds
INC, CMP, INT, SACK, SCRAM, RUN, QBRUN, KNEEL, SPIKE = range(9)
AIR_EDGES = (0, 10, 20)          # <0, 0-9, 10-19, 20+ air yards
ZONE_EDGES = (5, 10, 20)         # yardline_100: 1-5, 6-10, 11-20, 21+
COLS = ["game_id", "play_id", "home_team", "away_team", "season", "season_type", "week", "game_date", "qtr", "posteam",
        "defteam", "fixed_drive", "fixed_drive_result", "game_seconds_remaining", "total_home_score",
        "total_away_score", "play_type", "yards_gained", "kick_distance", "field_goal_result", "pass_attempt",
        "rush_attempt", "sack", "qb_kneel", "qb_spike", "qb_scramble", "complete_pass", "interception",
        "passing_yards", "rushing_yards", "receiving_yards", "pass_touchdown", "rush_touchdown", "touchdown",
        "td_team", "air_yards", "yardline_100", "receiver_player_id", "rusher_player_id", "passer_player_id",
        "kicker_player_id", "extra_point_result", "two_point_attempt", "two_point_conv_result",
        "solo_tackle_1_player_id", "solo_tackle_2_player_id", "assist_tackle_1_player_id",
        "assist_tackle_2_player_id", "assist_tackle_3_player_id", "assist_tackle_4_player_id",
        "tackle_with_assist_1_player_id", "tackle_with_assist_2_player_id",
        "solo_tackle_1_team", "solo_tackle_2_team", "assist_tackle_1_team", "assist_tackle_2_team",
        "assist_tackle_3_team", "assist_tackle_4_team", "tackle_with_assist_1_team",
        "tackle_with_assist_2_team", "ydstogo", "down", "cpoe", "qb_hit"]
TACKLES = [("solo_tackle_1", 1), ("solo_tackle_2", 1), ("assist_tackle_1", 1), ("assist_tackle_2", 1),
           ("assist_tackle_3", 1), ("assist_tackle_4", 1), ("tackle_with_assist_1", 1),
           ("tackle_with_assist_2", 1)]


class NoData(ValueError):
    pass


def half_left(q, gsr):
    """Seconds left in the half (or in overtime) from quarter and game_seconds_remaining."""
    q, gsr = np.asarray(q), np.asarray(gsr, float)
    return np.where(q <= 2, gsr - 1800, gsr)


def parse(pbp, qb_ids=frozenset()):
    """pbp DataFrame (regular season rows are kept) -> (drives, plays) DataFrames in game order.

    qb_ids: players whose designed runs are quarterback runs (sneaks, options), from the rosters.
    """
    miss = [c for c in COLS if c not in pbp.columns]
    if miss:
        raise NoData("NO_DATA:PBP_COLUMNS:" + ",".join(miss))
    d = pbp.loc[(pbp.season_type == "REG") & pbp.fixed_drive.notna(), COLS].copy()
    d["_o"] = np.arange(len(d))
    d["fixed_drive"] = d.fixed_drive.astype(int)
    key = ["game_id", "fixed_drive"]
    pos = (d[d.posteam.notna() & (d.posteam != "")].groupby(key).posteam.agg(lambda s: s.mode().iat[0]).rename("off"))
    g = d.groupby(key, sort=False)
    dr = g.agg(season=("season", "first"), week=("week", "first"), date=("game_date", "first"),
               home=("home_team", "first"), away=("away_team", "first"), q0=("qtr", "first"), q1=("qtr", "last"),
               gsr=("game_seconds_remaining", "first"), res=("fixed_drive_result", "first"),
               hs=("total_home_score", "last"), as_=("total_away_score", "last"), _o=("_o", "first"))
    dr = dr.join(pos).reset_index().sort_values("_o", ignore_index=True)
    dr["cat"] = dr.res.map(RESULT_MAP).fillna("EOH")      # kick-only fragments carry no result
    dr = dr[dr.off.notna()].reset_index(drop=True)
    pg = dr.groupby("game_id", sort=False)
    ph, pa = pg.hs.shift(fill_value=0), pg.as_.shift(fill_value=0)
    is_home = dr.off == dr.home
    dr["dfn"] = np.where(is_home, dr.away, dr.home)
    dh, da = dr.hs - ph, dr.as_ - pa
    dr["off_pts"] = np.where(is_home, dh, da).astype(int)
    dr["def_pts"] = np.where(is_home, da, dh).astype(int)
    dr["margin"] = np.where(is_home, ph - pa, pa - ph).astype(int)
    dr["is_home"] = is_home
    dr["left"] = half_left(dr.q0, dr.gsr)
    half = np.select([dr.q0 <= 2, dr.q0 <= 4], [1, 2], 3)
    dr["half"] = half
    nq, ng = pg.q0.shift(-1), pg.gsr.shift(-1)
    nh = np.select([nq <= 2, nq <= 4], [1, 2], 3)
    same = nq.notna() & (nh == half)
    dr["ends_half"] = ~same
    dr["keeps_ball"] = same & (pg.off.shift(-1) == dr.off)
    dr["elapsed"] = np.where(same, (dr.gsr - ng).clip(lower=0), dr.left.clip(lower=0))
    dr["idx"] = np.arange(len(dr))
    dr["fg_dist"] = 0

    d = d.merge(dr[key + ["idx", "off", "gsr"]].rename(columns={"gsr": "gsr0"}), on=key, how="inner")
    fg = d[(d.play_type == "field_goal") & (d.posteam == d.off)].drop_duplicates("idx", keep="last")
    dr.loc[fg.idx, "fg_dist"] = fg.kick_distance.fillna(0).astype(int).to_numpy()
    dr["fg_made"] = False
    dr.loc[fg.idx, "fg_made"] = (fg.field_goal_result == "made").to_numpy()
    # touchdown on this drive, by side and type: P pass, R rush, X return / recovery
    td = d[(d.touchdown == 1) & d.td_team.notna()].drop_duplicates("idx", keep="last")
    dr["td_side"] = ""
    dr["td_type"] = ""
    dr.loc[td.idx, "td_side"] = np.where(td.td_team == td.off, "off", "def")
    pat = d[d.extra_point_result.notna() | (d.two_point_attempt == 1)].drop_duplicates("idx", keep="last")
    dr["pat"] = 0            # 0 none, 1 kick good, 2 kick missed, 3 two-point good, 4 two-point failed
    dr.loc[pat.idx, "pat"] = np.select([pat.extra_point_result == "good", pat.extra_point_result.notna(),
                                        pat.two_point_conv_result == "success"], [1, 2, 3], 4)
    dr.loc[td.idx, "td_type"] = np.select([td.pass_touchdown == 1, td.rush_touchdown == 1], ["P", "R"], "X")
    t_event = d[(d.touchdown == 1) | (d.play_type == "field_goal")].drop_duplicates("idx", keep="last")
    dr["score_t"] = dr.elapsed
    dr.loc[t_event.idx, "score_t"] = (t_event.gsr0 - t_event.game_seconds_remaining).clip(lower=0).to_numpy()

    s = d[(d.posteam == d.off) & d.play_type.isin(["pass", "run", "qb_spike", "qb_kneel"])
          & (d.two_point_attempt != 1)].copy()
    f = lambda c: s[c].fillna(0).to_numpy()  # noqa: E731
    qb_run = s.rusher_player_id.isin(qb_ids).to_numpy()
    kind = np.select(
        [f("qb_kneel") == 1, f("qb_spike") == 1, f("sack") == 1, f("interception") == 1, f("complete_pass") == 1,
         f("pass_attempt") == 1, f("qb_scramble") == 1, (f("rush_attempt") == 1) & qb_run, f("rush_attempt") == 1],
        [KNEEL, SPIKE, SACK, INT, CMP, INC, SCRAM, QBRUN, RUN], -1)
    yards = np.select([kind == CMP, np.isin(kind, (SCRAM, RUN, QBRUN, KNEEL)), kind == SACK],
                      [f("passing_yards"), f("rushing_yards"), f("yards_gained")], 0)
    tkl = np.zeros(len(s), int)
    for name, w in TACKLES:
        tkl += w * (s[name + "_player_id"].notna() & (s[name + "_team"] == s.defteam)).to_numpy()
    pl = pd.DataFrame({
        "drive": s.idx.to_numpy(), "game_id": s.game_id.to_numpy(), "kind": kind, "yards": yards.astype(int),
        "td": np.where(np.isin(kind, (CMP,)), f("pass_touchdown"), f("rush_touchdown")).astype(int)
        * np.isin(kind, (CMP, SCRAM, RUN, QBRUN)),
        "targeted": s.receiver_player_id.notna().to_numpy() & np.isin(kind, (CMP, INC, INT)),
        "air": np.digitize(s.air_yards.fillna(0), AIR_EDGES), "zone": np.digitize(s.yardline_100.fillna(50), ZONE_EDGES, right=True),
        "t": (s.gsr0 - s.game_seconds_remaining).clip(lower=0).to_numpy(), "tkl": tkl,
        "short": ((s.ydstogo <= 2) & (s.down >= 3)).to_numpy(),
        "passer": s.passer_player_id.to_numpy(), "receiver": s.receiver_player_id.to_numpy(),
        "rusher": s.rusher_player_id.to_numpy()})
    pl = pl[pl.kind >= 0].reset_index(drop=True)
    dr = dr.drop(columns=["_o", "hs", "as_", "res"])
    dr["n_plays"] = np.bincount(pl.drive, minlength=len(dr))
    dr["p0"] = np.concatenate([[0], np.cumsum(dr.n_plays)[:-1]])
    if (np.diff(pl.drive) < 0).any():
        raise NoData("PLAY_ORDER")
    return dr, pl
