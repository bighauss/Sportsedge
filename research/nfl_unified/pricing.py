"""NFL settler for `sportsedge.sim.price_board` and same-game pricing helpers. PAPER / 0u."""
from __future__ import annotations

import numpy as np

from sportsedge.sim import price_board as PB
from sportsedge.sim.draws import NoModel


def settle(draws, market, period, line, player, others):
    """The board's own settlement, plus sacks: half sacks count 0.5, so the draws hold them doubled."""
    base = market[:-9] if market.endswith("_at_least") else market
    if base != "sacks":
        return PB._settle(draws, market, period, line, player, others)
    if player is None or period != "FG":
        raise NoModel("NO_MODEL:PLAYER_NOT_RESOLVED" if player is None else "NO_MODEL:PERIOD")
    x = draws.col(player, "HALF_SACKS")
    out = draws.col(player, "PLAYED") == 0 if draws.has(player, "PLAYED") else np.zeros(draws.n, bool)
    over, under, push = x > 2 * line, x < 2 * line, x == 2 * line
    if market != base:
        over, under, push = x >= 2 * line, x < 2 * line, np.zeros(draws.n, bool)
    return ((over & ~out).astype(float), push | out), ((under & ~out).astype(float), push | out)


SETTLERS = {"NFL": settle}


def board(draws_by_event, rows, **kw):
    return PB.price_board(draws_by_event, rows, settlers=SETTLERS, **kw)
