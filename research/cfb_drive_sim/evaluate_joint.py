"""Same-game combinations and bowl games. Reported, never a pass rule. PAPER / 0u.

python3 -m research.cfb_drive_sim.evaluate_joint joint DATA OUT
python3 -m research.cfb_drive_sim.evaluate_joint bowls DATA OUT LINES
"""
from __future__ import annotations

import json
from pathlib import Path
import pickle
import sys

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import score_binary

from . import build as B, evaluate_players as EP, evaluate_sim as E, players as P


def _mid(v):
    return float(np.floor(np.median(v))) + .5


def pair(rows, name, block, a, b, ya, yb):
    """a, b: per-draw booleans; ya, yb: what happened."""
    lo = .5 / len(a)
    rows.append(dict(pair=name, block=block, p=float(np.clip((a & b).mean(), lo, 1 - lo)),
                     p_dk=float(np.clip(a.mean() * b.mean(), lo, 1 - lo)), won=bool(ya and yb)))


def joint(root, out):
    saved = pickle.loads((out / "cfb_drive_sim_v1_tables.pkl").read_bytes())
    pp = json.loads((out / "cfb_player_params_2021_2024.json").read_text())
    g, d, tg = B.tables(root, 2026)
    t, _ = B.pregame_rows(tg, 2026, saved["combiner"])
    box = P.load_box(root, range(2021, 2027), g)
    rates = P.team_rates(P.team_box(box), tg, range(2021, 2027)).set_index(["game_id", "home"]).sort_index()
    G = B.game_table(g, t, (2025, 2026))
    G = G[(G.season_type == "regular") & G.home_q1.notna()].reset_index(drop=True)
    res = B.simulate_all(saved["tables"], G, 1000, B.SEED + 2, keep=EP.KEEP)
    use, by, rng, rows = P.Usage(box), dict(list(box.groupby(["game_id", "team_id"]))), np.random.default_rng(B.SEED), []
    for i, r in enumerate(G.itertuples()):
        q, blk = res["pts"][i], f"{r.season}-{r.week}"
        h, a, m1 = q[:, 0].sum(1), q[:, 1].sum(1), q[:, 0, :2].sum(1) - q[:, 1, :2].sum(1)
        hq = [getattr(r, f"home_q{k}") for k in range(1, 6)]
        aq = [getattr(r, f"away_q{k}") for k in range(1, 6)]
        H, A, M1, T1 = sum(hq), sum(aq), sum(hq[:2]) - sum(aq[:2]), sum(hq[:2]) + sum(aq[:2])
        t1, tot, mar = q[:, :, :2].sum((1, 2)), h + a, h - a
        lt, l1, lh, la = _mid(tot), _mid(t1), _mid(h), _mid(a)
        pair(rows, "home wins + over", blk, mar > 0, tot > lt, H > A, H + A > lt)
        s = 1 if mar.mean() > 0 else -1
        ls = _mid(s * mar)
        pair(rows, "favourite covers + over", blk, s * mar > ls, tot > lt, s * (H - A) > ls, H + A > lt)
        pair(rows, "home over + away over", blk, h > lh, a > la, H > lh, A > la)
        pair(rows, "home leads at half + wins", blk, m1 > 0, mar > 0, M1 > 0, H > A)
        pair(rows, "1H over + game over", blk, t1 > l1, tot > lt, T1 > l1, H + A > lt)
        one = {k: res[k][i] for k in EP.KEEP}
        for tm, team in enumerate((r.home_id, r.away_id)):
            x = by.get((r.game_id, team))
            if x is None or x.pa.sum() < 5:
                continue
            x, rate = x.set_index("pid"), rates.loc[(r.game_id, tm == 0)]
            qb = int(x.pa[x.index > 0].idxmax())
            sh = use.shares(team, r.day, r.season, starter=qb)
            if sh is None or not np.isfinite(rate[["e_prate", "e_ypa", "e_ypc", "e_cp"]].to_numpy(float)).all():
                continue
            sh, ids = sh[0], list(sh[0].index)
            o = P.split_team(rng, pp["team"], pp["league"], one, tm, rate, sh, qb)
            win, y_win = (mar > 0, H > A) if tm == 0 else (mar < 0, H < A)
            skill = [j for j, p_ in enumerate(ids) if p_ != qb and p_ in x.index]
            if not skill:
                continue
            wr, rb = max(skill, key=lambda j: o["reyds"][:, j].mean()), max(skill, key=lambda j: o["ryds"][:, j].mean())
            k = ids.index(qb)
            lq, lw, lr = _mid(o["pyds"][:, k]), _mid(o["reyds"][:, wr]), _mid(o["ryds"][:, rb])
            pair(rows, "QB pass yds over + top receiver over", blk, o["pyds"][:, k] > lq, o["reyds"][:, wr] > lw, x.pyds[qb] > lq, x.reyds[ids[wr]] > lw)
            pair(rows, "lead back over + team wins", blk, o["ryds"][:, rb] > lr, win, x.ryds[ids[rb]] > lr, y_win)
            pair(rows, "QB pass yds over + team wins", blk, o["pyds"][:, k] > lq, win, x.pyds[qb] > lq, y_win)
            pair(rows, "QB pass yds over + game over", blk, o["pyds"][:, k] > lq, tot > lt, x.pyds[qb] > lq, H + A > lt)
    rep = {}
    for name, z in pd.DataFrame(rows).groupby("pair"):
        s = score_binary(z.to_dict("records"), block="block")
        rep[name] = {"n": s["n"], "observed": float(z.won.mean()), "sim_joint": float(z.p.mean()), "independent": float(z.p_dk.mean()),
                     "log_loss_joint": s["log_loss"], "log_loss_independent": s["vs_dk"]["log_loss_dk"], "diff": s["vs_dk"]["log_loss_diff"]}
    (out / "joint_report.json").write_text(json.dumps(rep, indent=1, default=float))


