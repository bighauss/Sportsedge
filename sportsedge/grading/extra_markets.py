"""Settlement for the markets settlement.py does not cover. PAPER research grading, fail closed.

`settle_any(selection, event, players)` returns the same GradeRecord. A market settlement.py already
grades is passed to it unchanged; everything else here borrows its input checks and three existing
rule sets:
  football / CBB  first TD, longest play, kicking, sacks, tackles, steals, double-doubles, combos
  MLB             sportsedge/validation/mlb_statsapi_grader.py (innings, official-game rules), plus
                  F5 run line and F5 team totals, and player counting stats
  PGA             research/pga/dk_settlement_rules.py (dead heats, withdrawals, matchups)

Missing or contradictory evidence is UNGRADED with a reason; it is never a loss. One result is new:
DEAD_HEAT, where part of the stake is settled at full odds, so profit is stake_factor * dec - 1.
The MLB and golf book rules were written from public text and have not been confirmed on a live
DraftKings page (see those modules).
"""
from __future__ import annotations

from types import MappingProxyType
import json

from research.pga import dk_settlement_rules as G
from sportsedge.validation import mlb_statsapi_grader as M

from . import settlement as S

RESULTS = S.RESULTS + ("DEAD_HEAT",)
Bad = S.SettlementInputError

# market -> box-score fields that are summed. Half sacks are the only non-integer stat.
PLAYER_OU = {
    "FOOTBALL": {"longest_reception": ("longest_reception",), "longest_rush": ("longest_rush",),
                 "longest_completion": ("longest_completion",), "fg_made": ("fg_made",), "xp_made": ("xp_made",),
                 "kicking_points": ("fg_made", "fg_made", "fg_made", "xp_made"), "sacks": ("def_sacks",),
                 "def_interceptions": ("def_interceptions",), "tackles_solo": ("tackles_solo",),
                 "tackles_assists": ("tackles_combined",), "targets": ("targets",)},
    "CBB": {"steals": ("steals",), "blocks": ("blocks",), "turnovers": ("turnovers",), "pr": ("points", "rebounds"),
            "pa": ("points", "assists"), "ra": ("rebounds", "assists"), "stl_blk": ("steals", "blocks")},
    "MLB": {"hits": ("hits",), "total_bases": ("total_bases",), "home_runs": ("home_runs",), "rbi": ("rbi",),
            "runs": ("runs",), "batter_walks": ("walks",), "stolen_bases": ("stolen_bases",),
            "hits_runs_rbi": ("hits", "runs", "rbi"), "pitcher_k": ("pitcher_k",), "pitcher_outs": ("pitcher_outs",),
            "pitcher_hits": ("pitcher_hits",), "pitcher_er": ("pitcher_er",), "pitcher_walks": ("pitcher_bb",)},
}
PLAYER_OU["NFL"] = PLAYER_OU["CFB"] = PLAYER_OU["FOOTBALL"]
QUARTER_LINES = {"sacks"}          # as in price_board: 0.25 and 0.75 sacks are plain lines that cannot push
MAY_BE_NEGATIVE = {"longest_reception", "longest_rush"}
MLB_GAME = {"moneyline": "ML", "spread": "RL", "total": "TOTAL", "team_total": "TEAM_TOTAL"}
DOUBLES = {"double_double": 2, "triple_double": 3}
TOP_N = {"top_5": 5, "top_10": 10, "top_20": 20, "top_30": 30, "top_40": 40}
GOLF_YES = {"outright", "make_cut", "first_round_leader", "three_ball", *TOP_N}
ROUNDS = ("R1", "R2", "R3", "R4")


