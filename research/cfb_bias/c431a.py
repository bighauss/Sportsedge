#!/usr/bin/env python3
"""C431-A: the preregistered CFB full-game totals bias challenger (RESEARCH ONLY, PAPER / 0u).

Implements exactly the candidate in research/cfb_bias/PREREG_CFB_TOTALS_FIX.md (commit 6bcf5e8f,
2026-12-12T20:23:17Z). Nothing here is tuned; the frozen sportsedge_cfb_model.py is never edited
and its own projection is returned unchanged next to the challenger's.

  1. C1: the frozen model re-run with the fixed league mean LG_PPG replaced by the point-in-time
     FBS points per team-game from completed games strictly before the prediction time (the
     existing C1 definition in cfb_bias_backtest.week_rows).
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
"""
import datetime as dt
import math
import sys
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "cfb"))
import sportsedge_cfb_model as M  # frozen, unchanged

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
    """Point-in-time points per team-game from completed games strictly before prediction_utc."""
    cutoff = _utc(prediction_utc)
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


def _qualifies(row, cutoff):
    return (row.get("home_classification") == "fbs" and row.get("away_classification") == "fbs"
            and _finite(row.get("c1_total")) and _finite(row.get("final_total"))
            and _utc(row["kickoff_utc"]) < cutoff)


def recentre_offset(history, prediction_utc, season):
    """b and its provenance. history rows: season, kickoff_utc, home/away_classification,
    c1_total (point-in-time C1 projection for that game) and final_total."""
    cutoff = _utc(prediction_utc)
    for use in (season, season - 1):
        rows = sorted((r for r in history if r.get("season") == use and _qualifies(r, cutoff)),
                      key=lambda r: _utc(r["kickoff_utc"]))
        if len(rows) >= WINDOW:
            window = rows[-WINDOW:]
            return {"b": mean(r["c1_total"] - r["final_total"] for r in window), "n": WINDOW,
                    "season_used": use, "first_kickoff_utc": window[0]["kickoff_utc"],
                    "last_kickoff_utc": window[-1]["kickoff_utc"]}
    raise C431ARefused("C431A_HISTORY_SHORT: fewer than 150 qualifying games in the season or the one before")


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


def history_rows_from_backtest(rows):
    """Backtest rows -> recentring history. Rows without kickoff/classification are not usable,
    because the FBS-vs-FBS filter and the point-in-time cutoff cannot be checked."""
    out = []
    for r in rows:
        if not all(k in r for k in ("season", "kickoff_utc", "home_classification", "away_classification",
                                    "cand_total", "act_h", "act_a")):
            continue
        out.append({"season": r["season"], "kickoff_utc": r["kickoff_utc"],
                    "home_classification": r["home_classification"],
                    "away_classification": r["away_classification"],
                    "c1_total": r["cand_total"], "final_total": r["act_h"] + r["act_a"]})
    return out
