"""Parsers for public JSON endpoints cached by polite_fetch (raw bytes stay outside the repo).

* MLB Stats API schedule (statsapi.mlb.com, hydrate=probablePitcher,weather):
  ``leagueRecord`` on a completed game INCLUDES that game -> dropped.  For
  completed games ``probablePitcher`` usually equals the actual starter and
  ``weather`` is the game-time observation -> flagged ``post_hoc_risk`` unless the
  response was fetched before first pitch.  MLB's copyright notice limits use
  to individual non-commercial, non-bulk use (recorded in the registry).
* NHL api-web schedule: schedule/venue/start time; scores dropped.
* ESPN site injuries: current snapshot only; per-row ``date`` is the news
  timestamp.  Useful only when captured forward in time."""
from __future__ import annotations
import json
import pandas as pd


def _fetched_utc(meta_path):
    try:
        m = json.load(open(meta_path))
        return pd.to_datetime(m.get("fetched_at_utc") or m.get("fetched_utc") or m.get("fetched_at"), utc=True)
    except Exception:
        return pd.NaT


def mlb_schedule(body, fetched_utc=pd.NaT):
    d = json.loads(body) if isinstance(body, (str, bytes)) else body
    rows = []
    for day in d.get("dates", []):
        for g in day.get("games", []):
            start = pd.to_datetime(g.get("gameDate"), utc=True)
            w = g.get("weather") or {}
            r = dict(game_pk=g["gamePk"], season=int(g["season"]), official_date=g.get("officialDate"), start_utc=start,
                     game_type=g.get("gameType"), venue_id=(g.get("venue") or {}).get("id"),
                     day_night=g.get("dayNight"), double_header=g.get("doubleHeader"),
                     state=(g.get("status") or {}).get("abstractGameState"),
                     weather_condition=w.get("condition"), weather_temp_f=pd.to_numeric(w.get("temp"), errors="coerce"),
                     weather_wind=w.get("wind"))
            for side in ("home", "away"):
                t = g["teams"][side]
                r[f"{side}_team_id"] = t["team"]["id"]
                r[f"{side}_probable_pitcher_id"] = (t.get("probablePitcher") or {}).get("id")
            pregame_fetch = pd.notna(fetched_utc) and fetched_utc < start
            r["post_hoc_risk"] = not pregame_fetch
            r["available_at_utc"] = fetched_utc if pregame_fetch else pd.NaT
            rows.append(r)
    df = pd.DataFrame(rows)
    df.insert(0, "source", "mlb_statsapi_schedule")
    df.insert(1, "sport", "MLB")
    return df


def nhl_schedule(body):
    d = json.loads(body) if isinstance(body, (str, bytes)) else body
    rows = []
    for day in d.get("gameWeek", []):
        for g in day.get("games", []):
            rows.append(dict(source="nhle_api_schedule", sport="NHL", game_id=g["id"], season=g["season"], game_type=g["gameType"],
                             start_utc=pd.to_datetime(g["startTimeUTC"], utc=True), venue=(g.get("venue") or {}).get("default"),
                             neutral_site=g.get("neutralSite"), venue_tz=g.get("venueTimezone"),
                             home_id=g["homeTeam"]["id"], home_abbrev=g["homeTeam"].get("abbrev"),
                             away_id=g["awayTeam"]["id"], away_abbrev=g["awayTeam"].get("abbrev"), state=g.get("gameState")))
    return pd.DataFrame(rows)


def espn_injuries(body, sport, fetched_utc=pd.NaT):
    d = json.loads(body) if isinstance(body, (str, bytes)) else body
    snap = pd.to_datetime(d.get("timestamp"), utc=True)
    rows = []
    for team in d.get("injuries", []):
        for i in team.get("injuries", []):
            a = i.get("athlete") or {}
            rows.append(dict(source="espn_site_injuries", sport=sport, team_id=team.get("id"), team=team.get("displayName"),
                             injury_id=i.get("id"), athlete=a.get("displayName"), status=i.get("status"),
                             news_utc=pd.to_datetime(i.get("date"), utc=True), snapshot_utc=snap))
    df = pd.DataFrame(rows, columns=["source", "sport", "team_id", "team", "injury_id", "athlete", "status", "news_utc", "snapshot_utc"])
    df["available_at_utc"] = df["snapshot_utc"]
    df["asof_basis"] = "source_timestamp"
    return df
