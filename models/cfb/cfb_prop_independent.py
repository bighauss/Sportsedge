#!/usr/bin/env python3
"""CFB player-stat challenger with a market-blind forecast (issue #455).

Versioned beside the pinned model; sportsedge_cfb_model.py is imported and never modified.

The forecast distribution is built from usage, the team projection and opponent features ONLY.
It is frozen and hashed BEFORE any sportsbook quote is read. Quotes are joined afterwards
solely to price a threshold against the already-frozen distribution.

Three separate things, never mixed:
  * independent forecast  -> independent_distribution / freeze_distributions (label INDEPENDENT)
  * quote pricing         -> price_props_independent (uses the frozen distribution unchanged)
  * quote-anchored mean   -> market_implied_mean / hybrid_mean (label MARKET_ANCHORED_RESEARCH,
                             diagnostic only; not used by the pricing path, never bet-eligible)

Identity: distributions are keyed by (team, player, market). A quote that omits the team and
matches more than one player is withheld as AMBIGUOUS_PLAYER_IDENTITY.

Duplicates: identical duplicate quotes collapse to one row; conflicting duplicates (same
selection and threshold, different prices) are all withheld.

Push: whole-number thresholds use a continuity-corrected push probability and push-aware EV
(win * (decimal - 1) - loss). Half-point thresholds have push probability 0.

Distribution: CFB-only train-fitted skewed families (cfb_prop_skew: zi-gamma yards, negbin
receptions), not the symmetric PROP_SD_FRAC normal. Limits: unvalidated fit (see cfb_prop_skew), weights are the pinned model's untested starting values.
Nothing here is validated. PAPER / 0u / NON_COUNTED.
"""
from __future__ import annotations
import hashlib, json, math, sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sportsedge_cfb_model as M  # noqa: E402
import cfb_prop_skew as SK  # noqa: E402

VERSION = "cfb-prop-independent-v3-skewed"
LABEL = "INDEPENDENT_MARKET_BLIND_UNVALIDATED"
ANCHORED_LABEL = "MARKET_ANCHORED_RESEARCH"
SUPPORTED = tuple(sorted(M.PROP_SD_FRAC))


def _num(x):
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def _digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def independent_distribution(u, proj, ctx):
    """Forecast distribution from usage, team projection and opponent features only."""
    if not isinstance(u, dict) or u.get("market") not in SUPPORTED:
        return {"state": "WITHHELD", "reason": "UNSUPPORTED_STAT_MARKET"}
    share, eff = _num(u.get("share")), _num(u.get("eff"))
    if share is None or eff is None or not 0 < share <= 1 or eff <= 0:
        return {"state": "WITHHELD", "reason": "INVALID_USAGE_NUMBER"}
    try:
        mean, why = M.project_prop(dict(u, share=share, eff=eff), proj, ctx)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return {"state": "WITHHELD", "reason": "PROJECTION_INPUT_MISSING"}
    if not (isinstance(mean, float) and math.isfinite(mean) and mean > 0):
        return {"state": "WITHHELD", "reason": "NONPOSITIVE_FORECAST"}
    body = {"version": VERSION, "game_id": proj["game"]["id"], "player": u.get("player"),
            "team": u.get("team"), "market": u["market"], "mean": mean, "inputs": why, "label": LABEL}
    body.update(SK.describe(u["market"], mean))
    return dict(body, state="PROJECTED", sha256=_digest(body))


def freeze_distributions(proj, ctx):
    """All distributions for one game, built before any sportsbook input is read."""
    teams = {proj["home"], proj["away"]}
    rows, out = [], {}
    for u in ctx["usage"]:
        if not isinstance(u, dict):
            continue
        t, who, m = u.get("team"), u.get("player"), u.get("market")
        if not (isinstance(t, str) and isinstance(who, str) and who.strip() and isinstance(m, str)):
            if isinstance(t, str) and t in teams:
                out[(t, repr(who), repr(m))] = {"state": "WITHHELD", "reason": "MALFORMED_USAGE_IDENTITY"}
            continue
        if t in teams:
            rows.append(u)
    seen = {}
    for u in rows:
        k = (u.get("team"), u.get("player"), u.get("market"))
        seen[k] = seen.get(k, 0) + 1
    for u in rows:
        k = (u.get("team"), u.get("player"), u.get("market"))
        out[k] = ({"state": "WITHHELD", "reason": "DUPLICATE_USAGE_ROW"} if seen[k] > 1
                  else independent_distribution(u, proj, ctx))
    return out


def _skey(k):
    return tuple(str(x) for x in k)


def _set_digest(frozen):
    items = sorted([*_skey(k), d.get("sha256") or d.get("reason")] for k, d in frozen.items())
    return _digest(items)


def _resolve(frozen, team, player, market):
    """Return (key, reason). Team-scoped when the quote names a team."""
    if team is not None:
        k = (team, player, market)
        return (k, None) if k in frozen else (None, "NO_USAGE_ROW")
    hits = [k for k in frozen if k[1] == player and k[2] == market]
    if not hits:
        return None, "NO_USAGE_ROW"
    if len(hits) > 1:
        return None, "AMBIGUOUS_PLAYER_IDENTITY"
    return hits[0], None


