"""Shared, market-specific settlement for CBB / CFB / NFL (PAPER research grading).

One pure function, settle(selection, event, players=None), returns an immutable
GradeRecord. It never guesses:
  * results come only from final scores / period scores and player box scores;
  * props are NEVER graded from team totals;
  * integer lines push; two-way period moneylines push on a tied period;
  * a tied FULL-GAME final in a sport with no ties (CBB, CFB) is a data error ->
    UNGRADED "TIED_FINAL_IMPOSSIBLE_<SPORT>" for every selection on the event (#456);
  * cancelled events -> VOID; postponed / suspended / abandoned / forfeit / no-contest
    -> UNGRADED (re-gradable) until the applicable book rule is confirmed; not-final -> UNGRADED;
  * moneyline is TWO-WAY only (ways=3 or a draw side is refused);
  * event identity (sport + event_id) is required on BOTH selection and event and must match;
  * both final scores must be present, non-negative integers before any grade; period scores
    likewise, and must sum to the final;
  * TD scorer markets require ALL TD categories (rushing, receiving, return, fumble
    recovery, defensive) present -- a missing category is UNGRADED, never a silent zero;
    a fumble-recovery TD that is also a defensive TD may be one score, so a 2+/3+ grade that
    hinges on counting it twice is UNGRADED;
  * player did not participate (DNP / inactive) -> VOID, never a loss;
  * a player missing from the box score -> UNGRADED (unknown is not zero);
  * player O/U stats must be whole numbers, non-negative except yardage; else raise.

Period conventions (DraftKings US football/basketball):
  FG includes overtime; H2 includes overtime; Q4 and H1/Q1-Q3 exclude it.
  Quarters exist only for football (CBB plays halves).
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from types import MappingProxyType

SPORT_PERIODS = {"NFL": ("Q1", "Q2", "Q3", "Q4"), "CFB": ("Q1", "Q2", "Q3", "Q4"),
                 "CBB": ("H1", "H2")}
PERIODS = ("FG", "H1", "H2", "Q1", "Q2", "Q3", "Q4")
PLAYER_OU = {"pass_yds": ("passing_yards",), "pass_tds": ("passing_tds",),
             "pass_att": ("attempts",), "completions": ("completions",),
             "rush_yds": ("rushing_yards",), "rush_att": ("carries",),
             "rec_yds": ("receiving_yards",), "receptions": ("receptions",),
             "rush_rec_yds": ("rushing_yards", "receiving_yards"),
             # NFL two-sided props the bridge engine (U1) prices; pass_cmp is U1's name for completions.
             "pass_cmp": ("completions",), "pass_int": ("passing_interceptions",),
             "pass_rush_yds": ("passing_yards", "rushing_yards"),
             "rush_tds": ("rushing_tds",), "rec_tds": ("receiving_tds",),
             "pts": ("points",), "reb": ("rebounds",), "ast": ("assists",),
             "tpm": ("threes",), "pra": ("points", "rebounds", "assists")}
YARD_FIELDS = ("passing_yards", "rushing_yards", "receiving_yards")
TD_MARKETS = {"anytime_td": 1, "td_2plus": 2, "td_3plus": 3}
# TDs that count for scorer markets: rushing, receiving, return, fumble-recovery (an offensive
# player recovering a fumble in the end zone) and defensive TDs; never passing TDs.
TD_FIELDS = ("rushing_tds", "receiving_tds", "special_teams_tds", "fumble_recovery_tds", "def_tds")
VOID_STATUSES = {"cancelled", "canceled"}
# Book rules for these differ by time-to-resume / decided markets; never settle irreversibly.
REVIEW_STATUSES = {"postponed", "suspended", "abandoned", "forfeit", "no_contest", "delayed"}
RESULTS = ("W", "L", "P", "VOID", "UNGRADED")
# Sports whose full game continues into overtime until decided: a tied FG final is impossible.
NO_TIE_SPORTS = ("CBB", "CFB")


class SettlementInputError(ValueError):
    pass


@dataclass(frozen=True)
class GradeRecord:
    result: str
    reason: str | None
    profit_units: float
    graded_value: float | None
    selection_sha256: str
    selection: MappingProxyType = field(repr=False)
    state: str = "PAPER_0U_NON_COUNTED"
    official_counted: int = 0
    approved_stake_u: int = 0


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False, default=str).encode()).hexdigest()


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) else None


def _score(v, what):
    """Non-negative integer score, None if absent; malformed values raise."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise SettlementInputError("BAD_SCORE:" + what)
    x = _num(v)
    if x is None or not x.is_integer() or x < 0:
        raise SettlementInputError("BAD_SCORE:" + what)
    return x


