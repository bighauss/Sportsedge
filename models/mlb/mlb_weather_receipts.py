"""Opt-in: fill MLB games.csv temp_f / wind_mph from pregame Open-Meteo receipts. PAPER / 0u.

The frozen model (`sportsedge_mlb_model.environment_mult`) already turns temp_f, wind_mph and
wind_dir into a run multiplier at open roofs. Nothing in the repository fills those columns from
a forecast, so an empty column runs as 70 F and calm. This adapter fills them from receipts made
by `sportsedge/data/open_meteo_pit.py`, under the same rule as the NFL runner:

* board (games.csv) values win; only blank cells are filled;
* the receipt must be for sport MLB and this game's `start_utc` (a game row without `start_utc`
  is refused: games.csv `date,start_time` carry no time zone);
* captured at or before `asof_utc` and strictly before the event start;
* games.csv roof must be explicitly `open` **and** the receipt's roof claim `OPEN`;
* values finite and in range; every refusal is a note. No coefficient is learned or changed.

Wind direction is not in the receipt (open_meteo_pit FIELDS have no wind_direction_10m), and no
park-orientation table exists, so `wind_dir` is never filled. A filled wind speed with a blank or
`none` direction has no effect in the frozen model (sign 0); the note says so.
"""
import math
from datetime import datetime


def _ts(text):
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t


def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def apply_weather_reports(games, reports, asof_utc):
    """Return (games copy, notes). `reports` maps game_id -> open_meteo_pit report JSON."""
    asof = _ts(asof_utc)
    out, notes = [], []
    for x in games:
        g, gid = dict(x), str(x.get("game_id", ""))
        rep = (reports or {}).get(gid)
        if rep is None:
            out.append(g); continue
        why = None
        try:
            cap, start = _ts(rep["source_local_capture_utc"]), _ts(rep["event_start_utc"])
            fc = rep["event_hour_forecast"]
            temp, wind = float(fc["temperature_2m"]), float(fc["wind_speed_10m"])
        except (KeyError, TypeError, ValueError):
            why = "malformed receipt"
        if why is None and rep.get("sport") != "MLB":
            why = "receipt is not for MLB"
        if why is None:
            try:
                if _blank(g.get("start_utc")) or _ts(g["start_utc"]) != start:
                    why = "game start_utc missing or differs from receipt"
            except ValueError:
                why = "game start_utc missing or differs from receipt"
        if why is None and (cap > asof or cap >= start):
            why = "captured after asof or first pitch"
        if why is None and not (math.isfinite(temp) and math.isfinite(wind) and -20 <= temp <= 125 and 0 <= wind <= 80):
            why = "value out of range"
        if why is None and (str(g.get("roof") or "").strip().lower() != "open"
                            or rep.get("roof_status_owner_claim") != "OPEN"):
            why = "roof not confirmed open"
        if why:
            notes.append(f"{gid}: weather not used ({why})")
            out.append(g); continue
        filled = []
        if _blank(g.get("temp_f")):
            g["temp_f"] = str(round(temp, 1)); filled.append("temp_f")
        if _blank(g.get("wind_mph")):
            g["wind_mph"] = str(round(wind, 1)); filled.append("wind_mph")
        if filled:
            notes.append(f"{gid}: {','.join(filled)} from Open-Meteo receipt captured {rep['source_local_capture_utc']} "
                         f"({rep.get('source_raw_sha256', '?')})")
        if "wind_mph" in filled and str(g.get("wind_dir") or "none").strip().lower() not in ("out", "in"):
            notes.append(f"{gid}: wind direction not in receipt; wind has no effect (wind_dir blank/none)")
        out.append(g)
    return out, notes