def dist_threshold_probs(d, threshold):
    """(p_over, p_push, p_under) from a frozen distribution; skewed families via cfb_prop_skew."""
    if d.get("family", "normal") == "normal":
        return threshold_probs(d["mean"], d["sd"], threshold)
    return SK.threshold_probs(d, threshold)


def threshold_probs(mean, sd, threshold):
    """(p_over, p_push, p_under). Whole numbers get a continuity-corrected push band."""
    if float(threshold).is_integer():
        nd = NormalDist(mean, sd)
        lo, hi = nd.cdf(threshold - 0.5), nd.cdf(threshold + 0.5)
        return 1.0 - hi, hi - lo, lo
    p_over = M.pgt(mean, threshold, sd)
    return p_over, 0.0, 1.0 - p_over


def push_aware_ev(p_win, p_loss, american):
    return p_win * (M.dec(american) - 1.0) - p_loss


# Same pair-admission rules as the CBB ladder/main quotes (models/cbb/cbb_pricing._rung).
MAX_ABS_PRICE = 5000
OVERROUND_RANGE = (-0.005, 0.25)
# Plausible single-game CFB thresholds; anything outside is a feed/typing error, not a market.
LINE_BOUNDS = {"pass_yds": (0.5, 650.0), "rush_yds": (0.5, 400.0),
               "rec_yds": (0.5, 400.0), "receptions": (0.5, 25.0)}


def _implied(american):
    return 100.0 / (american + 100.0) if american > 0 else -american / (-american + 100.0)


def quote_reason(threshold, over_odds, under_odds, market=None):
    """Reason code if a two-sided prop quote is malformed, else None. Never reads the model."""
    if threshold is None or threshold <= 0 or (threshold * 2) % 1:
        return "LINE_OFF_HALF_POINT_GRID"
    lo, hi = LINE_BOUNDS.get(market, (0.5, 650.0))
    if not lo <= threshold <= hi:
        return "LINE_OUT_OF_MARKET_RANGE"
    for v in (over_odds, under_odds):
        if v is None or not float(v).is_integer() or abs(v) < 100:
            return "INVALID_AMERICAN_ODDS"
        if abs(v) > MAX_ABS_PRICE:
            return "IMPLAUSIBLE_PRICE_MAGNITUDE"
    over = _implied(over_odds) + _implied(under_odds) - 1.0
    if not OVERROUND_RANGE[0] <= over <= OVERROUND_RANGE[1]:
        return "NOVIG_SUM_OUT_OF_RANGE"
    return None


ADMITTED_BOOKS = frozenset({"draftkings"})


def _utc(v):
    """Parse an ISO-8601 timestamp; None unless it is a str with an explicit UTC offset."""
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        t = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None and t.utcoffset() is not None else None


_NO_CUTOFF = object()


def admission_reason(p, kickoff, cutoff=None):
    """None when a quote row is a verified DraftKings pregame quote, else the withhold reason.

    ``cutoff`` is the optional forecast decision time; a quote captured after it is withheld.
    """
    if kickoff is None:
        return "KICKOFF_UNVERIFIED"
    if cutoff is _NO_CUTOFF:
        return "DECISION_CUTOFF_INVALID"
    if isinstance(cutoff, str):  # a game-level cutoff rejection code from _decision_cutoff
        return cutoff
    book = p.get("book")
    if not isinstance(book, str) or book.strip().lower() not in ADMITTED_BOOKS:
        return "NON_DK_OR_MISSING_BOOK"
    t = _utc(p.get("captured_utc"))
    if t is None:
        return "MISSING_OR_INVALID_QUOTE_TIMESTAMP"
    if t >= kickoff:
        return "POSTKICKOFF_QUOTE"
    if cutoff is not None and t > cutoff:
        return "POSTDECISION_QUOTE"
    return None


def _decision_cutoff(game, override, kickoff=None, required=False):
    """Effective forecast decision cutoff.

    Returns None (no cutoff declared and not required), a UTC datetime, or a reason code (str)
    that withholds every quote. The kwarg override can only tighten a cutoff declared on the game
    (the earlier of the two wins), never relax it. A cutoff at or after kickoff is not pregame.
    """
    found = []
    for raw in (game.get("decision_cutoff_utc"), override):
        if raw is None:
            continue
        t = _utc(raw)
        if t is None:
            return "DECISION_CUTOFF_INVALID"
        found.append(t)
    if not found:
        return "DECISION_CUTOFF_MISSING" if required else None
    t = min(found)
    if kickoff is not None and t >= kickoff:
        return "DECISION_CUTOFF_NOT_PREKICKOFF"
    return t


