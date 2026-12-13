"""CBB travel/rest features (research/cbb_travel/PREREG_CBB_TRAVEL.md). PAPER / 0u.

Pure and point-in-time: a game's features use only that team's games on earlier dates.
places: name -> (lat, lon, elevation_m, utc_offset_hours). Unknown places are None, never guessed.
"""
import math
from datetime import date

R_MILES = 3958.7613


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R_MILES * math.asin(min(1.0, math.sqrt(h)))


def features(schedule, home_place, places):
    """schedule: iterable of (game_id, 'YYYY-MM-DD', home_team, away_team, venue_place, neutral)."""
    last, seen, out = {}, set(), {}
    for gid, day, home, away, venue, neutral in sorted(schedule, key=lambda g: (g[1], str(g[0]))):
        for t in (home, away):
            if (t, day) in seen:
                raise ValueError(f"TEAM_TWICE_SAME_DATE:{t}:{day}")
            seen.add((t, day))
        d, v = date.fromisoformat(day), places.get(venue)
        f = {"neutral": bool(neutral), "missing": [] if v else ["venue"]}
        for side, t in (("home", home), ("away", away)):
            hp = places.get(home_place.get(t))
            prev = last.get(t)
            src = places.get(prev[1]) if prev else hp
            if hp is None:
                f["missing"].append(f"{t}:home_place")
            f[f"{side}_rest_days"] = (d - prev[0]).days if prev else None
            f[f"{side}_trip_miles"] = miles(src, v) if (src and v) else None
            f[f"{side}_tz_shift"] = (v[3] - src[3]) if (src and v) else None
            f[f"{side}_altitude_gain_m"] = max(0.0, v[2] - hp[2]) if (hp and v) else None
            last[t] = (d, venue)
        out[gid] = f
    return out