def _american(v):
    x = _num(v)
    if x is None or not x.is_integer() or abs(x) < 100:
        raise SettlementInputError("INVALID_AMERICAN_PRICE")
    return x


def _profit(result, price):
    if result == "W":
        return price / 100.0 if price > 0 else 100.0 / -price
    return -1.0 if result == "L" else 0.0


def _check_line_step(line):
    # US books post whole or half-point lines; a quarter/odd line (e.g. -2.25) is an
    # Asian split or a data error and must not be graded as a single W/L.
    doubled = line * 2
    # |line| beyond ~8.99e307 doubles to infinity; int(inf) would crash grading with
    # an OverflowError instead of refusing the line. Fail closed on the same code.
    if not math.isfinite(doubled) or doubled != int(doubled):
        raise SettlementInputError("LINE_NOT_HALF_POINT_STEP")


def _ou(side, value, line):
    _check_line_step(line)
    if line < 0:
        # Counts (points, yards, receptions) are never negative: a negative O/U line is a
        # sign/column error and "Over -0.5" would always grade W. Fail closed.
        raise SettlementInputError("NEGATIVE_OU_LINE")
    if side not in ("over", "under"):
        raise SettlementInputError("SIDE_MUST_BE_OVER_OR_UNDER")
    if value == line:
        return "P"
    return "W" if (value > line) == (side == "over") else "L"


def period_points(event, team_key, period):
    """Points for one team in a period, or None if the period scores are unavailable."""
    sport = event["sport"]
    regs = SPORT_PERIODS[sport]
    scores = event.get(team_key + "_periods")
    final = _score(event.get(team_key + "_score"), team_key + "_score")
    if final is None:
        return None
    if period == "FG":
        return final
    if not isinstance(scores, (list, tuple)) or len(scores) < len(regs):
        return None
    if any(x is None for x in scores):
        return None
    vals = [_score(x, team_key + "_periods") for x in scores]
    reg, ot = vals[:len(regs)], vals[len(regs):]
    if sum(vals) != final:
        raise SettlementInputError("PERIOD_SCORES_DO_NOT_SUM_TO_FINAL")
    if period not in regs and period not in ("H1", "H2"):
        raise SettlementInputError("PERIOD_NOT_PLAYED_IN_SPORT")
    if period in regs and period.startswith("Q"):
        return reg[int(period[1]) - 1]
    if sport == "CBB":
        return reg[0] if period == "H1" else reg[1] + sum(ot)
    return (reg[0] + reg[1]) if period == "H1" else (reg[2] + reg[3] + sum(ot))