def price_props_independent(proj, ctx, prop_rows, decision_cutoff_utc=None, require_decision_cutoff=False):
    frozen = freeze_distributions(proj, ctx)
    set_sha = _set_digest(frozen)
    rows, withheld, valid, tainted = [], [], [], set()
    kickoff = _utc(proj["game"].get("kickoff_utc"))
    cutoff = _decision_cutoff(proj["game"], decision_cutoff_utc, kickoff, bool(require_decision_cutoff))
    if not isinstance(prop_rows, (list, tuple)):
        prop_rows = []
        withheld.append({"team": None, "player": None, "market": None, "reason": "PROP_ROWS_NOT_A_LIST"})
    for p in prop_rows:
        if not isinstance(p, dict):
            withheld.append({"team": None, "player": None, "market": None, "reason": "MALFORMED_PROP_ROW"})
            continue
        if p.get("gameId") != proj["game"]["id"]:
            continue
        team, player, market = p.get("team"), p.get("player"), p.get("market")
        if (not isinstance(player, str) or not player.strip() or not isinstance(market, str)
                or not (team is None or isinstance(team, str))):
            withheld.append({"team": None, "player": None, "market": None, "reason": "MALFORMED_IDENTITY"})
            continue
        adm = admission_reason(p, kickoff, cutoff)
        if adm:
            withheld.append({"team": team, "player": player, "market": market, "reason": adm})
            continue
        key, why = _resolve(frozen, team, player, market)
        if key is None:
            withheld.append({"team": team, "player": player, "market": market, "reason": why})
            continue
        d = frozen[key]
        if d["state"] != "PROJECTED":
            withheld.append({"team": key[0], "player": player, "market": market, "reason": d["reason"]})
            continue
        threshold, oo, uo = _num(p.get("line")), _num(p.get("overOdds")), _num(p.get("underOdds"))
        bad = quote_reason(threshold, oo, uo, market)
        if bad:
            withheld.append({"team": key[0], "player": player, "market": market,
                             "reason": "INVALID_QUOTE", "detail": bad})
            if threshold is not None:
                tainted.add((key, threshold))
            continue
        valid.append((key, threshold, oo, uo, p["book"].strip().lower(),
                      _utc(p["captured_utc"]).astimezone(timezone.utc)))

    groups = {}
    meta = {}
    for key, threshold, oo, uo, book, cap in valid:
        groups.setdefault((key, threshold), []).append((oo, uo))
        prev = meta.get((key, threshold))
        meta[(key, threshold)] = (book, cap if prev is None else min(prev[1], cap))
    for (key, threshold), quotes in groups.items():
        if len(set(quotes)) > 1 or (key, threshold) in tainted:
            withheld.append({"team": key[0], "player": key[1], "market": key[2],
                             "line": threshold, "reason": "DUPLICATE_CONFLICTING_QUOTE"})
            continue
        oo, uo = quotes[0]
        d = frozen[key]
        p_over, p_push, p_under = dist_threshold_probs(d, threshold)
        rows.append({"gameId": proj["game"]["id"], "team": key[0], "player": key[1], "market": key[2],
                     "line": threshold, "over_odds": oo, "under_odds": uo,
                     "book": meta[(key, threshold)][0], "captured_utc": meta[(key, threshold)][1].isoformat(),
                     "dist_sha256": d["sha256"], "mean": d["mean"], "sd": d["sd"],
                     "family": d["family"], "dist_flags": d["flags"],
                     "p_over": p_over, "p_push": p_push, "p_under": p_under,
                     "ev_over": push_aware_ev(p_over, p_under, oo),
                     "ev_under": push_aware_ev(p_under, p_over, uo),
                     "duplicates_collapsed": len(quotes) - 1,
                     "market_novig_over": M.novig(oo, uo)[0],
                     "label": LABEL, "state": "PAPER_0U_NON_COUNTED",
                     "approved_stake_u": 0, "official_counted": 0})
    return {"version": VERSION, "label": LABEL, "distribution_set_sha256": set_sha,
            "distributions": [frozen[k] for k in sorted(frozen, key=_skey)],
            "rows": rows, "withheld": withheld}


def price_props_for_decision(proj, ctx, prop_rows, decision_cutoff_utc=None):
    """Runner / chronological-evaluation entry point: the decision cutoff is always required.

    No opt-out: a missing cutoff withholds every quote (DECISION_CUTOFF_MISSING). cfb_run_it and
    any replay must call this, passing the forecast freeze time, not price_props_independent.
    """
    return price_props_independent(proj, ctx, prop_rows, decision_cutoff_utc=decision_cutoff_utc,
                                   require_decision_cutoff=True)


# ---- quote-anchored helpers: diagnostics only, not reachable from the pricing path ----
def market_implied_mean(market, threshold, over_odds, under_odds):
    """Mean implied by one two-sided quote (same construction as the pinned model)."""
    sd_f = M.PROP_SD_FRAC.get(market, 0.45)
    no, _ = M.novig(over_odds, under_odds)
    sd_q = max(1.0, sd_f * float(threshold))
    return float(threshold) + sd_q * M.N.inv_cdf(min(max(no, 1e-4), 1 - 1e-4))


def hybrid_mean(independent_mean, implied_mean, w_model=None):
    w = M.PROP_MODEL_W if w_model is None else w_model
    return w * independent_mean + (1 - w) * implied_mean
