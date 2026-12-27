"""Price a normalised DraftKings board from joint draws. PAPER / 0u, unvalidated, never a card.

One output per input row, in input order, so the original denominator survives:
  PRICED    model probability, push-aware EV at the posted price, Monte Carlo standard error;
  NO_MODEL  the engine has no draws for this event, player, stat or period (named);
  NO_PRICE  the quote is missing, malformed, captured after the start, or fails the ladder check;
  WITHHELD  the owner price scope or an owner team exclusion refuses the quote.

Row shape: the bridge's CBB board row (tools/run_it_bridge.py CBB_HEADER), plus optional
`player_id` and, for golf head-to-heads, `opponents` ("id|id"). `line` is the HOME line,
price_a is home / over / yes, price_b is the other side or blank. `rows_from_nfl` and
`rows_from_cfb` turn those two board formats into the same row.

Rules kept from the repo: proportional no-vig on a two-sided quote only; a one-sided price has no
no-vig and no edge; the official model weight is 0, so `p_official` is the market's own no-vig
number; every stake is 0. Prices are read here and nowhere else: they never reach an engine.
"""
from __future__ import annotations

import csv
from datetime import datetime
import io
import math

import numpy as np

from models.common import alt_line_pricing as ALP
from models.common import owner_price_scope as SCOPE
from models.common.guard import exposure_group, is_input_gap

from .draws import STATUS, JointDraws, Leg, NoModel, fair_american

OFFICIAL_MODEL_WEIGHT = 0.0
# The owner's price band was ruled for CBB/CFB cards and extended to NFL in docs/MODEL_STANDARD.md.
# There is no ruling for MLB or PGA: those rows are priced and say so.
SCOPE_SPORTS = ("CBB", "CFB", "NFL")
COLLEGE = ("CBB", "CFB")
NO_TIES = ("CBB", "CFB", "MLB")            # a full game cannot end level
PERIODS = {"": "FG", "H1": "1H", "H2": "2H", "Q1": "1Q", "Q2": "2Q", "Q3": "3Q", "Q4": "4Q", "I1": "1IN"}

