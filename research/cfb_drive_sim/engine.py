"""One call from pregame inputs to the repo's JointDraws, players included. PAPER / 0u challenger."""
from __future__ import annotations

import hashlib
import json

import numpy as np

from . import drive_sim as D, players as P


def run_game(tables, team_params, league, game, sides, *, event_id, n, seed, asof_utc, tuned=None):
    """game: s_home, s_away, spp_home, spp_away, neutral, season (see build.game_inputs).
    sides: for each of HOME, AWAY either None (no player model: the board shows NO_MODEL) or
    {"rate": expected pass rate / yards per attempt / per carry / completion rate, "shares": Usage.shares frame,
    "qb": the named starter's id}. Same inputs and seed give the same digest."""
    blob = {"game": {k: (float(v) if not isinstance(v, bool) else v) for k, v in sorted(game.items())},
            "sides": [None if s is None else {"rate": {k: float(s["rate"][k]) for k in ("e_prate", "e_ypa", "e_ypc", "e_cp")},
                                              "shares": s["shares"].to_csv(), "qb": str(s["qb"])} for s in sides],
            "tuned": dict(P.TUNED, **(tuned or {})), "sim": {k: tables[k] for k in D.TUNED}}
    sha = hashlib.sha256(json.dumps(blob, sort_keys=True).encode()).hexdigest()
    res = D.simulate(tables, [game], n, seed)
    j = D.to_joint(res, 0, event_id=event_id, seed=seed, asof_utc=asof_utc, inputs_sha256=sha)
    one = {k: v[0] for k, v in res.items()}
    rng = np.random.default_rng([seed, 1])
    for t, (team, s) in enumerate(zip(("HOME", "AWAY"), sides)):
        if s is not None:
            o = P.split_team(rng, team_params, league, one, t, s["rate"], s["shares"], s["qb"], tuned)
            P.add_to_joint(j, team, s["shares"].index, o, one, t)
    return j