def settle_any(selection, event, players=None):
    if not isinstance(selection, dict) or not isinstance(event, dict):
        raise Bad("SELECTION_AND_EVENT_MUST_BE_OBJECTS")
    sport, market = event.get("sport"), selection.get("market")
    if sport in S.SPORT_PERIODS and market not in PLAYER_OU[sport] and market not in DOUBLES and market != "first_td":
        return S.settle(selection, event, players)
    if sport not in ("NFL", "CFB", "CBB", "MLB", "PGA"):
        raise Bad("UNSUPPORTED_SPORT")
    if selection.get("sport") != sport:
        raise Bad("SPORT_MISMATCH")
    for obj, who in ((selection, "SELECTION"), (event, "EVENT")):
        if not isinstance(obj.get("event_id"), str) or not obj["event_id"].strip():
            raise Bad(who + "_EVENT_ID_REQUIRED")
    if selection["event_id"] != event["event_id"]:
        raise Bad("EVENT_ID_MISMATCH")
    S._check_orientation(selection, event)
    price = S._american(selection.get("price"))
    snap = json.loads(json.dumps(selection, default=str))
    try:
        sha = S._digest(snap)
    except ValueError:
        raise Bad("NONFINITE_VALUE_IN_SELECTION") from None
    grade = _golf if sport == "PGA" else _mlb if sport == "MLB" else _box
    if S._num(selection.get("line")) is not None:
        selection = {**selection, "line": S._num(selection["line"])}       # settlement.py reads "8.5" too
    factor = None
    shape = grade(selection, None, None)            # malformed selections are refused before event status
    status = str(event.get("status") or "").lower()
    if status in S.VOID_STATUSES:
        res, why, val = "VOID", "EVENT_" + status.upper(), None
    elif status in S.REVIEW_STATUSES:
        res, why, val = "UNGRADED", "EVENT_" + status.upper() + "_BOOK_RULE_REVIEW_REQUIRED", None
    elif status != "final" and not (sport == "MLB" and status == "shortened"):
        res, why, val = "UNGRADED", "EVENT_NOT_FINAL", None
    else:
        out = shape(event, players)
        res, why, val = out[:3]
        factor = out[3] if len(out) > 3 else None
        res = res or "UNGRADED"
    dec = price / 100 + 1 if price > 0 else 100 / -price + 1
    profit = float(factor) * dec - 1 if res == "DEAD_HEAT" else S._profit(res, price)
    return S.GradeRecord(result=res, reason=why, profit_units=profit, graded_value=val, selection_sha256=sha,
                         selection=MappingProxyType(snap))


def _need(ok, code):
    if not ok:
        raise Bad(code)


def _line(sel, half=True):
    x = S._num(sel.get("line"))
    _need(x is not None, "LINE_REQUIRED")
    if half and not _quarter(sel, x):
        S._check_line_step(x)
    return x


def _quarter(sel, line):
    return sel["market"] in QUARTER_LINES and not (line * 2).is_integer() and (line * 4).is_integer()


def _player(sel, players):
    """(record, None) or (None, graded tuple)."""
    if not isinstance(players, dict):
        return None, (None, "NO_PLAYER_BOX_SCORE", None)
    rec = players.get(sel["player_id"])
    if rec is None:
        return None, (None, "PLAYER_NOT_IN_BOX_SCORE", None)
    if sel.get("team") is not None:
        if rec.get("team") is None:
            return None, (None, "PLAYER_TEAM_UNVERIFIED", None)
        _need(sel["team"] == rec["team"], "PLAYER_TEAM_MISMATCH")
    if rec.get("participated") is False:
        return None, ("VOID", "PLAYER_DID_NOT_PARTICIPATE", None)
    if rec.get("participated") is not True:
        return None, (None, "PARTICIPATION_UNKNOWN", None)
    return rec, None


def _stat(rec, fields):
    """Sum of the fields, or None when any is missing."""
    total = 0.0
    for f in fields:
        raw = rec.get(f)
        x = None if isinstance(raw, bool) else S._num(raw)
        if x is None:
            return None
        whole = (x * 2).is_integer() if f == "def_sacks" else x.is_integer()
        _need(whole and (x >= 0 or f in MAY_BE_NEGATIVE), "BAD_PLAYER_STAT:" + f)
        total += x
    return total


def _ou(sel, value, line):
    """S._ou, plus the quarter lines it refuses; no stat can land on one, so there is no push."""
    if _quarter(sel, line):
        return "W" if (value > line) == (sel["side"] == "over") else "L"
    return S._ou(sel["side"], value, line)


def _yes_no(hit, side):
    return "W" if hit == (side == "yes") else "L"