PRA = ("POINTS", "REBOUNDS", "ASSISTS")
# board name (lower case) -> candidate stats; the first one the draws hold is used.
STATS = {
    "pass_yds": ["PASS_YDS"], "pass_att": ["PASS_ATT"], "completions": ["COMPLETIONS"], "pass_tds": ["PASS_TDS"],
    "interceptions": ["INTERCEPTIONS"], "rush_yds": ["RUSH_YDS"], "rush_att": ["RUSH_ATT"], "rush_tds": ["RUSH_TDS"],
    "rec_yds": ["REC_YDS"], "receptions": ["RECEPTIONS"], "targets": ["TARGETS"], "rec_tds": ["REC_TDS"],
    "rush_rec_yds": [("RUSH_YDS", "REC_YDS")], "pass_rush_yds": [("PASS_YDS", "RUSH_YDS")],
    "longest_reception": ["LONGEST_RECEPTION"], "longest_rush": ["LONGEST_RUSH"],
    "longest_completion": ["LONGEST_COMPLETION"], "fg_made": ["FG_MADE"], "xp_made": ["XP_MADE"],
    "kicking_points": ["KICKING_POINTS"], "sacks": ["SACKS"], "tackles_assists": ["TACKLES_ASSISTS"],
    "tackles_solo": ["TACKLES_SOLO"], "def_interceptions": ["DEF_INTERCEPTIONS"],
    "points": ["POINTS"], "rebounds": ["REBOUNDS"], "assists": ["ASSISTS"], "threes": ["3PM"], "steals": ["STEALS"],
    "blocks": ["BLOCKS"], "turnovers": ["TURNOVERS"], "pra": [PRA], "pr": [PRA[:2]], "pa": [("POINTS", "ASSISTS")],
    "ra": [PRA[1:]], "stl_blk": [("STEALS", "BLOCKS")],
    "pitcher_k": ["PITCHER_K"], "pitcher_outs": ["PITCHER_OUTS"], "pitcher_hits": ["PITCHER_HITS"],
    "pitcher_er": ["PITCHER_ER"], "pitcher_walks": ["PITCHER_BB"], "hits": ["HITS"], "total_bases": ["TOTAL_BASES"],
    "home_runs": ["HOME_RUNS"], "rbi": ["RBI"], "runs": ["RUNS"], "stolen_bases": ["STOLEN_BASES"],
    "hits_runs_rbi": [("HITS", "RUNS", "RBI")],
    "round_strokes": ["STROKES"], "birdies": ["BIRDIES"], "bogeys": ["BOGEYS"],
}
NAMES = {  # DraftKings and capture wording -> a STATS or special name
    "pass yds": "pass_yds", "passing yards": "pass_yds", "pass attempts": "pass_att", "passing attempts": "pass_att",
    "pass completions": "completions", "passing completions": "completions", "pass_cmp": "completions",
    "pass tds": "pass_tds", "passing tds": "pass_tds", "passing touchdowns": "pass_tds",
    "pass_int": "interceptions", "interceptions thrown": "interceptions", "rush yds": "rush_yds",
    "rushing yards": "rush_yds", "rush yards": "rush_yds", "rush attempts": "rush_att", "rushing attempts": "rush_att",
    "rush tds": "rush_tds", "rec yds": "rec_yds", "receiving yards": "rec_yds", "rec tds": "rec_tds",
    "rush+rec yds": "rush_rec_yds", "rush + rec yds": "rush_rec_yds", "rush + rec yards": "rush_rec_yds",
    "rushing + receiving yards": "rush_rec_yds", "pass+rush yds": "pass_rush_yds",
    "passing + rushing yards": "pass_rush_yds", "longest reception": "longest_reception",
    "longest rush": "longest_rush", "tackles+assists": "tackles_assists", "tackles + assists": "tackles_assists",
    "defensive interceptions": "def_interceptions", "field goals made": "fg_made", "kicking points": "kicking_points",
    "pts": "points", "reb": "rebounds", "ast": "assists", "tpm": "threes", "3pm": "threes",
    "pts + reb + ast": "pra", "pts+reb+ast": "pra", "pts + reb": "pr", "pts+reb": "pr", "pts + ast": "pa",
    "pts+ast": "pa", "reb + ast": "ra", "reb+ast": "ra", "steals + blocks": "stl_blk",
    "strikeouts thrown": "pitcher_k", "pitcher strikeouts": "pitcher_k", "outs recorded": "pitcher_outs",
    "hits allowed": "pitcher_hits", "earned runs allowed": "pitcher_er", "total bases": "total_bases",
    "home runs": "home_runs", "rbis": "rbi", "runs scored": "runs", "hits + runs + rbis": "hits_runs_rbi",
    "moneyline": "ML", "alt spread": "ALT_SPREAD", "alternate spread": "ALT_SPREAD", "alt total": "ALT_TOTAL",
    "alternate total": "ALT_TOTAL", "passing yds": "pass_yds",
    "pass yards": "pass_yds", "pass touchdowns": "pass_tds", "rushing touchdowns": "rush_tds", "rushing tds": "rush_tds",
    "receiving touchdowns": "rec_tds", "receiving tds": "rec_tds", "pass + rush yards": "pass_rush_yds",
    "longest completion": "longest_completion", "3-pointers made": "threes",
    "anytime td": "anytime_td", "anytime td scorer": "anytime_td", "2+ td": "td_2plus", "2+ tds": "td_2plus",
    "3+ td": "td_3plus", "3+ tds": "td_3plus", "first td": "first_td", "first td scorer": "first_td",
    "double-double": "double_double", "double double": "double_double", "triple-double": "triple_double",
    "triple double": "triple_double", "first basket": "first_basket",
}
SIDE_MARKETS = {"SPREAD", "ALT_SPREAD", "ML"}
TOTAL_MARKETS = {"TOTAL", "ALT_TOTAL", "TT_HOME", "TT_AWAY", "ALT_TT_HOME", "ALT_TT_AWAY"}
AT_LEAST_TDS = {"anytime_td": 1, "td_2plus": 2, "td_3plus": 3}
DOUBLES = {"double_double": 2, "triple_double": 3}
FLAG_STATS = {"first_td": "FIRST_TD", "first_basket": "FIRST_BASKET", "make_cut": "MADE_CUT"}
# Half sacks count 0.5, so DraftKings posts 0.25 and 0.75. They are ordinary lines that cannot push, not
# split bets: the captured board that has both priced over 0.75 the same as "at least 1 sack".
QUARTER_LINES = {"sacks"}
TOP_N = {"top_5": 5, "top_10": 10, "top_20": 20, "top_30": 30, "top_40": 40}


