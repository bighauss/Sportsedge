"""Same-game combinations from joint draws, and the bridge to the existing scenario gates. PAPER / 0u.

`price_combo` never multiplies leg probabilities. Each leg ends every draw as win, loss, push or
void, and the push/void rule is an explicit argument because the book's rule changes the price:
  LOSE    a push or void loses the ticket;
  REFUND  any push or void with no losing leg returns the stake;
  REPRICE the pushed or void leg drops out and the ticket is re-priced on the legs left. The new
          price is the book's; pass it in `repriced`, otherwise EV is withheld and only the bounds
          (stake back .. full price) are given.
A leg voids in a draw where the player's PLAYED column is 0, or in every draw via `void_legs`.

`to_batch` turns the same draws into allmarkets_research.SimulationBatch so price_market and
price_sgp keep applying their receipt, freshness and tail gates unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math

import numpy as np

from models.common.alt_line_pricing import decimal
from sportsedge.markets import allmarkets_research as AMR

from .draws import STATUS, TEAMS, Leg, NoModel, fair_american

RULES = ("LOSE", "REFUND", "REPRICE")
WIN, LOSS, OUT = 1, -1, 0


def leg_results(draws, leg):
    """+1 / 0 / -1 per draw, with a player who did not play in that draw counted as 0 (void)."""
    g = draws.grade(leg)
    if leg.subject is not None and leg.subject not in TEAMS and draws.has(leg.subject, "PLAYED"):
        g = np.where(draws.col(leg.subject, "PLAYED") > 0, g, OUT)
    return g


def price_combo(draws, legs, *, rule, price=None, repriced=None, void_legs=()):
    """legs: Leg sequence. price: American odds for the full ticket. repriced: {tuple of the leg
    indexes still standing: American odds}. void_legs: indexes known void before the simulation."""
    legs = tuple(legs)
    if rule not in RULES:
        raise ValueError("PUSH_RULE_REQUIRED")
    if len(legs) < 2 or len(set(legs)) != len(legs) or not set(void_legs) <= set(range(len(legs))):
        raise ValueError("INVALID_LEGS")
    g = np.stack([leg_results(draws, x) for x in legs])
    g[list(void_legs)] = OUT
    dead = (g == LOSS).any(axis=0)
    out = g == OUT
    full = ~dead & ~out.any(axis=0)
    reduced = ~dead & out.any(axis=0)
    p_full, p_reduced = float(full.mean()), float(reduced.mean())
    standing = {}
    for col in np.unique(out[:, reduced], axis=1).T if reduced.any() else ():
        left = tuple(int(i) for i in np.flatnonzero(~col))
        standing[left] = float((reduced & (out == col[:, None]).all(axis=0)).mean())
    res = {"status": STATUS, "stake_u": 0, "n": draws.n, "rule": rule, "p_all_win": p_full,
           "p_reduced_win": p_reduced, "p_loss": 1 - p_full - p_reduced, "reduced_tickets": standing,
           "p_independent": float(np.prod((g > 0).mean(axis=1))), "mc_se": math.sqrt(p_full * (1 - p_full) / draws.n),
           "fair_american": fair_american(p_full) if p_reduced == 0 or rule == "LOSE" else None,
           "ev": None, "ev_bounds": None, "ev_mc_se": None, "reason": None, "draws_sha256": draws.digest()}
    if price is None:
        res["reason"] = "NO_PRICE"
        return res
    dec = decimal(price)
    pay = np.where(full, dec, 0.0)
    if rule == "REFUND":
        pay = np.where(reduced, 1.0, pay)
    elif rule == "REPRICE" and standing:
        res["ev_bounds"] = (p_full * dec + p_reduced - 1, (p_full + p_reduced) * dec - 1)
        # No legs standing: nothing is left to win or lose, so the stake comes back.
        known = {(): 1.0, **{tuple(sorted(k)): decimal(v) for k, v in (repriced or {}).items()}}
        if any(k not in known for k in standing):
            res["reason"] = "REPRICED_ODDS_UNKNOWN"
            return res
        for left, d in known.items():
            if left in standing:
                match = np.array([i not in left for i in range(len(legs))])
                pay = np.where(reduced & (out == match[:, None]).all(axis=0), d, pay)
    res["ev"] = float(pay.mean() - 1)
    res["ev_mc_se"] = float(pay.std() / math.sqrt(draws.n))
    return res


# -- SimulationBatch bridge -------------------------------------------------------------------------
_QUARTERS = (("Q1", "1Q"), ("Q2", "2Q"), ("Q3", "3Q"), ("Q4", "4Q"))


def _team(draws, period):
    return np.stack([draws.col(t, "POINTS", period) for t in TEAMS])


def _period_columns(draws):
    """Ordered {allmarkets period key: (home, away) array}, regulation total, full-game total."""
    fg = _team(draws, "FG")
    if draws.sport in ("NFL", "CFB"):
        parts = {k: _team(draws, p) for k, p in _QUARTERS}
        reg = sum(parts.values())
    elif draws.sport == "CBB":
        reg, h1 = _team(draws, "REG"), _team(draws, "1H")
        parts = {"H1": h1, "H2": reg - h1}
    elif draws.sport == "MLB":
        # allmarkets reads FG, F5 and 1IN only, so innings 2-5 and 6-9 may be lumped into one slot each.
        reg, f5, one = _team(draws, "REG"), _team(draws, "F5"), _team(draws, "1IN")
        zero = np.zeros_like(reg)
        parts = {"I1": one, "I2": f5 - one, **{f"I{i}": zero for i in (3, 4, 5)}, "I6": reg - f5,
                 **{f"I{i}": zero for i in (7, 8, 9)}}
    else:
        raise NoModel("NO_MODEL:SPORT_NOT_IN_ALLMARKETS")
    extra = fg - reg
    if any((v < 0).any() for v in parts.values()) or (extra < 0).any():
        raise ValueError("PERIODS_DO_NOT_RECONCILE")
    if (extra.any(axis=0) & (reg[0] != reg[1])).any():
        raise ValueError("OVERTIME_WITHOUT_REGULATION_TIE")
    return parts, reg, extra


def to_batch(draws, *, model_sha256, generated_at_utc, home_id="HOME", away_id="AWAY"):
    """(SimulationBatch, notes). Yardage below zero is stored as 0 because Outcome refuses negatives;
    that cannot change a result at any line of 0.5 or more, and the columns touched are listed."""
    parts, reg, extra = _period_columns(draws)
    tie = reg[0] == reg[1]
    ot = "EXTRA" if draws.sport == "MLB" else "OT"
    keys = list(parts)
    table = np.stack([parts[k] for k in keys]).tolist()          # [period][team][draw]
    extra = extra.tolist()
    fg_cols, per_cols, clamped = {}, {}, []
    for who, stat, period in draws.keys():
        if who in TEAMS or (period != "FG" and period not in AMR.PERIODS):
            continue
        v = draws.col(who, stat, period)
        if (v < 0).any():
            clamped.append((who, stat, period))
            v = np.maximum(v, 0)
        (fg_cols if period == "FG" else per_cols.setdefault(period, {})).setdefault(who, {})[stat] = v.tolist()
    outcomes = []
    for i in range(draws.n):
        periods = {k: (table[j][0][i], table[j][1][i]) for j, k in enumerate(keys)}
        if tie[i]:
            periods[ot] = (extra[0][i], extra[1][i])
        outcomes.append(AMR.Outcome(
            periods=periods, player_stats={p: {s: c[i] for s, c in st.items()} for p, st in fg_cols.items()},
            player_period_stats={per: {p: {s: c[i] for s, c in st.items()} for p, st in ps.items()}
                                 for per, ps in per_cols.items()}))
    asof = datetime.fromisoformat(draws.asof_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    roster = frozenset(k[0] for k in draws.keys() if k[0] not in TEAMS)
    batch = AMR.SimulationBatch(
        sport=draws.sport, event_id=draws.event_id, home_id=home_id, away_id=away_id, roster_ids=roster,
        model_sha256=model_sha256, feature_sha256="sha256:" + draws.inputs_sha256, asof_utc=asof,
        generated_at_utc=generated_at_utc, outcomes=tuple(outcomes),
        scenario_spec_sha256="sha256:" + draws.digest(), scenario_generator_version="SPORTSEDGE_JOINT_DRAWS_V1")
    return batch, {"clamped_negative_columns": clamped,
                   "touchdown_markets": "BLOCKED: draws carry no scoring order, so FULL_EVENT_SEQUENCE_MISSING"}


def to_market(draws, leg, *, home_id="HOME", away_id="AWAY"):
    """The allmarkets Market for a Leg, or NoModel when that module has no such market."""
    kw = dict(sport=draws.sport, event_id=draws.event_id, period=leg.period, settlement="INCLUDES_OT")
    team = {"HOME": home_id, "AWAY": away_id}
    line = "" if leg.line is None else str(leg.line)
    if leg.kind in ("ML", "SPREAD", "TOTAL") and leg.stat == "POINTS":
        return AMR.Market(kind=leg.kind, selection=leg.side, line=line, **kw)
    if leg.subject in TEAMS and leg.stat == "POINTS" and leg.kind in ("TEAM_TOTAL", "OU"):
        return AMR.Market(kind="TEAM_TOTAL", selection=leg.side, line=line, team_id=team[leg.subject], **kw)
    if leg.kind == "OU" and leg.stat in AMR.STAT_NAMES[draws.sport]:
        return AMR.Market(kind="PLAYER_PROP", selection=leg.side, line=line, player_id=leg.subject, stat=leg.stat, **kw)
    raise NoModel("NO_MODEL:LEG_NOT_IN_ALLMARKETS")


__all__ = ["Leg", "RULES", "leg_results", "price_combo", "to_batch", "to_market"]
