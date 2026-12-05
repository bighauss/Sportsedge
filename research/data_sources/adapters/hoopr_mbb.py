"""hoopR-mbb-data loaders (sportsdataverse; DESCRIPTION licence CC BY 4.0; ESPN-derived).

* schedule: ``start_date`` is UTC ISO; attendance / scores / status are post-game and
  are split into the RESULT frame.  ``home_current_rank`` is the AP rank as
  captured by the scraper, timing unknown -> dropped from pregame.
* team_box / player_box are post-game box scores.  Use them only through
  ``prior_rolling`` which shifts by one game so a row never sees its own game.
* The spent CBB holdout (2026-11-10..2026-12-01) is dropped at load by default.
* torvik/ in the same repo is NOT loaded: it mirrors barttorvik.com, which blocks
  automated access, and the files are end-of-season snapshots (leakage)."""
from __future__ import annotations
import pandas as pd
from ._base import CON, finish, utc

D = CON / "sportsdataverse_hoopR-mbb-data" / "mbb"
HOLDOUT = ("2026-11-10", "2026-12-01")
RESULT = ["attendance", "home_score", "away_score", "home_winner", "away_winner", "home_linescores", "away_linescores",
          "status_type_completed", "status_type_detail", "status_type_short_detail", "status_period", "status_clock",
          "status_display_clock", "status_type_id", "status_type_name", "status_type_state", "status_type_description",
          "status_type_alt_detail", "highlights", "recent", "home_records", "away_records"]
LEAKY = ["home_current_rank", "away_current_rank", "game_json", "game_json_url", "PBP", "team_box", "player_box"]


def _drop_holdout(df, col, exclude):
    if not exclude:
        return df, 0
    d = pd.to_datetime(df[col], utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    m = (d >= exclude[0]) & (d <= exclude[1])
    return df[~m], int(m.sum())


def load_schedule(path=None, part="pregame", exclude=HOLDOUT):
    s = pd.read_parquet(path or D / "schedules" / "parquet" / "mbb_schedule_2026.parquet")
    s["tip_utc"] = utc(s["start_date"])
    s, n_hold = _drop_holdout(s, "tip_utc", exclude)
    if part == "pregame":
        s = s.drop(columns=RESULT + LEAKY, errors="ignore")
        out = finish(s, "hoopR_mbb_schedule", "CBB", s["tip_utc"], "scheduled_start_assumed")
    elif part == "results":
        keep = ["id", "season", "season_type", "tip_utc", "home_id", "away_id", "home_score", "away_score", "status_type_completed"]
        out = finish(s[s.status_type_completed == True][keep], "hoopR_mbb_schedule", "CBB")
    else:
        raise ValueError(part)
    out.attrs["holdout_rows_dropped"] = n_hold
    return out


def load_team_box(path=None, exclude=HOLDOUT):
    t = pd.read_parquet(path or D / "team_box" / "parquet" / "team_box_2026.parquet")
    t["tip_utc"] = utc(t["game_date_time"])
    t, n_hold = _drop_holdout(t, "tip_utc", exclude)
    # box score becomes known at the end of the game -> available after tip, never pregame for its own game
    out = finish(t, "hoopR_mbb_team_box", "CBB", None, "none")
    out.attrs["holdout_rows_dropped"] = n_hold
    return out


def prior_rolling(df, key, time_col, cols, n=5, min_periods=1):
    """Pre-game rolling means: for each row, mean of the previous ``n`` rows of the same key
    (strictly earlier ``time_col``), never including the row itself."""
    d = df.sort_values([key, time_col]).copy()
    g = d.groupby(key, sort=False)[cols]
    r = g.transform(lambda x: x.shift(1).rolling(n, min_periods=min_periods).mean())
    d[[f"{c}_prior{n}" for c in cols]] = r.values
    return d