class NoPrice(ValueError):
    """The quote cannot be used. Reported as NO_PRICE, never repaired."""


def _utc(s):
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIME")
    return t


def market_name(raw):
    """Canonical market name of a board label. Game markets are upper case, player markets lower."""
    s = " ".join(str(raw).split())
    if s.upper() in SIDE_MARKETS | TOTAL_MARKETS | {"NRFI", "YRFI"}:
        return s.upper()
    low = s.lower()
    if low.startswith("player_"):
        low = low[7:]
    return NAMES.get(low, low)


def _row_market(row):
    """market_name, with a bare "Team Total" turned into the home or away one by the row's team."""
    name = market_name(row.get("market"))
    if name in ("team total", "team_total", "alt team total", "alt_team_total"):
        side = {row.get("home"): "HOME", row.get("away"): "AWAY"}.get(row.get("team") or None)
        if side is None:
            raise NoPrice("TEAM_OF_TEAM_TOTAL_UNKNOWN")
        return ("ALT_TT_" if name.startswith("alt") else "TT_") + side
    return name


# -- per-draw settlement: share of the stake paid at full odds, and stake returned -----------------
def _from_grade(g):
    return (g > 0).astype(float), g == 0


def _need(draws, subject, stats, period):
    for s in stats:
        if all(draws.has(subject, x, period) for x in (s if isinstance(s, tuple) else (s,))):
            return s
    raise NoModel("NO_MODEL:" + "|".join((str(subject), "/".join(map(str, stats)), period)))


def _finish_field(draws):
    ids = [k[0] for k in draws.keys() if k[1] == "FINISH" and k[2] == "FG"]
    if not ids:
        raise NoModel("NO_MODEL:FINISH")
    return ids, np.stack([draws.col(i, "FINISH") for i in ids])


def top_n_share(draws, player, n):
    """Dead-heat share per draw for a top-n finish; FINISH is the competition rank (T5 = 5).

    Refuses a field whose ranks do not add up, because the number tied sets the payout.
    """
    ids, f = _finish_field(draws)
    if str(player) not in ids:
        raise NoModel(f"NO_MODEL:{player}|FINISH|FG")
    mine = f[ids.index(str(player))]
    inside = (mine >= 1) & (mine <= n)
    if ((f < mine).sum(axis=0)[inside] != mine[inside] - 1).any():
        raise NoModel("NO_MODEL:FIELD_RANKS_INCOMPLETE")
    tied = (f == mine).sum(axis=0)
    if n == 1:
        if (tied[inside] > 1).any():          # the wager settles on the playoff, not on a dead heat
            raise NoModel("NO_MODEL:PLAYOFF_NOT_RESOLVED")
        return inside.astype(float)
    return np.where(inside, np.minimum(tied, n - mine + 1) / tied, 0.0)


def _strokes(draws, players, period):
    v = np.stack([draws.col(p, "STROKES", period) for p in players])
    if (v <= 0).any():          # an unfinished round has no score; reading it as 0 would make it the best one
        raise NoModel("NO_MODEL:UNFINISHED_ROUNDS_NEED_A_GOLF_SETTLER")
    return v


def _lowest_share(draws, player, others, period):
    v = _strokes(draws, [player, *others], period)
    low = v == v.min(axis=0)
    return np.where(low[0], 1 / low.sum(axis=0), 0.0)


def _settle(draws, market, period, line, player, others):
    """((share_a, push_a), (share_b, push_b)) per draw. A draw in which a named player does not play
    (PLAYED = 0, or STARTED = 0 in golf) is a void: no win, stake back, on both sides."""
    out = _outcome(draws, market, period, line, player, others)
    flag = "STARTED" if draws.sport == "PGA" else "PLAYED"
    void = np.zeros(draws.n, dtype=bool)
    for who in ([player, *others] if player is not None and market[0].islower() else []):
        if draws.has(who, flag):
            void |= draws.col(who, flag) == 0
    return tuple((np.where(void, 0.0, share), push | void) for share, push in out) if void.any() else out