def _game_result(sel, ev):
    m, period, side = sel["market"], sel.get("period", "FG"), sel.get("side")
    if period not in PERIODS:
        raise SettlementInputError("UNKNOWN_PERIOD")
    if period not in ("FG", "H1", "H2") and period not in SPORT_PERIODS[ev["sport"]]:
        raise SettlementInputError("PERIOD_NOT_PLAYED_IN_SPORT")   # before data availability
    hp, ap = period_points(ev, "home", period), period_points(ev, "away", period)
    if hp is None or ap is None:
        return None, "PERIOD_SCORES_UNAVAILABLE", None
    if m == "moneyline":
        if sel.get("ways", 2) != 2:
            raise SettlementInputError("ONLY_TWO_WAY_MONEYLINE_SUPPORTED")
        if side not in ("home", "away"):
            raise SettlementInputError("SIDE_MUST_BE_HOME_OR_AWAY")
        if hp == ap:
            # FG football/basketball ties after OT and tied periods refund a two-way ML.
            return "P", "TIED", 0.0
        return ("W" if (hp > ap) == (side == "home") else "L"), None, hp - ap
    line = _num(sel.get("line"))
    if line is None:
        raise SettlementInputError("LINE_REQUIRED")
    if m == "spread":
        if side not in ("home", "away"):
            raise SettlementInputError("SIDE_MUST_BE_HOME_OR_AWAY")
        _check_line_step(line)
        mg = (hp - ap) if side == "home" else (ap - hp)
        v = mg + line
        return ("P" if v == 0 else "W" if v > 0 else "L"), None, mg
    if m == "total":
        return _ou(side, hp + ap, line), None, hp + ap
    if m == "team_total":
        team = sel.get("team")
        if team not in ("home", "away"):
            raise SettlementInputError("TEAM_MUST_BE_HOME_OR_AWAY")
        pts = hp if team == "home" else ap
        return _ou(side, pts, line), None, pts
    raise SettlementInputError("UNSUPPORTED_MARKET")


def _check_player_shape(sel):
    """Refuse a malformed player selection before box-score availability,
    participation, or (from settle) event status."""
    m, side = sel.get("market"), sel.get("side")
    if m in TD_MARKETS and side not in ("yes", "no"):
        raise SettlementInputError("SIDE_MUST_BE_YES_OR_NO")
    if m in PLAYER_OU and side not in ("over", "under"):
        raise SettlementInputError("SIDE_MUST_BE_OVER_OR_UNDER")
    if m in PLAYER_OU and _num(sel.get("line")) is None:
        raise SettlementInputError("LINE_REQUIRED")


def _player_result(sel, ev, players):
    m, side = sel["market"], sel.get("side")
    # Selection shape is validated before box-score availability / participation.
    _check_player_shape(sel)
    if sel.get("period", "FG") != "FG":
        return None, "PLAYER_PERIOD_PROPS_UNSUPPORTED", None
    pid = sel.get("player_id")
    if not isinstance(pid, str) or not pid.strip():
        raise SettlementInputError("PLAYER_ID_REQUIRED")
    if not isinstance(players, dict):
        return None, "NO_PLAYER_BOX_SCORE", None
    rec = players.get(pid)
    if rec is None:
        return None, "PLAYER_NOT_IN_BOX_SCORE", None
    team = sel.get("team")
    if team is not None:
        # Verify identity before any VOID/grade; a box with no team cannot confirm it.
        if rec.get("team") is None:
            return None, "PLAYER_TEAM_UNVERIFIED", None
        if team != rec.get("team"):
            raise SettlementInputError("PLAYER_TEAM_MISMATCH")
    if rec.get("participated") is False:
        return "VOID", "PLAYER_DID_NOT_PARTICIPATE", None
    if rec.get("participated") is not True:
        return None, "PARTICIPATION_UNKNOWN", None
    if m in TD_MARKETS:
        if any(rec.get(k) in (None, "") for k in TD_FIELDS):
            return None, "TD_FIELDS_INCOMPLETE", None
        v = {k: _score(rec[k], k) for k in TD_FIELDS}
        tds = sum(v.values())
        # nflverse may credit one fumble-return TD as both a fumble-recovery and a defensive TD.
        low = tds - min(v["fumble_recovery_tds"], v["def_tds"])
        need = TD_MARKETS[m]
        if low < need <= tds:
            return None, "TD_COUNT_AMBIGUOUS", None
        hit = low >= need
        if side not in ("yes", "no"):
            raise SettlementInputError("SIDE_MUST_BE_YES_OR_NO")
        return ("W" if hit == (side == "yes") else "L"), None, (low if hit else tds)
    cols = PLAYER_OU.get(m)
    if cols is None:
        raise SettlementInputError("UNSUPPORTED_MARKET")
    raw = [rec.get(c) for c in cols]
    if any(isinstance(r, bool) for r in raw):
        raise SettlementInputError("BAD_PLAYER_STAT")
    vals = [_num(r) for r in raw]
    if any(v is None for v in vals):
        return None, "PLAYER_STAT_MISSING", None
    for c, x in zip(cols, vals):
        # Box-score stats are whole numbers; only yardage may be negative.
        if not x.is_integer() or (x < 0 and c not in YARD_FIELDS):
            raise SettlementInputError("BAD_PLAYER_STAT:" + c)
    line = _num(sel.get("line"))
    if line is None:
        raise SettlementInputError("LINE_REQUIRED")
    v = sum(vals)
    return _ou(side, v, line), None, v


