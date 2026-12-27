"""Score simulated prop probabilities against DraftKings' last pre-game two-sided quotes. PAPER / 0u.

    python -m research.mlb_pa_sim.dk_check --sim sim_2026.pkl --quotes PRIVATE.pkl --events PRIVATE.pkl \
        --data DIR --rows PRIVATE_out.csv.gz

The quote files are private and never committed; only aggregates leave this script. Quotes: one row per
event / player / market / line with American prices pa (over), pb (under), no-vig p_dk and result y.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import score_binary
from .score import over

MARKETS = {"batter_hits": "HITS", "batter_total_bases": "TOTAL_BASES", "pitcher_strikeouts": "PITCHER_K"}


def decimal(a):
    return 1 + (a / 100 if a > 0 else 100 / -a)


def join(quotes, events, sim_file, games):
    """Attach the simulated P(over) to each quote; quotes with no simulated starter are counted, not guessed."""
    ids, starters, sim = sim_file
    start = {g: pd.Timestamp(t) for g, t in zip(games.game_pk, games.game_datetime)}
    where = {}
    for i, ((pk, lineup), sp) in enumerate(zip(ids, starters)):
        for s in (0, 1):
            for b in range(9):
                where.setdefault(("bat", int(lineup[s][b])), []).append((pk, i, s, b))
            where.setdefault(("pit", int(sp[s])), []).append((pk, i, s, None))
    first = events.groupby("event_id").commence_time.first()
    out, missed = [], 0
    for q in quotes.itertuples(index=False):
        stat = MARKETS[q.market]
        t = pd.Timestamp(first[int(q.gid)])
        hit = [w for w in where.get(("pit" if stat == "PITCHER_K" else "bat", int(str(q.player).split(":")[1])), [])
               if abs((start[w[0]] - t).total_seconds()) <= 5400]
        if len(hit) != 1 or q.y not in (0, 1) or float(q.line) % 1 == 0:
            missed += 1
            continue
        pk, i, s, b = hit[0]
        pmf = sim[stat][i, s] if b is None else sim[stat][i, s, b]
        out.append({"game": pk, "market": stat, "player": q.player, "line": float(q.line), "p": float(over(pmf, q.line)),
                    "won": bool(q.y), "p_dk": float(q.p_dk), "over_dec": decimal(q.pa), "under_dec": decimal(q.pb),
                    "mins": q.mins})
    return out, missed


def sides(rows):
    """Flat-stake rows: the side with the higher model EV, if positive."""
    out = []
    for r in rows:
        a, b = r["p"] * r["over_dec"], (1 - r["p"]) * r["under_dec"]
        if max(a, b) > 1:
            o = a >= b
            out.append({"game": r["game"], "p": r["p"] if o else 1 - r["p"], "won": r["won"] == o,
                        "dec": r["over_dec"] if o else r["under_dec"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("sim", "quotes", "events", "data", "rows"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    if "PRIVATE" not in a.rows:
        raise SystemExit("PRIVATE_FILENAME_REQUIRED")
    games = pd.read_parquet(os.path.join(a.data, "derived", "games_2026.parquet"))
    rows, missed = join(pd.read_pickle(a.quotes), pd.read_pickle(a.events), pickle.load(open(a.sim, "rb")), games)
    pd.DataFrame(rows).to_csv(a.rows, index=False)
    res = {"unmatched_quotes": missed}
    for m in ("HITS", "TOTAL_BASES", "PITCHER_K"):
        r = [x for x in rows if x["market"] == m]
        s = score_binary(r, block="game")
        bets = score_binary(sides(r), block="game") if r else {}
        res[m] = {"n": s["n"], "games": len({x["game"] for x in r}), "mean_model": float(np.mean([x["p"] for x in r])),
                  "over_rate": float(np.mean([x["won"] for x in r])), "vs_dk": s.get("vs_dk"),
                  "flat_stake": bets.get("flat_stake")}
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