def _box(sel, _e, _p):
    """Football and CBB player markets."""
    market, side = sel["market"], sel.get("side")
    pid = sel.get("player_id")
    _need(isinstance(pid, str) and pid.strip(), "PLAYER_ID_REQUIRED")
    fields = PLAYER_OU.get(sel["sport"], {}).get(market)
    if fields:
        _need(side in ("over", "under"), "SIDE_MUST_BE_OVER_OR_UNDER")
        line = _line(sel)
        _need(line >= 0, "NEGATIVE_OU_LINE")
    else:
        _need(side in ("yes", "no"), "SIDE_MUST_BE_YES_OR_NO")
        _need((market in DOUBLES) == (sel["sport"] == "CBB"), "UNSUPPORTED_MARKET")

    def run(event, players):
        if sel.get("period", "FG") != "FG":
            return None, "PLAYER_PERIOD_PROPS_UNSUPPORTED", None
        rec, done = _player(sel, players)
        if done:
            return done
        if fields:
            v = _stat(rec, fields)
            return (None, "PLAYER_STAT_MISSING", None) if v is None else (_ou(sel, v, line), None, v)
        if market in DOUBLES:
            cats = [_stat(rec, (f,)) for f in ("points", "rebounds", "assists", "steals", "blocks")]
            if None in cats:
                return None, "PLAYER_STAT_MISSING", None
            n = sum(c >= 10 for c in cats)
            return _yes_no(n >= DOUBLES[market], side), None, float(n)
        return _first_td(sel, event, players)
    return run


def _first_td(sel, event, players):
    """event["td_order"]: scorer ids in game order (None = a touchdown credited to no player).
    event["td_order_complete"] must be True, and every player the box credits with a touchdown must
    be in the list, so a missing early score cannot turn the second touchdown into the first."""
    order = event.get("td_order")
    if not isinstance(order, (list, tuple)) or event.get("td_order_complete") is not True:
        return None, "TD_ORDER_MISSING", None
    for pid, rec in players.items():
        if any(S._num(rec.get(f)) for f in S.TD_FIELDS) and pid not in order:
            return None, "TD_ORDER_DISAGREES_WITH_BOX", None
    hit = bool(order) and order[0] == sel["player_id"]
    if order and order[0] is None:
        return None, "FIRST_TD_SCORER_UNKNOWN", None
    return _yes_no(hit, sel["side"]), None if order else "NO_TOUCHDOWN_SCORED", None


# -- MLB --------------------------------------------------------------------------------------------
def _mlb(sel, _e, _p):
    market, side, period = sel.get("market"), sel.get("side"), sel.get("period", "FG")
    fields = PLAYER_OU["MLB"].get(market)
    if fields:
        _need(isinstance(sel.get("player_id"), str) and sel["player_id"].strip(), "PLAYER_ID_REQUIRED")
        _need(side in ("over", "under"), "SIDE_MUST_BE_OVER_OR_UNDER")
        _need(period == "FG", "PERIOD_NOT_SUPPORTED")
        _need(_line(sel) >= 0, "NEGATIVE_OU_LINE")
    elif market in MLB_GAME:
        _need(period in ("FG", "F5"), "PERIOD_NOT_SUPPORTED")
        _need(side in (("home", "away") if market in ("moneyline", "spread") else ("over", "under")), "SIDE_INVALID")
        _need(market != "team_total" or sel.get("team") in ("home", "away"), "TEAM_MUST_BE_HOME_OR_AWAY")
        if market != "moneyline":
            _need(_line(sel) >= 0 or market == "spread", "NEGATIVE_OU_LINE")
    else:
        _need(market in ("nrfi", "yrfi") and side in ("yes", "no"), "UNSUPPORTED_MARKET")

    def run(event, players):
        """event["innings"]: [[away, home], ...] with None for a half that was not played."""
        inn = _innings(event)
        if isinstance(inn, str):
            return None, inn, None
        status = "SHORTENED" if str(event["status"]).lower() == "shortened" else "FINAL"
        if fields:
            if status != "FINAL" or not M._official(inn, "FINAL", M.REGULATION_INNINGS):
                return None, "REGULATION_NOT_COMPLETE", None
            rec, done = _player(sel, players)
            if done:
                return done
            if market.startswith("pitcher_") and rec.get("started") is not True:
                return ("VOID", "PITCHER_DID_NOT_START", None) if rec.get("started") is False else \
                       (None, "STARTER_STATUS_UNKNOWN", None)
            v = _stat(rec, fields)
            return (None, "PLAYER_STAT_MISSING", None) if v is None else (S._ou(side, v, sel["line"]), None, v)
        if market in ("nrfi", "yrfi"):
            g = M.grade_game({"market": market.upper()}, inn, status)
            if g["result"] == "NO_GRADE":
                return None, g["reason"], None
            return (g["result"] if side == "yes" else {"W": "L", "L": "W"}[g["result"]]), None, float(sum(inn[0]))
        if period == "F5":
            if not M._complete(inn, M.F5_INNINGS):
                return None, "F5_NOT_COMPLETE", None
            away, home = (float(sum(p[i] for p in inn[:M.F5_INNINGS])) for i in (0, 1))
            if market == "moneyline":
                return ("P", "F5_TIE", 0.0) if home == away else (_yes_no((home > away) == (side == "home"), "yes"), None, home - away)
            if market == "spread":
                v = (home - away if side == "home" else away - home)
                adj = v + sel["line"]
                return "P" if adj == 0 else "W" if adj > 0 else "L", None, v
            v = home + away if market == "total" else home if sel["team"] == "home" else away
            return S._ou(side, v, sel["line"]), None, v
        g = M.grade_game({"market": MLB_GAME[market], "side": side, "line": sel.get("line"), "team": sel.get("team")}, inn, status)
        if g["result"] == "NO_GRADE":
            return None, g["reason"], None
        away, home = (float(sum(p[i] or 0 for p in inn)) for i in (0, 1))        # the number itself, so two sources can be compared
        value = home + away if market == "total" else (home if sel["team"] == "home" else away) if market == "team_total" else \
            away - home if side == "away" and market == "spread" else home - away
        return g["result"], g["reason"], value
    return run