def _check_game_shape(sel):
    """Refuse a malformed game selection before score availability or event status."""
    m, side = sel.get("market"), sel.get("side")
    if m not in ("moneyline", "spread", "total", "team_total"):
        raise SettlementInputError("UNSUPPORTED_MARKET")
    if m == "moneyline":
        if sel.get("ways", 2) != 2:
            raise SettlementInputError("ONLY_TWO_WAY_MONEYLINE_SUPPORTED")
        if side not in ("home", "away"):
            raise SettlementInputError("SIDE_MUST_BE_HOME_OR_AWAY")
        return
    if _num(sel.get("line")) is None:
        raise SettlementInputError("LINE_REQUIRED")
    if m == "spread" and side not in ("home", "away"):
        raise SettlementInputError("SIDE_MUST_BE_HOME_OR_AWAY")
    if m in ("total", "team_total") and side not in ("over", "under"):
        raise SettlementInputError("SIDE_MUST_BE_OVER_OR_UNDER")
    if m == "team_total" and sel.get("team") not in ("home", "away"):
        raise SettlementInputError("TEAM_MUST_BE_HOME_OR_AWAY")


def _check_period_sport(sel, ev):
    """A period the sport does not play is malformed wherever it appears; refuse it
    before event status so it can never fall through to VOID/UNGRADED. Mirrors the
    backstop check inside _game_result, which still runs on the grading path."""
    period = sel.get("period", "FG")
    if period not in PERIODS:
        raise SettlementInputError("UNKNOWN_PERIOD")
    if period not in ("FG", "H1", "H2") and period not in SPORT_PERIODS[ev["sport"]]:
        raise SettlementInputError("PERIOD_NOT_PLAYED_IN_SPORT")


def _team_key(v):
    return " ".join(v.split()).casefold() if isinstance(v, str) and v.strip() else None


def _check_orientation(sel, ev):
    """If the selection names home/away teams, the event must name the same teams in the
    same orientation; a reversed card would otherwise grade side=home on the wrong team."""
    sh, sa = _team_key(sel.get("home_team")), _team_key(sel.get("away_team"))
    if sh is None and sa is None:
        return
    if sh is None or sa is None:
        raise SettlementInputError("SELECTION_TEAMS_INCOMPLETE")
    eh, ea = _team_key(ev.get("home_team")), _team_key(ev.get("away_team"))
    if eh is None or ea is None:
        raise SettlementInputError("EVENT_TEAMS_REQUIRED")
    if (sh, sa) == (ea, eh):
        raise SettlementInputError("HOME_AWAY_ORIENTATION_REVERSED")
    if (sh, sa) != (eh, ea):
        raise SettlementInputError("TEAM_IDENTITY_MISMATCH")


