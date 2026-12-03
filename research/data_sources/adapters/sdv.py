"""sportsdataverse-data release loaders (repo licence MIT; upstream data owners' terms apply).

* nba_stats_injury_report: official NBA injury report snapshots with
  ``report_datetime`` (naive US/Eastern, measured hourly cadence) -> timestamped
  as-of data, 2019-2026 seasons.
* nhl_pregame_snapshots: ESPN injuries + probable goalies with ``valid_from``.
  Measured on 2027 file: 26% of rows have valid_from AFTER puck drop -> filtered
  with pregame_only().  Only exists from 2026-11-25, so it is forward/paper only.
* cfb_team_portal: season-level transfer-portal aggregates (2015-2026); exact
  computation timing is not documented -> treat as preseason only after
  checking the season's portal window closed before week 1.
* mlb_parks: static park dimensions/elevation/azimuth/roof by season."""
from __future__ import annotations
import pandas as pd
from ._base import REL, finish, utc, pregame_only

D = REL / "sportsdataverse_sportsdataverse-data"


def load_nba_injury_report(path):
    n = pd.read_parquet(path)
    n["report_utc"] = utc(n["report_datetime"], tz="America/New_York")
    gt = n["game_time"].str.replace(" (ET)", "", regex=False)
    # game_time is a 12-hour clock without AM/PM; NBA tips are afternoon/evening -> add 12h for hours 1-10.
    hh = pd.to_numeric(gt.str.split(":").str[0], errors="coerce")
    mm = pd.to_numeric(gt.str.split(":").str[1], errors="coerce")
    hh24 = hh.where(hh == 12, hh + 12).where(hh != 11)   # "11:00" is ambiguous (AM intl game vs PM) -> NaT, dropped
    local = pd.to_datetime(n["game_date"], errors="coerce") + pd.to_timedelta(hh24, unit="h") + pd.to_timedelta(mm, unit="m")
    n["tip_utc"] = utc(local, tz="America/New_York")
    out = finish(n, "sdv_nba_injury_report", "NBA", n["report_utc"], "source_timestamp")
    kept, dropped = pregame_only(out, "tip_utc")
    kept.attrs["post_tip_rows_dropped"] = dropped
    return kept


def load_nhl_pregame_snapshots(path):
    h = pd.read_parquet(path)
    out = finish(h, "sdv_nhl_pregame_snapshots", "NHL", utc(h["valid_from"]), "source_timestamp")
    out["start_time_utc"] = utc(out["start_time_utc"])
    kept, dropped = pregame_only(out, "start_time_utc")
    kept.attrs["post_start_rows_dropped"] = dropped
    return kept


def load_cfb_portal(paths):
    p = pd.concat([pd.read_parquet(x) for x in paths], ignore_index=True)
    return finish(p, "sdv_cfb_team_portal", "CFB", None, "none")


def load_mlb_parks(path=None):
    p = pd.read_parquet(path or D / "mlb_parks" / "mlb_park_dimensions.parquet")
    return finish(p, "sdv_mlb_parks", "MLB", None, "static")
