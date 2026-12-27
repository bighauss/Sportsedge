"""Joint draws for whole games (teams and players) and a DraftKings board priced and scored from them. PAPER / 0u.

python board.py --data DIR --params params.json --players players_params.json --dk DK_PRIVATE.parquet --rows ROWS_PRIVATE.parquet --out OUT.json

Every market of a game, single or combined, is read from one JointDraws. Prices are only compared with
the model afterwards. Player rows on the board are one-sided "N or more" ladders, so DraftKings'
no-vig probability does not exist for them: the model is compared with the raw implied probability and
with that probability times one constant per market chosen in hindsight, which favours DraftKings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import calibrate as C
import dk as DK
import evaluate_game as EG
import matchup as MU
import players as P
import run_players as RP
from sportsedge.sim import Leg
from sportsedge.sim.price_board import price_board

LADDER = {"Points": ("POINTS",), "Rebounds": ("REBOUNDS",), "Assists": ("ASSISTS",), "Threes": ("3PM",),
          "Pts + Reb + Ast": ("POINTS", "REBOUNDS", "ASSISTS"), "Pts + Reb": ("POINTS", "REBOUNDS"), "Pts + Ast": ("POINTS", "ASSISTS")}


def game_draws(games, inp, params, par, rows, feats, n, seed, active=None):
    """Yield (position, JointDraws) for every game. active: {(game_id, athlete_id)} known to be playing."""
    mu, act = P.expected(feats, par)
    known = (feats.n_prior >= 1).to_numpy()
    if active is not None:
        act = np.where([k in active for k in zip(rows.game_id, rows.athlete_id)], 1., act)
    rate = feats[["r_" + k for k in P.ALLOC]].to_numpy()
    groups = rows.groupby(["game_id", "team_id"]).indices
    for g in range(len(games)):
        game, one = games.iloc[g], slice(g, g + 1)
        res = MU.run(inp, one, params, n, seed + g)
        blob = b"".join(np.asarray(inp[k][one], float).tobytes() for k in ("shift", "tempo", "exp_margin", "sd_common", "sd_edge"))
        blob += b"".join(np.asarray(v[one], float).tobytes() for v in inp["rates"].values())
        rng = np.random.default_rng([seed, g])
        fin, parts = res["PTS"][0].astype(int).sum(2), []
        for s, side in enumerate(("home", "away")):
            i = groups.get((game.game_id, game[side + "_id"]), np.array([], int))
            i = i[known[i]]
            blob += mu[i].tobytes() + act[i].tobytes() + rate[i].tobytes()
            if len(i) >= 5:
                x = P.allocate({k: res[k][0, :, s] for k in ("FG2M", "FG3M", "FTM", "OREB", "DREB")}, mu[i], act[i], rate[i],
                               fin[:, s] - fin[:, 1 - s], res["N_OT"][0], par, rng)
                parts.append((side.upper(), rows.athlete_id.to_numpy()[i].astype(int), x))
        jd = MU.to_joint(res, 0, event_id=str(game.game_id), seed=seed + g, model_version="cbb_possession_sim challenger",
                         asof_utc=pd.Timestamp(game.date).strftime("%Y-%m-%dT00:00:00Z"), inputs_sha256=hashlib.sha256(blob).hexdigest())
        for side, ids, x in parts:
            P.add_to_joint(jd, side, ids, x)
        yield g, jd


def price_rows(d, jds):
    """Side A probability (no push) of every joined DraftKings row, through the shared board pricer."""
    team, cents = d.market.str.contains("Team Total"), lambda x: None if np.isnan(x) else int(x)
    rows = [{"sport": "CBB", "dk_event_id": str(r.game_id), "home": "HOME", "away": "AWAY", "team": r.subject if t else None,
             "market": r.market, "period": r.period, "line": None if np.isnan(r.line) else float(r.line),
             "price_a": cents(r.price_a), "price_b": cents(r.price_b)}
            for r, t in zip(d.itertuples(), team)]
    res = price_board(jds, rows, owner_scope=False)
    return [x["sides"][0]["p_win_no_push"] if x["state"] == "PRICED" else None for x in res["rows"]], res["counts"]


def main(a):
    params, par = json.load(open(a.params)), json.load(open(a.players))
    d = pd.read_parquet(a.dk)
    g, rates = C.load(a.data)
    keep = g.game_id.isin(d.game_id).to_numpy()
    games = g[keep].reset_index(drop=True)
    inp = MU.inputs({k: v[keep] for k, v in rates.items()}, params, params["cal"],
                    games[["gp_home", "gp_away"]].min(axis=1).to_numpy(), games.neutral)
    rows, feats = RP.cut(*RP.load(a.data, [2027], league=par["league"]), games)
    key = rows.athlete_display_name.map(DK.norm)
    who = {(gi, tm, k): (at, pl) for gi, tm, k, at, pl in zip(rows.game_id, rows.team_id, key, rows.athlete_id, rows.played)}
    d = d[d.game_id.isin(games.game_id)].reset_index(drop=True)
    hit = [who.get((r.game_id, r.team_id, r.player_key), (None, None)) for r in d.itertuples()]
    d["athlete_id"], d["played"] = [h[0] for h in hit], [h[1] for h in hit]
    ladder = d.market.isin(LADDER)
    counts = {"player_rows": int(ladder.sum()), "player_rows_unmatched": int((ladder & d.athlete_id.isna()).sum()),
              "player_rows_void_did_not_play": int((ladder & d.played.eq(0)).sum())}
    active = set(zip(d.game_id[ladder & d.athlete_id.notna()], d.athlete_id[ladder & d.athlete_id.notna()]))
    act = rows.set_index(["game_id", "athlete_id"])
    jds, out, joint = {}, np.full(len(d), np.nan), []
    by = d.groupby("game_id").indices
    for gi, jd in game_draws(games, inp, params, par, rows, feats, a.draws, 500, active):
        gid = games.game_id[gi]
        i = by[gid]
        z = d.iloc[i]
        t = ~z.market.isin(LADDER)
        p, c = price_rows(z[t], {str(gid): jd}) if t.any() else ([], {})
        for k, v in c.items():
            counts[k] = counts.get(k, 0) + v
        out[i[t.to_numpy()]] = [np.nan if x is None else x for x in p]
        for j, r in zip(i[~t.to_numpy()], z[~t].itertuples()):
            if pd.notna(r.athlete_id) and jd.has(str(int(r.athlete_id)), "POINTS") and r.line == r.line:
                out[j] = (jd.grade(Leg("AT_LEAST", "YES", float(r.line), subject=str(int(r.athlete_id)), stat=LADDER[r.market])) > 0).mean()
        game = games.iloc[gi]
        joint.append(same_game(jd, game, z))
    d["p_model"] = out
    d["value"] = actual(d, games, act)
    d["won"] = np.where(d.market.isin(LADDER), d.value >= d.line, d.value > 0)
    d["push"] = ~d.market.isin(LADDER) & (d.value == 0)
    d["date"] = games.set_index("game_id").date.reindex(d.game_id).astype(str).str[:10].to_numpy()
    s = d[d.p_model.notna() & d.value.notna() & d.price_a.notna() & ~d.push].copy()
    rep = {"status": "PAPER_0U_UNVALIDATED", "counts": counts, "markets": {}, "ladders": {}, "same_game": combine([x for x in joint if x])}
    for (m, per), z in s[~s.market.isin(LADDER) & s.p_dk.notna()].groupby(["market", "period"]):
        rep["markets"][f"{m} {per}"] = versus(z, z.p_dk)
    for m, z in [*s[s.market.isin(LADDER)].groupby("market"), ("ALL", s[s.market.isin(LADDER)])]:
        raw = pd.Series(DK.implied(z.price_a), index=z.index)
        grid = np.linspace(.6, 1.1, 51)
        best = grid[int(np.argmin([-np.log(np.where(z.won, np.clip(raw * k, 1e-3, .999), 1 - np.clip(raw * k, 1e-3, .999))).mean() for k in grid]))]
        rep["ladders"][m] = {"raw": versus(z, raw), "hindsight_scaled": {"k": float(best), **versus(z, raw * best)}}
    json.dump(rep, open(a.out, "w"), indent=1)
    if a.rows:
        s.drop(columns=["raw_market", "pair_check", "source_file"], errors="ignore").to_parquet(a.rows)
    print(counts)
    for k, v in rep["markets"].items():
        print(k, short(v))
    for k, v in rep["ladders"].items():
        print(k, "raw", short(v["raw"]), "| scaled", v["hindsight_scaled"]["k"], short(v["hindsight_scaled"]))
    print(json.dumps(rep["same_game"]))


def short(v):
    return {k: (np.round(x, 4).tolist() if k != "n" else x) for k, x in v.items() if k in ("n", "games", "pred", "dk", "rate", "ll_model", "ll_dk", "diff")} | {"ci": v["ci"]["ci95"] and np.round(v["ci"]["ci95"], 4).tolist()}


def versus(z, dk):
    c = lambda p: np.clip(np.asarray(p, float), 1e-3, .999)
    ll = lambda p: -np.log(np.where(z.won, c(p), 1 - c(p)))
    diff = ll(z.p_model) - ll(dk)
    return {"n": len(z), "games": int(z.game_id.nunique()), "pred": float(z.p_model.mean()), "dk": float(np.mean(dk)), "rate": float(z.won.mean()),
            "ll_model": float(ll(z.p_model).mean()), "ll_dk": float(ll(dk).mean()), "diff": float(diff.mean()), "ci": EG.boot(diff, z.game_id, 1000)}


def actual(d, games, box):
    """Margin of side A over its line (team rows) or the player's count (ladder rows; missing if he did not play)."""
    g = games.set_index("game_id").loc[d.game_id]
    out = np.full(len(d), np.nan)
    one = (d.period == "1H").to_numpy()
    h, w = np.where(one, g.home_1h, g.home_score).astype(float), np.where(one, g.away_1h, g.away_score).astype(float)
    m, line = d.market, d.line.to_numpy()
    out = np.where(m.eq("Moneyline"), h - w, out)
    out = np.where(m.isin(["Spread", "Alt Spread"]), h - w + line, out)
    out = np.where(m.isin(["Total", "Alt Total"]), h + w - line, out)
    out = np.where(m.isin(["Team Total", "Alt Team Total"]), np.where(d.subject == "HOME", h, w) - line, out)
    stat = {"Points": ["pts"], "Rebounds": ["reb"], "Assists": ["ast"], "Threes": ["fg3"], "Pts + Reb + Ast": ["pts", "reb", "ast"],
            "Pts + Reb": ["pts", "reb"], "Pts + Ast": ["pts", "ast"]}
    for j in np.flatnonzero(m.isin(LADDER) & d.played.eq(1)):
        out[j] = box.loc[(d.game_id[j], d.athlete_id[j]), stat[m[j]]].sum()
    return out