def _innings(event):
    raw = event.get("innings")
    if not isinstance(raw, (list, tuple)) or not raw:
        return "INNINGS_MISSING"
    out = []
    for i, pair in enumerate(raw):
        _need(isinstance(pair, (list, tuple)) and len(pair) == 2, "BAD_INNINGS")
        a, h = (None if x is None else int(S._score(x, "innings")) for x in pair)
        if a is None or (h is None and i != len(raw) - 1):
            return "INNING_NOT_PLAYED_MID_GAME"
        out.append([a, h])
    for i, key in enumerate(("away_score", "home_score")):
        final = S._score(event.get(key), key)
        if final is None:
            return "FINAL_SCORE_MISSING"
        _need(sum(p[i] or 0 for p in out) == final, "INNINGS_DO_NOT_SUM_TO_FINAL")
    return out


# -- PGA --------------------------------------------------------------------------------------------
def _golf(sel, _e, _p):
    """event: holes_completed (of 72), official_result, field_complete, playoff_held, field.
    field: {player id: {started, made_cut, finish (competition rank, None if none), completed_rounds,
    total_strokes, rounds {R1..R4: strokes}, withdrawn (True for WD or DQ)}}."""
    market, side, period = sel.get("market"), sel.get("side"), sel.get("period", "FG")
    pid = sel.get("player_id")
    others = sel.get("opponents") or []
    _need(isinstance(pid, str) and pid.strip(), "PLAYER_ID_REQUIRED")
    if market == "round_strokes":
        _need(period in ROUNDS and side in ("over", "under") and _line(sel) > 0, "ROUND_SELECTION_INVALID")
    elif market in ("matchup", "three_ball"):
        _need(side == "yes" and len(others) == (1 if market == "matchup" else 2) and pid not in others, "MATCHUP_SELECTION_INVALID")
        _need(period in ROUNDS or (period == "FG" and market == "matchup"), "PERIOD_NOT_SUPPORTED")
    else:
        _need(market in GOLF_YES, "UNSUPPORTED_MARKET")
        _need(side == "yes" or (side == "no" and market == "make_cut"), "SIDE_INVALID")

    def run(event, _players):
        field = event.get("field")
        if not isinstance(field, dict):
            return None, "FIELD_MISSING", None
        names = [pid, *others]
        if any(n not in field for n in names):
            return None, "PLAYER_NOT_IN_FIELD", None
        me = field[pid]
        if any(field[n].get("started") not in (True, False) for n in names):
            return None, "PARTICIPATION_UNKNOWN", None
        if period == "FG" and market != "first_round_leader":
            stands = G.event_status(holes_completed=event.get("holes_completed"), official_result=event.get("official_result") is True)
            if stands != "STANDS":
                return ("VOID", "FEWER_THAN_36_HOLES", None) if stands == "VOID" else (None, "RESULT_NOT_OFFICIAL", None)
        return _golf_market(sel, market, period, me, field, names, event)
    return run


