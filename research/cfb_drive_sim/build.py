"""Build inputs, fit the tables and run a scored period from local files. PAPER / 0u, never the network.

python3 -m research.cfb_drive_sim.build fit DATA OUT          # tables from 2018-2024, constants in TUNED
python3 -m research.cfb_drive_sim.build holdout DATA OUT LINES  # 2025-2026, once (PREREG.md)
Add RECRUITS (folder of cfb_recruits files) as a last argument to run v2 (PREREG_v2.md) instead.
DATA holds the SportsDataverse files listed in SOURCES.json.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pickle
import sys

import numpy as np
import pandas as pd

from . import data, drive_sim as D, evaluate_sim as E, pregame
from .ratings import walk_forward

FIRST, LAST_FIT, SEED, DRAWS = 2018, 2024, 20261226, 4000


def conversions(root, seasons):
    """Points of every touchdown drive with the margin before it (6/7/8 after the try)."""
    cols = ["drive_id", "drive_result", "drive_start_period", "drive_start_offense_score", "drive_start_defense_score",
            "drive_end_offense_score"]
    p = pd.concat([pd.read_parquet(f"{root}/pbp_{y}.parquet", columns=cols).drop_duplicates("drive_id") for y in seasons])
    p = p[(p.drive_result == "TD") & (p.drive_start_period < 5)]
    return pd.DataFrame({"pts": p.drive_end_offense_score - p.drive_start_offense_score,
                         "diff": p.drive_start_offense_score - p.drive_start_defense_score, "q4": p.drive_start_period == 4})


def tables(root, last):
    seasons = range(2016, last + 1)
    g = data.load_games(root, seasons)
    d = data.load_drives(root, seasons, g)
    return g, d, data.load_team_games(root, seasons, g, d)


def recruits(folder):
    return pd.concat([pd.read_parquet(f) for f in sorted(Path(folder).glob("cfb_recruits_*.parquet"))])


def pregame_rows(tg, last, comb=None, *, fit_to=LAST_FIT, signed=None):
    """signed: recruit table for v2, None for v1."""
    feat, targets = pregame.features(tg, range(FIRST, last + 1)), pregame.TARGETS
    if signed is not None:
        feat = feat.join(pregame.talent_columns(tg, pregame.talent_scores(signed, range(FIRST, last + 1))))
        targets = pregame.TARGETS_V2
    comb = comb or pregame.fit_combiner(tg, feat, range(FIRST, fit_to + 1), targets)
    p, h = walk_forward(tg, ("pts",), range(FIRST, last + 1), **pregame.MEMORY["A"])
    out = tg.assign(**pregame.apply_combiner(comb, feat).add_prefix("x_"), b0=pregame.screen_baseline(tg, range(FIRST, last + 1)),
                    b1=p[:, 0] + h[:, 0] * feat.H)
    return out, comb


def fit_tables(g, d, t, td, last=LAST_FIT):
    d = d[d.season.between(FIRST, last)].merge(t[["game_id", "home", "x_s", "x_spp"]].rename(columns={"x_s": "s", "x_spp": "spp"}),
                                               on=["game_id", "home"], how="left")
    d["nt"] = g.set_index("game_id").neutral_site.reindex(d.game_id).to_numpy()
    return D.fit(d, td, ref_season=last)


def game_table(g, t, seasons):
    a = t[t.season.isin(list(seasons)) & t.fbs].pivot(index="game_id", columns="home", values=["x_s", "x_spp", "x_pts", "b0", "b1"])
    a.columns = [f"{c}_{'h' if h else 'a'}" for c, h in a.columns]
    return g.set_index("game_id").loc[a.index].join(a).dropna(subset=list(a.columns)).reset_index()


def game_inputs(G):
    return [dict(s_home=r.x_s_h, s_away=r.x_s_a, spp_home=r.x_spp_h, spp_away=r.x_spp_a, neutral=bool(r.neutral_site),
                 season=int(r.season)) for r in G.itertuples()]


def simulate_all(p, G, n, seed, chunk=25, keep=("pts",)):
    L, out = game_inputs(G), []
    for i in range(0, len(L), chunk):
        r = D.simulate(p, L[i:i + chunk], n, seed + i)
        out.append({k: r[k].astype(np.int16) for k in keep})
    return {k: np.concatenate([x[k] for x in out]) for k in keep}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv):
    cmd, root, out = argv[0], argv[1], Path(argv[2])
    extra = argv[3:] if cmd == "fit" else argv[4:]
    signed, v = (recruits(extra[0]), "v2") if extra else (None, "v1")
    name = out / f"cfb_drive_sim_{v}_tables.pkl"
    if cmd == "fit":
        g, d, tg = tables(root, LAST_FIT)
        t, comb = pregame_rows(tg, LAST_FIT, signed=signed)
        p = fit_tables(g, d, t, conversions(root, range(2016, LAST_FIT + 1)))
        name.write_bytes(pickle.dumps({"tables": p, "combiner": comb}))
        print(sha(name), p["n_drives"])
        return
    saved = pickle.loads(name.read_bytes())
    base = json.loads((Path(__file__).parent / "baseline_params.json").read_text())
    g, d, tg = tables(root, 2026)
    t, _ = pregame_rows(tg, 2026, saved["combiner"], signed=signed)
    G = game_table(g, t, (2025, 2026)).merge(E.dk_games(pd.read_parquet(argv[3])).reset_index(), on="game_id", how="left")
    res = simulate_all(saved["tables"], G, DRAWS, SEED)
    r, tl = E.rows(G, res, base["sd"]), E.tails(G, res)
    tag = "" if v == "v1" else "_v2"
    r.to_csv(out / f"PRIVATE_dk_holdout_rows{tag}.csv.gz", index=False)
    reg = r.season_type == "regular"
    rep = {"version": f"cfb_drive_sim_{v}", "tables_sha256": sha(name), "draws": DRAWS, "seed": SEED,
           "regular_2025_2026": E.summary(r[reg], tl, base["share"]), "regular_2025": E.summary(r[reg & (r.season == 2025)], tl, base["share"]),
           "regular_2026": E.summary(r[reg & (r.season == 2026)], tl, base["share"])}
    (out / f"holdout_report{tag}.json").write_text(json.dumps(rep, separators=(",", ":"), default=float))


if __name__ == "__main__":
    main(sys.argv[1:])
