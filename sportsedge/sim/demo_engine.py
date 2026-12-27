"""Made-up draws in every sport's column shape, to test the board runner. NOT A FORECAST.

The numbers come from the seed and the event name alone; they know nothing about any team.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from .draws import SPORTS, JointDraws
from .engines import Engine

QUARTER = {"NFL": 5.6, "CFB": 6.8}
PLAYER = {
    "FOOTBALL": {"PASS_YDS": 60, "PASS_ATT": 8, "COMPLETIONS": 5, "PASS_TDS": 1, "INTERCEPTIONS": 1, "RUSH_YDS": 40,
                 "RUSH_ATT": 10, "REC_YDS": 40, "RECEPTIONS": 4, "TARGETS": 6, "RUSH_TDS": 1, "REC_TDS": 1, "SACKS": 1,
                 "FG_MADE": 2, "XP_MADE": 2, "KICKING_POINTS": 8},
    "CBB": {"POINTS": 13, "REBOUNDS": 5, "ASSISTS": 3, "3PM": 2, "STEALS": 1, "BLOCKS": 1, "TURNOVERS": 2},
    "MLB": {"PITCHER_K": 5, "PITCHER_OUTS": 16, "PITCHER_HITS": 5, "PITCHER_ER": 2, "PITCHER_BB": 2, "HITS": 1,
            "TOTAL_BASES": 1, "HOME_RUNS": 0.2, "RBI": 0.6, "RUNS": 0.6, "STOLEN_BASES": 0.1},
}


def simulate(event, *, n, seed, inputs=None):
    sport = event["sport"]
    what = {k: event.get(k) for k in ("sport", "event_id", "home", "away", "start_utc", "players")}
    sha = hashlib.sha256(json.dumps(["SYNTHETIC", what], sort_keys=True).encode()).hexdigest()
    rng = np.random.default_rng([seed, int(sha[:12], 16)])
    d = JointDraws(sport=sport, event_id=event["event_id"], n=n, seed=seed, model_version="SYNTHETIC_DEMO_1",
                   asof_utc=event["now_utc"], inputs_sha256=sha)
    if sport == "PGA":
        return _golf(d, event, rng)
    parts = {"NFL": 4, "CFB": 4, "CBB": 2, "MLB": 9}[sport]
    mean = {"CBB": 36, "MLB": .5}.get(sport) or QUARTER[sport]
    s = rng.poisson(mean, (2, parts, n))
    reg = s.sum(axis=1)
    extra = np.zeros((2, n), dtype=int)
    tied = reg[0] == reg[1]
    extra[(rng.random(n) < .5).astype(int), np.arange(n)] = np.where(tied, 3 if sport != "MLB" else 1, 0)
    for i, team in enumerate(("HOME", "AWAY")):
        d.add(team, "POINTS", reg[i] + extra[i]).add(team, "POINTS", reg[i], "REG")
        if parts == 4:
            for q in range(4):
                d.add(team, "POINTS", s[i, q], f"{q + 1}Q")
        if sport == "MLB":
            d.add(team, "POINTS", s[i, :5].sum(axis=0), "F5").add(team, "POINTS", s[i, 0], "1IN")
        else:
            half = s[i, :parts // 2].sum(axis=0)
            d.add(team, "POINTS", half, "1H").add(team, "POINTS", reg[i] + extra[i] - half, "2H")
    for p in event["players"]:
        for stat, mu in PLAYER["FOOTBALL" if parts == 4 else sport].items():
            d.add(p, stat, rng.poisson(mu, n))
    return d


def _golf(d, event, rng):
    field = [*event["players"], *(f"filler {i}" for i in range(max(0, 12 - len(event["players"]))))]
    rounds = rng.normal(71, 2.8, (len(field), 4, d.n)).round().astype(int)
    # ties for first are broken by a coin: FINISH 1 is the playoff winner, the losers are joint second
    total = rounds.sum(axis=1)
    rank = (total[None] < total[:, None]).sum(axis=1) + 1
    coin = np.where(total == total.min(axis=0), rng.random(total.shape), -1).argmax(axis=0)
    lead = (rank == 1) & (np.arange(len(field))[:, None] != coin)
    rank = np.where(lead, 2, rank)
    one = np.ones(d.n, dtype=int)
    for i, p in enumerate(field):
        d.add(p, "FINISH", rank[i]).add(p, "STROKES", total[i]).add(p, "ROUNDS", 4 * one).add(p, "MADE_CUT", one)
        for r in range(4):
            d.add(p, "STROKES", rounds[i, r], f"R{r + 1}")
    return d


ENGINE = Engine("demo", SPORTS, simulate, resolve_player=lambda row: row.get("player") or None, synthetic=True)