def same_game(jd, game, z):
    """Favourite wins and the game goes over, at DraftKings' main total: joint against the independence product."""
    t = z[(z.market == "Total") & (z.period == "FG")]
    if not len(t):
        return None
    line = float(t.line.iloc[-1])
    side = "HOME" if jd.price(Leg("ML", "HOME"))["p_win"] >= .5 else "AWAY"
    tt = Leg("TEAM_TOTAL", "OVER", float(np.floor(jd.col(side, "POINTS").mean())) + .5, subject=side)
    r = jd.joint([Leg("ML", side), tt])
    pts = {"HOME": game.home_score, "AWAY": game.away_score}
    other = "AWAY" if side == "HOME" else "HOME"
    q = jd.joint([Leg("TOTAL", "OVER", line), tt])
    return {"date": game.game_id, "p": r["p_all_win"], "ind": r["p_independent"], "won": bool(pts[side] > pts[other] and pts[side] > tt.line),
            "p2": q["p_all_win"], "ind2": q["p_independent"], "won2": bool(sum(pts.values()) > line and pts[side] > tt.line)}


def combine(rows):
    z = pd.DataFrame(rows)
    out = {"n": len(z)}
    ll = lambda p, w: -np.log(np.where(w, np.clip(p, 1e-3, .999), 1 - np.clip(p, 1e-3, .999)))
    for name, p, q, w in (("favourite wins + its team total over", "p", "ind", "won"), ("game over + favourite team total over", "p2", "ind2", "won2")):
        out[name] = {"joint": float(z[p].mean()), "independent": float(z[q].mean()), "rate": float(z[w].mean()),
                     "log_loss_joint_minus_independent": EG.boot(ll(z[p], z[w]) - ll(z[q], z[w]), z.date, 1000)}
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("data", "params", "players", "dk", "rows", "out"):
        p.add_argument("--" + k)
    p.add_argument("--draws", type=int, default=4000)
    main(p.parse_args())
