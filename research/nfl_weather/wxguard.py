"""WG1 guards for the W1/W2 forward scripts (added 2026-12-06 ~16:20Z, before any week-13 result; no coefficient,
mapping or threshold changes). Outputs for well-formed, pre-kickoff, matching rows are unchanged.
- reject(): forecast must be fetched strictly before kickoff (prereg: 'Every forecast must be fetched before kickoff'),
  and the snapshot's away team must match the prediction's game. Returns a status string or None.
- parse(): (max wind mph, temp F) or None when the text has no number / temp missing -> WEATHER_MISSING, never imputed."""
import re
from datetime import datetime


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def reject(w, away):
    if w.get("away") is not None and w["away"] != away:
        return "SNAPSHOT_GAME_MISMATCH"
    if w.get("status") == "NOT_APPLICABLE_DOME":
        return None
    if w.get("status") == "OK":
        try:
            if not w.get("fetched_utc") or _t(w["fetched_utc"]) >= _t(w["kickoff_utc"]):
                return "FORECAST_NOT_PRE_KICKOFF"
        except (KeyError, ValueError, TypeError):
            return "FORECAST_NOT_PRE_KICKOFF"
    return None


def parse(w):
    nums = re.findall(r"\d+", w.get("wind") or "")
    t = w.get("temp_f")
    if not nums or t is None or isinstance(t, bool):
        return None
    try:
        return max(int(x) for x in nums), float(t) if not float(t).is_integer() else int(t)
    except (TypeError, ValueError):
        return None