def bowls(root, out, lines):
    """2021-2024 bowls from tables refitted on the seasons before each; 2025-2026 from the frozen tables."""
    saved = pickle.loads((out / "cfb_drive_sim_v1_tables.pkl").read_bytes())
    base = json.loads((Path(__file__).parent / "baseline_params.json").read_text())
    g, d, tg = B.tables(root, 2026)
    dk = E.dk_games(pd.read_parquet(lines)).reset_index()
    parts = []
    for y in range(2021, 2027):
        if y <= 2024:
            t, _ = B.pregame_rows(tg[tg.season <= y].reset_index(drop=True), y, fit_to=y - 1)
            tab = B.fit_tables(g, d, t, B.conversions(root, range(2016, y)), y - 1)
        else:
            t, _ = B.pregame_rows(tg, 2026, saved["combiner"])
            tab = saved["tables"]
        G = B.game_table(g, t, (y,))
        G = G[G.season_type == "postseason"].reset_index(drop=True).merge(dk, on="game_id", how="left")
        if len(G):
            parts.append(E.rows(G, B.simulate_all(tab, G, B.DRAWS, B.SEED + y), base["sd"]))
    r = pd.concat(parts, ignore_index=True)
    r.to_csv(out / "PRIVATE_dk_bowl_rows.csv.gz", index=False)
    r["dk_margin"] = -r.dk_spread

    def one(z):
        o = {"n": len(z), "sim_total": float(z.sim_total.mean()), "actual_total": float(z.total.mean()), "overtime": int(z.ot.sum())}
        for b in ("screen", "ridge", "dk"):
            o["margin_vs_" + b], o["total_vs_" + b] = E.vs(z, "sim_margin", b + "_margin", "margin"), E.vs(z, "sim_total", b + "_total", "total")
            o["win_vs_" + b] = E.vs_prob(z, "sim_pwin", b + "_pwin", z.margin > 0)
            o["win_vs_" + b].pop("calibration", None)
        for c in ("margin", "total", "m_1H", "t_1H"):
            u = z["pit_" + c].dropna().to_numpy()
            o["coverage_" + c] = {str(v): E.coverage(u, v) for v in (.5, .8)}
        return o
    r["block"] = r.game_id                                              # one bowl season is one or two weeks: games are the blocks
    rep = {"note": "small sample; blocks are games", "2021_2025": one(r[r.season <= 2025]), **{str(y): one(z) for y, z in r.groupby("season")}}
    (out / "bowl_report.json").write_text(json.dumps(rep, indent=1, default=float))


if __name__ == "__main__":
    joint(sys.argv[2], Path(sys.argv[3])) if sys.argv[1] == "joint" else bowls(sys.argv[2], Path(sys.argv[3]), sys.argv[4])