def _golf_market(sel, market, period, me, field, names, event):
    pid = names[0]
    rnd = lambda n, r: S._score((field[n].get("rounds") or {}).get(r), r)
    if market == "matchup" and period == "FG":
        a, b = (field[n] for n in names)
        if any(type(x.get("completed_rounds")) is not int for x in (a, b) if x["started"]):
            return None, "COMPLETED_ROUNDS_MISSING", None
        return _from_golf(G.settle_matchup(a_started=a["started"], b_started=b["started"], a_rounds=a.get("completed_rounds") or 0,
                                           b_rounds=b.get("completed_rounds") or 0, a_score=a.get("total_strokes"),
                                           b_score=b.get("total_strokes"), tie_offered=sel.get("tie_offered") is True))
    if market in ("matchup", "three_ball"):
        if not all(field[n]["started"] for n in names):
            return "VOID", "A_LISTED_GOLFER_DID_NOT_TEE_OFF", None
        got = [rnd(n, period) for n in names]
        if None in got:
            return None, "ROUND_SCORE_MISSING_OR_ROUND_NOT_COMPLETED", None
        if market == "matchup":
            return _from_golf(G.settle_round_matchup(a_finished_round=True, b_finished_round=True, a_score=got[0], b_score=got[1],
                                                     tie_offered=sel.get("tie_offered") is True), got[0])
        return _from_golf(G.settle_top_x(inside_paid_places=got[0] == min(got), tied_at_cutoff=got.count(got[0])), got[0])
    if not me["started"]:
        return _from_golf(G.settle_withdrawn(took_a_stroke=False))
    if market == "round_strokes":
        v = rnd(pid, period)
        return (None, "ROUND_SCORE_MISSING_OR_ROUND_NOT_COMPLETED", None) if v is None else (S._ou(sel["side"], v, sel["line"]), None, v)
    if market == "make_cut":
        if me.get("made_cut") not in (True, False):
            return None, "CUT_STATUS_UNKNOWN", None
        if sel["side"] == "no" and not me["made_cut"] and me.get("withdrawn") is not False:
            # The rules module covers the YES side only; its general withdrawal rule would make NO a loser. Not guessed.
            return None, ("WITHDREW_BEFORE_THE_CUT_NO_SIDE_NOT_DECIDED_BY_RULES" if me.get("withdrawn") is True else
                          "WITHDRAWAL_STATUS_UNKNOWN"), None
        out = _from_golf(G.settle_make_cut(started=True, made_cut=me["made_cut"]))
        return out if sel["side"] == "yes" else ({"W": "L", "L": "W"}[out[0]], *out[1:])
    if event.get("field_complete") is not True:
        return None, "FIELD_NOT_COMPLETE", None              # the number tied sets the payout
    if market == "first_round_leader":
        scores = [rnd(n, "R1") for n, f in field.items() if f.get("started") and not (f.get("withdrawn") and rnd(n, "R1") is None)]
        mine = rnd(pid, "R1")
        if mine is None:
            return _from_golf(G.settle_withdrawn(took_a_stroke=True)) if me.get("withdrawn") else (None, "ROUND_SCORE_MISSING_OR_ROUND_NOT_COMPLETED", None)
        if None in scores:
            return None, "FIELD_NOT_COMPLETE", None
        return _from_golf(G.settle_top_x(inside_paid_places=mine == min(scores), tied_at_cutoff=scores.count(mine)), mine)
    place = me.get("finish")
    if place is None:
        if me.get("withdrawn") is True:
            return _from_golf(G.settle_withdrawn(took_a_stroke=True))
        return ("L", "MISSED_CUT", None) if me.get("made_cut") is False else (None, "FINISH_MISSING", None)
    _need(type(place) is int and place >= 1, "BAD_FINISH")
    ranks = [f["finish"] for f in field.values() if f.get("finish") is not None]
    tied = ranks.count(place)
    if sum(r < place for r in ranks) != place - 1:
        return None, "FINISH_RANKS_DO_NOT_ADD_UP", None
    if market == "outright":
        if type(event.get("playoff_held")) is not bool:
            return None, "PLAYOFF_STATUS_UNKNOWN", None
        first = ranks.count(1)
        if event["playoff_held"] and first != 1:
            return None, "PLAYOFF_WINNER_NOT_IDENTIFIED", None
        return _from_golf(G.settle_outright(is_winner=place == 1, playoff_held=event["playoff_held"], tied_first=first), float(place))
    n = TOP_N[market]
    left = n - place + 1
    return _from_golf(G.settle_top_x(inside_paid_places=place <= n, tied_at_cutoff=tied if 0 < left < tied else 1,
                                     paid_slots_left=left if 0 < left < tied else 1), float(place))


