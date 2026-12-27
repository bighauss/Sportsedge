"""Score player projections on finished games against a trailing mean. PAPER / 0u.

python3 -m research.cfb_drive_sim.evaluate_players DATA OUT      # 2025-2026 once (PREREG_players.md)
Rows are players with a recent role on the team. Yardage and volume are scored where the player has a box
row (a book voids a player who does not play); touchdown odds are scored twice, on those players and on
everyone listed. The starting quarterback is the one a named-starter input would give: the team's leading
passer of that game. Both the model and the trailing mean are told that identity.
"""
from __future__ import annotations

import json
from pathlib import Path
import pickle
import sys

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import score_binary, score_numeric

from . import build as B, players as P

KEEP = ("pts", "plays", "yds", "otd", "dtd", "to", "first_td")
QB_STATS = ("pa", "cmp", "pyds", "ptd", "pint")
SKILL = ("ra", "ryds", "rec", "reyds")
FLOOR = {"ra": 3, "ryds": 20, "rec": 1.5, "reyds": 20}     # the trailing mean a scored skill row must reach
LAST_FIT = 2024


def first_td_players(root, seasons):
    """game_id -> player id of the first touchdown in the play-by-play, where it names one."""
    out = []
    for y in seasons:
        p = pd.read_parquet(f"{root}/pbp_{y}.parquet", columns=["game_id", "game_play_number", "td_play", "touchdown_player_id"])
        p = p[p.td_play == 1].sort_values(["game_id", "game_play_number"]).drop_duplicates("game_id")
        out.append(p.set_index("game_id").touchdown_player_id)
    return pd.concat(out)


def trailing(g, day, season):
    g = g[(g.day < day - .4) & (g.pid > 0)]
    now, old = (g[g.season == s].groupby("pid")[list(P.BOX)].mean() for s in (season, season - 1))
    return pd.concat([now, old[~old.index.isin(now.index)]])


def project(G, res, box, rates, tp, lg, *, seed, first=None, tuned=None):
    use, rng = P.Usage(box, tuned), np.random.default_rng(seed)
    X, by = rates.set_index(["game_id", "home"]).sort_index(), dict(list(box.groupby(["game_id", "team_id"])))
    rows = []
    for i, g in enumerate(G.itertuples()):
        r = {k: res[k][i] for k in KEEP}
        block = f"{g.season}-{g.season_type}-{g.week}"
        for t, team in enumerate((g.home_id, g.away_id)):
            a = by.get((g.game_id, team))
            if a is None or a.pa.sum() < 5:
                continue
            a, rate = a.set_index("pid"), X.loc[(g.game_id, t == 0)]
            qb = int(a.pa[a.index > 0].idxmax())
            s = use.shares(team, g.day, g.season, starter=qb)
            if s is None or not np.isfinite(rate[["e_prate", "e_ypa", "e_ypc", "e_cp"]].to_numpy(float)).all():
                continue
            sh = s[0]
            o, nv = P.split_team(rng, tp, lg, r, t, rate, sh, qb, tuned), trailing(use.by[team], g.day, g.season)
            f = None if first is None else first.get(g.game_id)
            for j, pid in enumerate(sh.index):
                played = pid in a.index
                n = nv.loc[pid] if pid in nv.index else None
                base = dict(game_id=g.game_id, season=g.season, season_type=g.season_type, block=block, pid=pid, qb=pid == qb, played=played)
                if played:
                    for k in (QB_STATS if pid == qb else ()) + SKILL:
                        v, act = o[k][:, j], a.at[pid, k]
                        rows.append(dict(base, stat=k, mean=v.mean(), median=float(np.median(v)), actual=act,
                                         naive=np.nan if n is None else n[k], pit=(v < act).mean() + .5 * (v == act).mean()))
                td = o["td"][:, j]
                rows.append(dict(base, stat="atd", mean=(td > 0).mean(), median=(td > 1).mean(),
                                 actual=a.at[pid, "rtd"] + a.at[pid, "retd"] if played else 0,
                                 naive=np.nan if n is None else n.rtd + n.retd, pit=np.nan))
                if f is not None and np.isfinite(f):
                    rows.append(dict(base, stat="first", mean=o["first"][:, j].mean(), median=np.nan, actual=float(f == pid), naive=np.nan, pit=np.nan))
    return pd.DataFrame(rows)


