"""Portfolio exposure and drawdown from joint draws. PAPER / 0u: every unit here is hypothetical.

Positions on one event share that event's draws, so their correlation is whatever the simulation
produced. Different events are treated as independent: their draws are paired in a freshly shuffled
order, so two engines that happened to use one seed cannot look correlated. Positions that share a
theme across events (same weather, same player in two markets, a futures leg) have no measured
correlation; `theme_worst` shows the tail if they all go wrong together.

Caps are RISK_POLICY.md's and only raise flags. Nothing here can approve a stake.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .draws import STATUS
from .price_board import event_key, profit_draws
from .toolkit import drawdown

CAPS = {"day": 5.0, "event": 2.0, "theme": 3.0}      # RISK_POLICY.md, "Maximum total ..."


@dataclass(frozen=True)
class Position:
    event: str
    group: str                       # exposure group (models/common/guard.py)
    label: str
    units: float
    profit: np.ndarray = field(repr=False)          # per draw, for `units` staked
    theme: str | None = None
    ev_if_market_right: float | None = None


def position(draws, row, side, *, units=1.0, theme=None, **kw):
    """A hypothetical position on one side of a board row, through every pricing gate."""
    if isinstance(units, bool) or not units > 0 or not np.isfinite(units):
        raise ValueError("UNITS_INVALID")
    s, group, profit = profit_draws(draws, row, side, **kw)
    label = "|".join(str(row.get(k) or "") for k in ("market", "period", "player", "line")) + "|" + side
    return Position(event_key(row), group, label, float(units), units * profit, theme,
                    None if s["ev_official"] is None else units * s["ev_official"])


def combo_position(draws, legs, price, *, event, rule, units=1.0, theme=None):
    """A same-game combination held at the full-ticket price. rule LOSE or REFUND (a re-priced ticket
    has no single price to hold)."""
    from models.common.alt_line_pricing import decimal
    from .combo import LOSS, OUT, leg_results
    if rule not in ("LOSE", "REFUND"):
        raise ValueError("PUSH_RULE_REQUIRED")
    g = np.stack([leg_results(draws, x) for x in legs])
    dead, out = (g == LOSS).any(axis=0), (g == OUT).any(axis=0)
    pay = np.where(dead, 0.0, np.where(out, 1.0 if rule == "REFUND" else 0.0, decimal(price)))
    return Position(event, f"{event}:sgp", "SGP|" + "+".join(str(x) for x in legs), float(units), units * (pay - 1), theme)


def _tail(p, level):
    cut = np.sort(p)[:max(1, int(np.ceil(level * len(p))))]
    return float(cut[-1]), float(cut.mean())


def _slate(positions, n, rng, together=()):
    """n simulated slate results per position. Events in `together` are paired worst with worst."""
    out = np.empty((len(positions), n))
    events = {}
    for i, p in enumerate(positions):
        events.setdefault(p.event, []).append(i)
    rank = np.sort(rng.random(n))
    for ev, idx in events.items():
        m = np.stack([positions[i].profit for i in idx])
        if ev in together:
            m = m[:, np.argsort(m.sum(axis=0), kind="stable")]
            pick = (rank * m.shape[1]).astype(int)
        else:
            pick = rng.integers(0, m.shape[1], n)
        out[idx] = m[:, pick]
    return out


def portfolio(positions, *, n=50_000, seed=7, level=.05):
    """Exposure, correlation-aware spread and tail of one day's hypothetical positions."""
    positions = list(positions)
    if not positions:
        return {"status": STATUS, "approved_stake_u": 0, "positions": 0, "state": "NO_POSITIONS"}
    for ev in {p.event for p in positions}:
        if len({len(p.profit) for p in positions if p.event == ev}) != 1:
            raise ValueError("DRAWS_NOT_ALIGNED_WITHIN_EVENT:" + ev)
    rng = np.random.default_rng(seed)
    x = _slate(positions, n, rng)
    total = x.sum(axis=0)
    var_ind = float(sum(p.profit.var() for p in positions))
    expo = {k: {} for k in ("event", "theme", "group")}
    for p in positions:
        for k, name in (("event", p.event), ("theme", p.theme), ("group", p.group)):
            if name:
                expo[k][name] = expo[k].get(name, 0.0) + p.units
    staked = sum(p.units for p in positions)
    flags = [f"DAY_CAP:{staked:g}>{CAPS['day']:g}"] if staked > CAPS["day"] else []
    flags += [f"{k.upper()}_CAP:{name}:{u:g}>{CAPS[k]:g}" for k in ("event", "theme") for name, u in sorted(expo[k].items()) if u > CAPS[k]]
    cov = {}
    centred = total - total.mean()
    for p, row in zip(positions, x):
        cov[p.group] = cov.get(p.group, 0.0) + float((row * centred).mean())
    var = float(total.var())
    q, es = _tail(total, level)
    out = {"status": STATUS, "approved_stake_u": 0, "official_counted": 0, "positions": len(positions),
           "hypothetical_units": staked, "exposure": expo, "cap_flags": flags,
           "expected_model": float(sum(p.profit.mean() for p in positions)),
           "expected_if_market_right": None if any(p.ev_if_market_right is None for p in positions) else
           float(sum(p.ev_if_market_right for p in positions)),
           "sd": var ** .5, "sd_if_independent": var_ind ** .5, "independent_bet_equivalent":
           len(positions) * var_ind / var if var > 0 else None, "p_loss": float((total < 0).mean()),
           "value_at_risk": -q, "expected_shortfall": -es, "level": level, "worst_case": -staked,
           "variance_share": {g: c / var for g, c in sorted(cov.items())} if var > 0 else {}, "theme_worst": {}}
    for theme in expo["theme"]:
        evs = {p.event for p in positions if p.theme == theme}
        if len(evs) > 1:
            t = _slate(positions, n, np.random.default_rng(seed), evs).sum(axis=0)
            tq, tes = _tail(t, level)
            out["theme_worst"][theme] = {"events": len(evs), "value_at_risk": -tq, "expected_shortfall": -tes}
    return out


def drawdown_paths(days, *, seasons=2000, seed=7):
    """Distribution of the largest drawdown over a run of slates. days: list of position lists, in
    order. Losses are read at the end of each day, not bet by bet."""
    if not days or not all(days):
        raise ValueError("EMPTY_DAY")
    rng = np.random.default_rng(seed)
    path = np.stack([_slate(d, seasons, rng).sum(axis=0) for d in days])
    eq = np.vstack([np.zeros(seasons), np.cumsum(path, axis=0)])
    dd = (np.maximum.accumulate(eq, axis=0) - eq).max(axis=0)
    return {"status": STATUS, "approved_stake_u": 0, "days": len(days), "median": float(np.median(dd)),
            "p95": float(np.quantile(dd, .95)), "p_final_loss": float((eq[-1] < 0).mean()),
            "example": drawdown(path[:, 0])}