def _outcome(draws, market, period, line, player, others):
    def leg(kind, a, b, la, lb, **kw):
        return tuple(_from_grade(draws.grade(Leg(kind, s, x, period=period, **kw))) for s, x in ((a, la), (b, lb)))

    def yes(share):
        share = np.asarray(share, dtype=float)
        none = np.zeros(draws.n, dtype=bool)
        return (share, none), (1 - share, none)

    if (period == "FG" and draws.sport in NO_TIES and (market in SIDE_MARKETS or market in TOTAL_MARKETS)
            and (draws.col("HOME", "POINTS") == draws.col("AWAY", "POINTS")).any()):
        raise NoModel("NO_MODEL:OVERTIME_NOT_RESOLVED")     # a regulation score is not a DraftKings full game
    if market == "ML":
        return leg("ML", "HOME", "AWAY", None, None)
    if market in ("SPREAD", "ALT_SPREAD"):
        return leg("SPREAD", "HOME", "AWAY", line, -line)
    if market in ("TOTAL", "ALT_TOTAL"):
        return leg("TOTAL", "OVER", "UNDER", line, line)
    if market in TOTAL_MARKETS:
        return leg("TEAM_TOTAL", "OVER", "UNDER", line, line, subject=market.rsplit("_", 1)[1])
    if market in ("NRFI", "YRFI"):
        runs = draws.col("HOME", "POINTS", "1IN") + draws.col("AWAY", "POINTS", "1IN")
        return yes((runs == 0) == (market == "NRFI"))
    if player is None:
        raise NoModel("NO_MODEL:PLAYER_NOT_RESOLVED")
    if market in AT_LEAST_TDS:
        stat = _need(draws, player, ["TDS", ("RUSH_TDS", "REC_TDS")], period)
        return yes(draws.col(player, stat, period) >= AT_LEAST_TDS[market])
    if market in DOUBLES:
        if draws.has(player, market.upper(), period):
            return yes(draws.col(player, market.upper(), period) > 0)
        cats = ("POINTS", "REBOUNDS", "ASSISTS", "STEALS", "BLOCKS")
        return yes(sum((draws.col(player, c, period) >= 10).astype(int) for c in cats) >= DOUBLES[market])
    if market in FLAG_STATS:
        return yes(draws.col(player, FLAG_STATS[market], period) > 0)
    if market in ("outright", *TOP_N):
        return yes(top_n_share(draws, player, TOP_N.get(market, 1)))
    if market == "first_round_leader":
        field = [k[0] for k in draws.keys() if k[1] == "STROKES" and k[2] == "R1" and k[0] != str(player)]
        return yes(_lowest_share(draws, player, field, "R1"))
    if market == "three_ball" and len(others) == 2 and period != "FG":
        return yes(_lowest_share(draws, player, others, period))
    if market == "matchup" and len(others) == 1:
        mine, theirs = _strokes(draws, [player, others[0]], period)
        d = theirs - mine
        if period == "FG":   # more completed rounds ranks ahead, then the lower score
            r = draws.col(player, "ROUNDS") - draws.col(others[0], "ROUNDS")
            d = np.where(r != 0, r, d)
        return _from_grade(np.sign(d)), _from_grade(-np.sign(d))
    at_least = market.endswith("_at_least")
    base = NAMES.get(market[:-9], market[:-9]) if at_least else market
    if base not in STATS:
        raise NoModel("NO_MODEL:MARKET:" + market)
    stat = _need(draws, player, STATS[base], period)
    if draws.sport == "PGA" and period != "FG":
        _strokes(draws, [player], period)
    if at_least:
        return leg("AT_LEAST", "YES", "NO", line, line, subject=player, stat=stat)
    return leg("OU", "OVER", "UNDER", line, line, subject=player, stat=stat)


SIDES = {**{m: ("HOME", "AWAY") for m in SIDE_MARKETS}, **{m: ("OVER", "UNDER") for m in TOTAL_MARKETS}}
NO_LINE = {"ML", "NRFI", "YRFI", "outright", "first_round_leader", "three_ball", "matchup", *AT_LEAST_TDS, *DOUBLES,
           *FLAG_STATS, *TOP_N}