def settle(selection, event, players=None):
    """Grade one selection. Returns a frozen GradeRecord; never mutates inputs."""
    if not isinstance(selection, dict) or not isinstance(event, dict):
        raise SettlementInputError("SELECTION_AND_EVENT_MUST_BE_OBJECTS")
    snap = json.loads(json.dumps(selection, default=str))
    try:
        sha = _digest(snap)
    except ValueError:   # NaN / inf in the selection: reject as input, never a bare ValueError
        raise SettlementInputError("NONFINITE_VALUE_IN_SELECTION") from None
    if event.get("sport") not in SPORT_PERIODS:
        raise SettlementInputError("UNSUPPORTED_SPORT")
    if selection.get("sport") != event["sport"]:
        raise SettlementInputError("SPORT_MISMATCH")
    for obj, who in ((selection, "SELECTION"), (event, "EVENT")):
        eid = obj.get("event_id")
        if not isinstance(eid, str) or not eid.strip():
            raise SettlementInputError(who + "_EVENT_ID_REQUIRED")
    if selection["event_id"] != event["event_id"]:
        raise SettlementInputError("EVENT_ID_MISMATCH")
    _check_orientation(selection, event)
    price = _american(selection.get("price"))
    # Shape is validated before event status: a malformed selection must be refused,
    # never settled VOID/UNGRADED by fall-through on a cancelled/reviewed event.
    if selection.get("market") in PLAYER_OU or selection.get("market") in TD_MARKETS:
        _check_player_shape(selection)
    else:
        _check_game_shape(selection)
        _check_period_sport(selection, event)
    status = str(event.get("status") or "").lower()
    if status in VOID_STATUSES:
        res, why, val = "VOID", "EVENT_" + status.upper(), None
    elif status in REVIEW_STATUSES:
        res, why, val = "UNGRADED", "EVENT_" + status.upper() + "_BOOK_RULE_REVIEW_REQUIRED", None
    elif status != "final":
        res, why, val = "UNGRADED", "EVENT_NOT_FINAL", None
    elif _score(event.get("home_score"), "home_score") is None or \
            _score(event.get("away_score"), "away_score") is None:
        res, why, val = "UNGRADED", "FINAL_SCORE_MISSING", None
    elif event["sport"] in NO_TIE_SPORTS and \
            _score(event["home_score"], "home_score") == _score(event["away_score"], "away_score"):
        res, why, val = "UNGRADED", "TIED_FINAL_IMPOSSIBLE_" + event["sport"], None
    else:
        m = selection.get("market")
        if m in PLAYER_OU or m in TD_MARKETS:
            res, why, val = _player_result(selection, event, players)
        else:
            res, why, val = _game_result(selection, event)
        if res is None:
            res = "UNGRADED"
    return GradeRecord(result=res, reason=why, profit_units=_profit(res, price),
                       graded_value=val, selection_sha256=sha,
                       selection=MappingProxyType(snap))


def nflverse_players(rows, season, week, team=None):
    """nflverse weekly rows -> {player_id: box record}. Players present in the weekly file
    recorded a stat; absence means UNKNOWN (not DNP), so they are simply not included."""
    if isinstance(team, str):
        # exact code match: substring test would let "LA" (Rams) through a "LAC" filter
        if not team.strip():
            raise SettlementInputError("TEAM_FILTER_EMPTY")
        team = {team}
    out = {}
    for r in rows:
        if str(r.get("season")) != str(season) or str(r.get("week")) != str(week):
            continue
        if team is not None and r.get("recent_team", r.get("team")) not in team:
            continue
        pid = r.get("player_id")
        if not pid:
            continue
        if pid in out:
            raise SettlementInputError("DUPLICATE_PLAYER_ROW")
        rec = {"participated": True, "team": r.get("recent_team", r.get("team"))}
        for k in ("passing_yards", "passing_tds", "attempts", "completions", "rushing_yards",
                  "carries", "receiving_yards", "receptions", "rushing_tds", "receiving_tds",
                  "special_teams_tds", "fumble_recovery_tds", "def_tds", "passing_interceptions"):
            v = r.get(k)
            if v is None and k == "passing_interceptions":
                v = r.get("interceptions")   # older nflverse player-stats column name
            # NA in the CSV stays absent (unknown, not zero)
            if v is not None and str(v).strip().upper() not in ("", "NA", "N/A"):
                rec[k] = v
        out[pid] = rec
    return out
