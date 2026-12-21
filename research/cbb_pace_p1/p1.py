"""CBB-P1 challenger: pace rescale + fitted SDs (TEST_PLAN.md). PAPER / 0u.

Reprices the frozen model's own projection; the frozen model, pricer and card are untouched.
P1 never makes a card pick.
"""
import math
from datetime import datetime, timedelta, timezone

LABEL = "CHALLENGER_CBB_P1_PRIVATE_PAPER_0U"
RECENT_DAYS = 14
MIN_RECENT_GAMES = 30
# Set once from the season-2026 design screen's fit split (n=1663 games before 2026-01-15;
# RESULTS_2026.md). Not tuned on the hold-out.
SD_MARGIN = 14.324
SD_TOTAL = 18.379
SD_TEAM = 12.055


def _z(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def recent_league_pace(prior_games, freeze_utc, days=RECENT_DAYS, min_games=MIN_RECENT_GAMES):
    """Mean possessions of prior finals that tipped off in the `days` before the freeze, or None."""
    freeze = _z(freeze_utc)
    lo = freeze - timedelta(days=days)
    vals = [float(g["possessions"]) for g in prior_games
            if lo <= _z(g["tipoff_utc"]) < freeze and _z(g["final_captured_utc"]) < freeze]
    return sum(vals) / len(vals) if len(vals) >= min_games else None


def rescale(proj, league_pace, recent_pace):
    """Frozen projection -> P1 projection. Possessions scale by recent/season league pace; HCA kept."""
    if not (league_pace and recent_pace and league_pace > 0 and recent_pace > 0):
        raise ValueError("P1_PACE_INVALID")
    s = recent_pace / league_pace
    h = proj.get("hca_applied") or 0.0
    hp = (proj["home_points"] - h / 2) * s + h / 2
    ap = (proj["away_points"] + h / 2) * s - h / 2
    return {"home_points": hp, "away_points": ap, "margin": hp - ap, "total": hp + ap,
            "possessions": proj["possessions"] * s, "hca_applied": h, "pace_scale": s}


def _cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _over(mu, sd, line):
    """(P over, P push) of a normal score rounded to integers against `line`."""
    if line == math.floor(line):
        return 1 - _cdf((line + 0.5 - mu) / sd), _cdf((line + 0.5 - mu) / sd) - _cdf((line - 0.5 - mu) / sd)
    return 1 - _cdf((line - mu) / sd), 0.0


def side_prob(p1, market, side, line, sds):
    """P1 (win, push) for one side. Spread line is the side's own handicap."""
    sm, st, stt = sds
    if None in (sm, st, stt):
        raise ValueError("P1_SD_NOT_SET")
    if market == "moneyline":
        pw = 1 - _cdf((0 - p1["margin"]) / sm)
        return (pw if side == "home" else 1 - pw), 0.0
    if market == "spread":
        mu = p1["margin"] if side == "home" else -p1["margin"]
        return _over(mu, sm, -float(line))
    if market == "total":
        po, pu = _over(p1["total"], st, float(line))
        return (po if side == "over" else 1 - po - pu), pu
    if market in ("team_total_home", "team_total_away"):
        mu = p1["home_points"] if market.endswith("home") else p1["away_points"]
        po, pu = _over(mu, stt, float(line))
        return (po if side == "over" else 1 - po - pu), pu
    raise ValueError("NO_MODEL_P1_SCOPE:" + str(market))


def reprice(card, ev_rows, prior_games, sds=None):
    """Private P1 rows for every priced FG side of a frozen card. Returns (rows, skipped)."""
    sds = sds or (SD_MARGIN, SD_TOTAL, SD_TEAM)
    ctx = card.get("context") or {}
    recent = recent_league_pace(prior_games, card["freeze_utc"])
    proj = {r["game_id"]: r["projection"] for r in card["rows"] if r.get("projection")}
    rows, skipped = [], []
    for ev in ev_rows:
        key = [ev["game_id"], ev["market"], ev["side"]]
        try:
            if recent is None:
                raise ValueError("NO_MODEL:RECENT_PACE_THIN")
            if ev["game_id"] not in proj:
                raise ValueError("NO_FROZEN_PROJECTION")
            p1 = rescale(proj[ev["game_id"]], ctx.get("league_pace"), recent)
            pw, pu = side_prob(p1, ev["market"], ev["side"], ev["line"], sds)
        except ValueError as exc:
            skipped.append(key + [str(exc)])
            continue
        rows.append({"game_id": ev["game_id"], "market": ev["market"], "side": ev["side"],
                     "line": ev["line"], "captured_utc": ev["captured_utc"],
                     "p1_win": pw, "p1_push": pu, "p_frozen_win": ev["model_prob"],
                     "p_dk": ev["market_novig"], "pace_scale": p1["pace_scale"],
                     "p1_total": p1["total"], "p1_margin": p1["margin"], "outcome": None})
    return rows, skipped