def _sides(market):
    if market in SIDES:
        return SIDES[market]
    if market == "matchup":
        return ("PLAYER", "OPPONENT")
    return ("YES", "NO") if market in NO_LINE or market.endswith("_at_least") else ("OVER", "UNDER")


def _side(name, share, push, price, p_market, n):
    """Numbers for one side at its posted price. EV is the mean of the per-draw profit."""
    dec = ALP.decimal(price)
    profit = share * dec + push - 1
    w, q = float(share.mean()), float(push.mean())
    cond = w / (1 - q) if q < 1 else None
    out = {"side": name, "price": price, "p_win": w, "p_push": q, "p_loss": 1 - w - q, "p_win_no_push": cond,
           "fair_american": fair_american(cond), "ev_model": float(profit.mean()),
           "ev_mc_se": float(profit.std() / math.sqrt(n)), "p_mc_se": float(share.std() / math.sqrt(n)),
           "p_market": p_market, "edge": None, "p_official": None, "ev_official": None, "input_gap": True}
    if p_market is not None and cond is not None:
        official = ALP.blend(w, p_market, OFFICIAL_MODEL_WEIGHT, q)
        out.update(edge=cond - p_market, p_official=official, ev_official=ALP.ev_per_unit(official, q, price),
                   input_gap=is_input_gap(cond, p_market))
    return out


def price_row(draws, row, *, resolve_player=None, owner_scope=True, settlers=None):
    """Price one row, or raise NoModel / NoPrice. `draws` may be None (no simulation for the event).
    settlers: {sport: f(draws, market, period, line, player, opponents)} returning the same pair of
    (stake share, stake returned) arrays as `_settle`, for a sport whose own module settles its draws."""
    market = _row_market(row)
    period = str(row.get("period") or "FG").upper()
    period = PERIODS.get(period, period)
    sport = str(row.get("sport") or "")
    # The quote first: a bad quote is NO_PRICE whatever the engine can do.
    try:
        a = ALP.american(row.get("price_a") if row.get("price_a") != "" else None)
        b = None if row.get("price_b") in ("", None) else ALP.american(row["price_b"])
    except ALP.AltLineError as e:
        raise NoPrice(str(e)) from None
    line = None
    if market not in NO_LINE:
        try:
            line = float(row.get("line"))
            step = 4 if market in QUARTER_LINES else 2
            if isinstance(row.get("line"), bool) or not math.isfinite(line) or line * step != int(line * step):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise NoPrice("LINE_INVALID") from None
        if line < 0 and market not in ("SPREAD", "ALT_SPREAD"):
            raise NoPrice("LINE_INVALID")
    try:
        start = _utc(row["tip_utc"]) if row.get("tip_utc") else None
        seen = _utc(row["captured_utc"]) if row.get("captured_utc") else None
    except ValueError:
        raise NoPrice("TIMESTAMP_INVALID") from None
    if start and seen and seen >= start:
        raise NoPrice("CAPTURED_AFTER_START")
    if owner_scope:
        why = SCOPE.EXCLUSION_REASON if sport in COLLEGE and any(
            SCOPE.excluded(row.get(k)) for k in ("home", "away")) else None
        if not why and sport in SCOPE_SPORTS:
            why = SCOPE.refusal((a, b), moneyline=market == "ML")
        if why:
            return {"state": "WITHHELD", "reason": why}
    if draws is None:
        raise NoModel("NO_MODEL:EVENT_NOT_SIMULATED")
    if draws.sport != sport:
        raise NoModel("NO_MODEL:SPORT_MISMATCH")
    asof = _utc(draws.asof_utc)
    if start and asof >= start:
        raise NoModel("NO_MODEL:MODEL_ASOF_AFTER_START")
    player = row.get("player_id") or None
    if player is None and row.get("player") and resolve_player:
        player = resolve_player(row)
    others = [x for x in str(row.get("opponents") or "").split("|") if x]
    settled = (settlers or {}).get(sport, _settle)(draws, market, period, line, player, others)
    nv = ALP.novig(a, b) if b is not None else (None, None)
    names, group_kind = _sides(market), ("Side" if market in SIDE_MARKETS else
                                         "Total" if market in TOTAL_MARKETS | {"NRFI", "YRFI"} else "Prop")
    sides = [_side(names[0], *settled[0], a, nv[0], draws.n)]
    if b is not None:
        sides.append(_side(names[1], *settled[1], b, nv[1], draws.n))
    return {"state": "PRICED", "reason": None if b is not None else "ONE_SIDED_PRICE_NO_NOVIG_NO_EDGE",
            "market": market, "period": period, "line": line, "sides": sides, "n_draws": draws.n,
            "model_version": draws.model_version, "model_asof_utc": draws.asof_utc,
            "model_asof_after_quote": bool(seen and asof > seen),
            "owner_price_scope": "APPLIED" if owner_scope and sport in SCOPE_SPORTS else
                                 "OFF_BY_CALLER" if not owner_scope else "NO_RULING_FOR_SPORT",
            "exposure_group": exposure_group(event_key(row), group_kind, str(player))}


