#!/usr/bin/env python3
"""C431-A: the preregistered CFB full-game totals bias challenger (RESEARCH ONLY, PAPER / 0u).

Implements exactly the candidate in research/cfb_bias/PREREG_CFB_TOTALS_FIX.md (commit 6bcf5e8f,
2026-12-12T20:23:17Z). Nothing here is tuned; the frozen sportsedge_cfb_model.py is never edited
and its own projection is returned unchanged next to the challenger's.

  1. C1: the frozen model re-run with the fixed league mean LG_PPG replaced by the point-in-time
     FBS points per team-game from completed games strictly before the prediction DATE.
  2. Recentring: T' = C1 total - b, where b = mean(C1 total - final total) over the most recent
     150 completed FBS-vs-FBS games that kicked off before the prediction time, taken from the same
     season; if that season has fewer than 150 such games, the previous season's most recent 150.
     b uses no market data.
  3. Team totals and the 1H total scale by T'/T, where T is the frozen model's full-game total.
     Spread, margin and moneyline stay the frozen model's.

Ambiguity resolved literally (recorded, not tuned): "the previous season when fewer than 150 games
are available" is read as switching to the previous season's last 150, not topping up across seasons.
If neither season has 150 qualifying games the challenger refuses (C431A_HISTORY_SHORT); it never
runs on a smaller window.
"Strictly before the prediction date" (C1) is read as kickoff before midnight US Central on the day of
the prediction; b's window uses the prediction time, as its own sentence says.

Known limit (disclosed before any game was counted): the C1 totals behind b come from
c431a_history.py, which uses only inputs CFBD can serve point-in-time (advanced stats through the
week before, no SP+, talent, returning production, weather or injuries). The live C1 uses the
runner's full context, so b may not match the live model's bias exactly. The forward test measures
whatever error that leaves; nothing is adjusted for it.
"""
import datetime as dt
import math
import sys
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "cfb"))
import sportsedge_cfb_model as M  # frozen, unchanged

CT = ZoneInfo("America/Chicago")
WINDOW = 150          # fixed by the preregistration
CANDIDATE_ID = "C431-A"
PREREG_COMMIT = "6bcf5e8f"


class C431ARefused(ValueError):
    """The challenger cannot be computed point-in-time; it never falls back to a guess."""


def _utc(value):
    if isinstance(value, dt.datetime):
        when = value
    else:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if when.utcoffset() is None:
        raise C431ARefused("C431A_TIMESTAMP_REQUIRES_OFFSET")
    return when.astimezone(dt.timezone.utc)


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def pit_ppg(games, prediction_utc):
    """Points per team-game from completed games that kicked off before the prediction date (US Central)."""
    cutoff = _utc(prediction_utc).astimezone(CT).replace(hour=0, minute=0, second=0, microsecond=0)
    pts = [(g["homePoints"] + g["awayPoints"]) / 2 for g in games
           if g.get("completed") and _finite(g.get("homePoints")) and _finite(g.get("awayPoints"))
           and _utc(g["startDate"]) < cutoff]
    if not pts:
        raise C431ARefused("C431A_NO_COMPLETED_GAMES_BEFORE_PREDICTION")
    return mean(pts)


def c1_project(game, ctx, ppg):
    """Frozen model with LG_PPG swapped for the point-in-time value; the module global is restored."""
    orig = M.LG_PPG
    try:
        M.LG_PPG = ppg
        return M.run_game(game, ctx)
    finally:
        M.LG_PPG = orig


def fbs_games(games):
    """FBS-vs-FBS rows of a CFBD /games list, one per id; a repeated id refuses."""
    out = {}
    for g in games:
        if g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs":
            if g.get("id") in (None, "", 0) or str(g["id"]) in out:
                raise C431ARefused("C431A_GAME_ID_MISSING_OR_DUPLICATE")
            out[str(g["id"])] = g
    return out


def recentre_window(games, prediction_utc, season, built_utc=None):
    """The most recent 150 completed FBS-vs-FBS games before prediction_utc, from CFBD /games alone.
    No line, price or model output decides which games are in it. The previous season is usable only
    from a history fetched (built_utc) after that season ended: on or after Feb 1."""
    cutoff = _utc(prediction_utc)
    fbs = fbs_games(games)
    for use in (season, season - 1):
        rows = [g for g in fbs.values() if g.get("season") == use and g.get("completed")
                and _utc(g["startDate"]) < cutoff]
        if any(not (_finite(g.get("homePoints")) and _finite(g.get("awayPoints"))) for g in rows):
            raise C431ARefused("C431A_COMPLETED_GAME_WITHOUT_SCORE")
        if use != season and rows and (built_utc is None or
                                       _utc(built_utc) < dt.datetime(use + 1, 2, 1, tzinfo=dt.timezone.utc)):
            raise C431ARefused("C431A_PREVIOUS_SEASON_INCOMPLETE")
        if len(rows) >= WINDOW:
            return use, sorted(rows, key=lambda g: (_utc(g["startDate"]), str(g["id"])))[-WINDOW:]
    raise C431ARefused("C431A_HISTORY_SHORT: fewer than 150 qualifying games in the season or the one before")


def recentre_offset(c1_rows, games, prediction_utc, season, built_utc=None):
    """b and its provenance. c1_rows: [{game_id, c1_total}], each a point-in-time C1 projection
    (c431a_history.py). Every game of the window must have one; a gap refuses, never narrows it."""
    c1 = {}
    for r in c1_rows:
        gid = str(r.get("game_id")) if isinstance(r, dict) and r.get("game_id") else None
        if gid is None or not _finite(r.get("c1_total")):
            raise C431ARefused("C431A_HISTORY_ROW_INVALID")
        if gid in c1:
            raise C431ARefused("C431A_HISTORY_DUPLICATE_GAME")
        c1[gid] = r["c1_total"]
    use, window = recentre_window(games, prediction_utc, season, built_utc)
    missing = [str(g["id"]) for g in window if str(g["id"]) not in c1]
    if missing:
        raise C431ARefused(f"C431A_HISTORY_MISSING_GAMES: {len(missing)} of the last {WINDOW} have no C1 row")
    return {"b": mean(c1[str(g["id"])] - g["homePoints"] - g["awayPoints"] for g in window), "n": WINDOW,
            "season_used": use, "first_kickoff_utc": window[0]["startDate"],
            "last_kickoff_utc": window[-1]["startDate"]}


def apply(frozen, c1, offset):
    """Return the challenger's totals; frozen spread/margin/ML are passed through untouched."""
    T, c1_total = frozen["total"], c1["total"]
    if not (_finite(T) and T > 0 and _finite(c1_total)):
        raise C431ARefused("C431A_FROZEN_TOTAL_INVALID")
    t_prime = c1_total - offset["b"]
    if not (_finite(t_prime) and t_prime > 0):
        raise C431ARefused("C431A_RECENTRED_TOTAL_INVALID")
    ratio = t_prime / T
    return {"candidate": CANDIDATE_ID, "prereg_commit": PREREG_COMMIT,
            "frozen_total": T, "c1_total": c1_total, "b": offset["b"], "b_n": offset["n"],
            "b_season": offset["season_used"], "total": t_prime, "scale": ratio,
            "team_total_home": frozen["pts_home"] * ratio, "team_total_away": frozen["pts_away"] * ratio,
            "margin": frozen["margin"]}  # spread / margin / ML unchanged


def scale_first_half_total(frozen_first_half_total, challenger):
    """1H total scales by the same T'/T as the full-game total."""
    return frozen_first_half_total * challenger["scale"]