def score(d):
    out = {}
    for k in QB_STATS + SKILL:
        z = d[(d.stat == k) & d.naive.notna() & d.played]
        groups = {k: z[z.qb]} if k in QB_STATS else {k: z[~z.qb & (z.naive >= FLOOR[k])]}
        if k in ("ra", "ryds"):
            groups["qb_" + k] = z[z.qb]
        for nm, y in groups.items():
            s = score_numeric([dict(pred=p, dk=n, actual=a, block=b) for p, n, a, b in y[["mean", "naive", "actual", "block"]].itertuples(index=False)], block="block")
            out[nm] = {"n": s["n"], "mae": s["mae"], "bias": s["bias"], "mae_median": float((y["median"] - y.actual).abs().mean()),
                       "mae_trailing_mean": s["vs_dk"]["mae_dk"], "diff": s["vs_dk"]["diff"],
                       "coverage_80": float(((y.pit - .5).abs() < .4).mean())}
    for nm, z in (("anytime_td_played", d[(d.stat == "atd") & d.played]), ("anytime_td_all_listed", d[d.stat == "atd"])):
        z = z[z.naive.notna()]
        for tag, won, p in ((nm, z.actual > 0, z["mean"]), (nm.replace("anytime", "two_plus"), z.actual > 1, z["median"])):
            q = 1 - np.exp(-z.naive) * (1 if tag == nm else 1 + z.naive)
            s = score_binary([dict(p=float(a), p_dk=float(b), won=bool(w), block=k) for a, b, w, k in
                              zip(p.clip(.001, .999), q.clip(.02 if tag == nm else .002, .95), won, z.block)], block="block")
            out[tag] = {"n": s["n"], "log_loss": s["log_loss"], "log_loss_trailing_poisson": s["vs_dk"]["log_loss_dk"],
                        "diff": s["vs_dk"]["log_loss_diff"], "calibration": s["calibration"]}
    z = d[d.stat == "first"]
    if len(z):
        s = score_binary([dict(p=float(a), won=bool(w), block=k) for a, w, k in zip(z["mean"].clip(.0005, .999), z.actual, z.block)], block="block",
                         edges=(0, .02, .05, .1, .15, .2, .3, 1))
        out["first_td"] = {"n": s["n"], "games": int(z.game_id.nunique()), "log_loss": s["log_loss"], "calibration": s["calibration"]}
    return out


def main(argv):
    root, out = argv[0], Path(argv[1])
    saved = pickle.loads((out / "cfb_drive_sim_v1_tables.pkl").read_bytes())
    g, d, tg = B.tables(root, 2026)
    t, _ = B.pregame_rows(tg, 2026, saved["combiner"])
    box = P.load_box(root, range(2021, 2027), g)
    rates = P.team_rates(P.team_box(box), tg, range(2021, 2027))
    past = rates[rates.season <= LAST_FIT]
    tp, lg = P.fit_team(past, d), P.fit_players(box[box.season <= LAST_FIT], past)
    (out / "cfb_player_params_2021_2024.json").write_text(json.dumps({"team": tp, "league": lg}, default=float))
    G = B.game_table(g, t, (2025, 2026))
    res = B.simulate_all(saved["tables"], G, 1000, B.SEED + 1, keep=KEEP)
    r = project(G, res, box, rates, tp, lg, seed=B.SEED, first=first_td_players(root, (2025, 2026)))
    r.to_csv(out / "player_holdout_rows.csv.gz", index=False)
    reg = r[r.season_type == "regular"]
    rep = {"draws": 1000, "seed": B.SEED, "regular_2025_2026": score(reg), "regular_2025": score(reg[reg.season == 2025]),
           "regular_2026": score(reg[reg.season == 2026])}
    (out / "player_holdout_report.json").write_text(json.dumps(rep, separators=(",", ":"), default=float))


if __name__ == "__main__":
    main(sys.argv[1:])