def profit_draws(draws, row, side, *, resolve_player=None, owner_scope=True, settlers=None):
    """(priced side dict, exposure group, per-draw profit of 1 unit) for one side of a priced row.
    Every gate of price_row applies first: a row that is not PRICED raises NoPrice or NoModel."""
    res = price_row(draws, row, resolve_player=resolve_player, owner_scope=owner_scope, settlers=settlers)
    if res["state"] != "PRICED":
        raise NoPrice(res["reason"])
    names = [s["side"] for s in res["sides"]]
    if side not in names:
        raise NoPrice("SIDE_NOT_PRICED:" + str(side))
    i = names.index(side)
    player = row.get("player_id") or (resolve_player(row) if row.get("player") and resolve_player else None)
    others = [x for x in str(row.get("opponents") or "").split("|") if x]
    settle = (settlers or {}).get(draws.sport, _settle)
    share, push = settle(draws, res["market"], res["period"], res["line"], player, others)[i]
    return res["sides"][i], res["exposure_group"], share * ALP.decimal(res["sides"][i]["price"]) + push - 1


def event_key(row):
    return str(row.get("dk_event_id") or f"{row.get('away')}@{row.get('home')}")


def _ladder_refusals(rows):
    """Row index -> reason, from the shared ladder check (duplicate, conflicting, non-monotone)."""
    groups, main = {}, {}
    for i, r in enumerate(rows):
        m = market_name(r.get("market"))
        if m not in ("SPREAD", "TOTAL", "ALT_SPREAD", "ALT_TOTAL") or r.get("price_b") in ("", None):
            continue
        key = (event_key(r), m.removeprefix("ALT_"), str(r.get("period") or "FG"))
        if m.startswith("ALT_"):
            groups.setdefault(key, []).append((i, (r.get("line"), r.get("price_a"), r.get("price_b"))))
        else:
            main[key] = (r.get("line"), r.get("price_a"), r.get("price_b"))
    out = {}
    for key, rungs in groups.items():
        _, refused = ALP.check_ladder(key[1].lower(), [q for _, q in rungs], main.get(key))
        why = {}
        for line, reason in refused:
            if isinstance(line, float):
                why.setdefault(line, reason)
        for i, q in rungs:
            try:
                reason = why.get(float(q[0]))
            except (TypeError, ValueError):
                reason = None
            if reason:
                out[i] = reason
    return out


def price_board(draws_by_event, rows, *, resolve_player=None, owner_scope=True, settlers=None):
    """draws_by_event: {dk_event_id or "AWAY@HOME": JointDraws}. resolve_player(row) -> subject id
    or None. Returns {"rows": one result per input row, "counts", "denominator", ...}."""
    if isinstance(draws_by_event, JointDraws):
        raise ValueError("DRAWS_BY_EVENT_MAPPING_REQUIRED")
    rows, out = list(rows), []
    ladder = _ladder_refusals(rows)
    digests = {k: d.digest() for k, d in draws_by_event.items() if d is not None}
    for i, row in enumerate(rows):
        base = {"row": i, "event": event_key(row), "board_market": row.get("market"), "player": row.get("player") or None,
                "status": STATUS, "stake_u": 0, "official_counted": 0}
        try:
            if i in ladder:
                raise NoPrice(ladder[i])
            res = price_row(draws_by_event.get(base["event"]), row, resolve_player=resolve_player,
                            owner_scope=owner_scope, settlers=settlers)
            res["draws_sha256"] = digests.get(base["event"])
        except NoPrice as e:
            res = {"state": "NO_PRICE", "reason": str(e)}
        except NoModel as e:
            res = {"state": "NO_MODEL", "reason": str(e)}
        except ValueError as e:          # e.g. an unknown period: the engine cannot be asked this question
            res = {"state": "NO_MODEL", "reason": "NO_MODEL:" + str(e)}
        out.append({**base, **res})
    counts = {s: sum(r["state"] == s for r in out) for s in ("PRICED", "NO_MODEL", "NO_PRICE", "WITHHELD")}
    return {"status": STATUS, "stake_u": 0, "official_model_weight": OFFICIAL_MODEL_WEIGHT,
            "denominator": len(rows), "counts": counts, "rows": out}