def _from_golf(s, value=None):
    code = {G.Outcome.WON: "W", G.Outcome.LOST: "L", G.Outcome.PUSH: "P", G.Outcome.VOID: "VOID",
            G.Outcome.DEAD_HEAT: "DEAD_HEAT", G.Outcome.RULE_GAP: None}[s.outcome]
    return code, s.reason, value, s.stake_factor


# -- nflverse evidence ------------------------------------------------------------------------------
def nflverse_extras(rows, season, week):
    """nflverse weekly player rows -> {player id: fields for the markets above}. Missing stays missing.
    Combined tackles = solo + with-assist + assists; that sum equalled the separate PFR combined
    column on 99.8% of 6,081 player-games in 2026. Solo tackles are not filled in: whether the book's
    solo count includes a with-assist tackle has not been confirmed, so that market stays ungraded."""
    names = {"fg_made": "fg_made", "pat_made": "xp_made", "def_sacks": "def_sacks", "targets": "targets",
             "def_interceptions": "def_interceptions"}
    out = {}
    for r in rows:
        if str(r.get("season")) != str(season) or str(r.get("week")) != str(week) or not r.get("player_id"):
            continue
        _need(r["player_id"] not in out, "DUPLICATE_PLAYER_ROW")
        rec = {"participated": True, "team": r.get("team") or r.get("recent_team")}
        for a, b in names.items():
            if S._num(r.get(a)) is not None:
                rec[b] = r[a]
        parts = [S._num(r.get(k)) for k in ("def_tackles_solo", "def_tackles_with_assist", "def_tackle_assists")]
        if None not in parts:
            rec["tackles_combined"] = sum(parts)
        for k in S.TD_FIELDS:
            if S._num(r.get(k)) is not None:
                rec[k] = r[k]
        out[r["player_id"]] = rec
    return out


def nflverse_pbp_evidence(rows):
    """One game's play-by-play rows (dicts) -> (td_order fields for the event, {player id: longest plays}).
    A play with a lateral is left out of the longest-play numbers and marks both players unknown."""
    missing = lambda x: x is None or x != x or x == ""
    plays = sorted(rows, key=lambda r: (r.get("order_sequence") if not missing(r.get("order_sequence")) else r["play_id"]))
    _need(len({r["game_id"] for r in plays}) == 1, "ONE_GAME_REQUIRED")
    order = [None if missing(r.get("td_player_id")) else r["td_player_id"] for r in plays if r.get("touchdown") == 1]
    last = plays[-1]
    done = not missing(last.get("total_home_score")) and all(
        max((r[a] for r in plays if not missing(r.get(a))), default=None) == last[b]
        for a, b in (("total_home_score", "home_score"), ("total_away_score", "away_score")))
    best, unknown = {}, set()
    for r in plays:
        lateral = r.get("lateral_reception") == 1 or r.get("lateral_rush") == 1
        for flag, who, field in (("complete_pass", "receiver_player_id", "longest_reception"),
                                 ("complete_pass", "passer_player_id", "longest_completion"),
                                 ("rush_attempt", "rusher_player_id", "longest_rush")):
            if r.get(flag) != 1 or missing(r.get(who)) or r.get("two_point_attempt") == 1 or missing(r.get("yards_gained")):
                continue
            if lateral:
                unknown.add((r[who], field))
            rec = best.setdefault(r[who], {})
            rec[field] = max(rec.get(field, -99), int(r["yards_gained"]))
    for who, field in unknown:
        best[who].pop(field, None)
    return {"td_order": order, "td_order_complete": bool(done)}, best