# -- the other two board formats -------------------------------------------------------------------
def rows_from_cbb(board_csv):
    return [dict(r) for r in csv.DictReader(io.StringIO(board_csv))]


def _neg(line):
    try:
        x = -float(line)
    except (TypeError, ValueError):
        return line
    return "0" if x == 0 else f"{x:g}"


def rows_from_nfl(games_csv, props_csv="", *, tip_utc="", captured_utc=""):
    """NFL games + props CSV (bridge format). An away-side spread or moneyline is flipped to the home
    side with its prices swapped. A prop row names a team, not a game: it takes the game its team
    plays on this board, or stays without an event when that is not unique."""
    out, games = [], {}
    for r in csv.DictReader(io.StringIO(games_csv)):
        ev = {"sport": "NFL", "home": r["home"], "away": r["away"], "period": r.get("period") or "FG", "player": "",
              "tip_utc": tip_utc, "captured_utc": captured_utc}
        for t in (r["home"], r["away"]):
            games.setdefault(t, set()).add((r["away"], r["home"]))
        m, side, line, a, b = r["market"], r.get("side"), r["line"], r["price_a"], r.get("price_b") or ""
        name = {"spread": "SPREAD", "moneyline": "ML", "total": "TOTAL"}.get(m, m)
        if m == "team_total" and side in ("home", "away"):
            name = "TT_" + side.upper()
        elif m in ("spread", "moneyline") and side == "away":
            line, a, b = _neg(line), b, a
        out.append({**ev, "market": name, "line": line, "price_a": a, "price_b": b, "selection": r.get("selection", "")})
    for r in csv.DictReader(io.StringIO(props_csv or "")):
        found = games.get(r["team"], set())
        away, home = next(iter(found)) if len(found) == 1 else ("", "")
        out.append({"sport": "NFL", "home": home, "away": away, "period": r.get("period") or "FG", "player": r["player"],
                    "team": r["team"], "market": r["market"], "line": r["line"], "price_a": r["price_over"],
                    "price_b": r.get("price_under") or "", "tip_utc": tip_utc, "captured_utc": captured_utc})
    return out


def rows_from_cfb(doc):
    """models/cfb/lines JSON -> rows. Offered markets only; a missing opposite price stays blank."""
    from tools.run_it_bridge import CFB_MARKETS
    out = []
    for g in doc["lines"]:
        ev = {"sport": "CFB", "home": g["homeTeam"], "away": g["awayTeam"], "player": "",
              "dk_event_id": g.get("dk_event_id", ""), "tip_utc": g.get("kickoff_utc", ""),
              "captured_utc": doc.get("captured", "")}
        for name, (line, a, b) in CFB_MARKETS.items():
            if any(g.get(f) is not None for f in (line, a, b) if f):
                period, mk = ("H1", name[3:]) if name.startswith("H1_") else ("FG", name)
                out.append({**ev, "market": mk, "period": period, "line": g.get(line) if line else "",
                            "price_a": g.get(a), "price_b": g.get(b) if g.get(b) is not None else ""})
    ids = {(r["away"], r["home"]): r for r in out}
    for p in doc.get("props", []):
        ref = ids.get((p["away"], p["home"]), {})
        out.append({"sport": "CFB", "home": p["home"], "away": p["away"], "player": p["player"], "team": p.get("teamAbbr"),
                    "market": p["market"], "period": "FG", "line": p["line"], "price_a": p["overOdds"], "price_b": "",
                    **{k: ref.get(k, "") for k in ("dk_event_id", "tip_utc", "captured_utc")}})
    return out
