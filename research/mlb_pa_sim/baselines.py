"""Point-in-time baselines for the plate-appearance simulator. PAPER / 0u, research only.

- league: trailing home / away run means through the native negative binomial.
- native: the native model's negative-binomial method (same functions and constants) fed with point-in-time
  means: half team run ratings, half lineup / starter / bullpen matchup, times park. The native file itself
  needs hand-exported leaderboards that have no point-in-time history, so it cannot be back-tested as is.
- freq: a player's own trailing share of games over a line, shrunk to the league share for that order slot.
- k1: the repository's pre-registered starter strikeout projection.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from models.mlb.sportsedge_mlb_model import W, nb_pmf
from research.proj_challengers.mlb_pitcher_k import k1

WOBA = np.array([0, .69, .72, .88, 1.25, 1.58, 2.02, 0, 0])
LINES = {"HITS": (.5, 1.5), "TOTAL_BASES": (1.5, 2.5, 3.5), "HOME_RUNS": (.5,), "RBI": (.5, 1.5), "RUNS": (.5,),
         "WALKS": (.5,)}
SP_LINES = {"PITCHER_K": (3.5, 4.5, 5.5, 6.5, 7.5), "PITCHER_OUTS": (14.5, 15.5, 16.5, 17.5, 18.5),
            "PITCHER_HITS": (3.5, 4.5, 5.5), "PITCHER_ER": (.5, 1.5, 2.5), "PITCHER_BB": (.5, 1.5, 2.5)}


def shrink(x, n, mean, k):
    return (x + k * mean) / (n + k)


def player_lines(fr):
    """Actual lines: batter dict (game, top, batter) and starter dict (game, top), with order slots."""
    pa = fr.pa
    real = pa[pa.cls != -1]
    g = real.assign(h=real.cls.between(3, 6), tb=np.array([0, 0, 0, 1, 2, 3, 4, 0, 0])[real.cls], hr=real.cls == 6,
                    bb=real.cls == 1).groupby(["game_pk", "top", "batter"], sort=False)
    b = g.agg(HITS=("h", "sum"), TOTAL_BASES=("tb", "sum"), HOME_RUNS=("hr", "sum"), WALKS=("bb", "sum"),
              slot=("slot", "first"), known=("known", "first")).reset_index()
    rbi = pa.groupby(["game_pk", "batter"]).rbi.sum().rename("RBI").reset_index()
    b = b.merge(rbi, on=["game_pk", "batter"]).merge(
        fr.scored.rename(columns={"runner_id": "batter", "runs": "RUNS"}), on=["game_pk", "batter"], how="left")
    b["RUNS"] = b.RUNS.fillna(0).astype(int)
    s = pa[pa.is_sp]
    p = s.assign(k=s.cls == 0, h=s.cls.between(3, 6), bb=s.cls == 1, o=s.outs2 - s.outs0, bf=s.cls != -1).groupby(
        ["game_pk", "top"], sort=False).agg(pitcher=("pitcher", "first"), PITCHER_K=("k", "sum"), PITCHER_HITS=("h", "sum"),
                                            PITCHER_BB=("bb", "sum"), PITCHER_OUTS=("o", "sum"), bf=("bf", "sum"),
                                            known=("known", "first")).reset_index()
    p = p.merge(fr.er.rename(columns={"er": "PITCHER_ER"}), on=["game_pk", "pitcher"], how="left")
    p["PITCHER_ER"] = p.PITCHER_ER.fillna(0).astype(int)
    return b, p


def game_lines(fr):
    """Actual runs per game: full, first five, first inning, regulation. Columns away, home."""
    pa = fr.pa.assign(r=fr.pa.runs_mid + fr.pa.runs)
    last = pa.groupby("game_pk")[["away_post", "home_post"]].last()
    # Score after each half inning straight from the feed's running score.
    out = {"FG": last}
    for k, lim in (("1IN", 1), ("F5", 5), ("REG", 9)):
        out[k] = pa[pa.inning <= lim].groupby("game_pk")[["away_post", "home_post"]].last()
    out["innings"] = pa.groupby("game_pk").inning.max()
    return out


def _off_k():
    return W["regress_k_games"]


def walk(fr, seasons, nine, sps, *, freq_k=60.0, freq_fade=.997):
    """{game_pk: {...}} baseline probabilities for every regular-season game of `seasons`."""
    pa = fr.pa[fr.pa.cls != -1]
    bl, pl = player_lines(fr)
    gl = game_lines(fr)["FG"]
    days = sorted(set(fr.games.known))
    by_day = lambda d: {k: v for k, v in d.groupby("known")}
    pa_d, bl_d, pl_d, gm_d = by_day(pa[["known", "batter", "pitcher", "cls", "is_sp", "top", "home_team_id",
                                        "away_team_id", "season"]]), by_day(bl), by_day(pl), by_day(fr.games)
    todo = defaultdict(list)
    for g in fr.games[fr.games.season.isin(seasons) & (fr.games.game_type == "R")].itertuples(index=False):
        todo[g.day].append(g)
    nb, nl = sum(map(len, LINES.values())), sum(map(len, SP_LINES.values()))
    bat, pit = defaultdict(lambda: np.zeros(2)), defaultdict(lambda: np.zeros(2))      # woba sum, n (fading)
    pen, off, deff, park = (defaultdict(lambda: np.zeros(2)) for _ in range(4))
    lg = {"r": np.array([4.4, 4.5]) * 100, "n": 100.0, "w": np.array([.32 * 2000, 2000.0])}
    bf_, sf_ = defaultdict(lambda: np.zeros(nb + 1)), defaultdict(lambda: np.zeros(nl + 1))
    slot_, spl = np.zeros((9, nb + 1)), np.zeros(nl + 1)
    ks, opp, starts = defaultdict(lambda: np.zeros(2)), defaultdict(lambda: np.zeros(2)), defaultdict(list)
    lk = np.array([.225 * 1000, 1000.0, 22 * 100, 100.0])
    fade = lambda d, w: [v.__imul__(w) for v in d.values()]
    out, season = {}, None
    every = sorted(set(days) | set(todo))
    for day in every:
        for g in todo.get(day, ()):
            if (g.game_pk, True) not in nine or (g.game_pk, False) not in nine:
                continue
            L, Lw = lg["r"] / lg["n"], lg["w"][0] / lg["w"][1]
            pf = shrink(*park[g.venue_id], 1.0, 80)
            mu = np.zeros(2)
            res = {"bat": {}, "sp": {}}
            for s, (t, o, top) in enumerate(((g.away_team_id, g.home_team_id, True), (g.home_team_id, g.away_team_id, False))):
                rating = L[s] * shrink(*off[t], 1.0, _off_k()) * shrink(*deff[o], 1.0, _off_k()) * pf
                pas = np.array(W["slot_pa"])
                lw = np.dot(pas, [shrink(*bat[b], Lw, _off_k() * W["pa_per_game"]) for b in nine[g.game_pk, top][0]]) / pas.sum()
                sp = sps[g.game_pk, top]
                spw = shrink(*pit[sp], Lw, _off_k() * W["bf_per_game_pitcher"]) / Lw
                share = min(k1.expected_bf(starts[sp], lk[2] / lk[3]) / 4.25 / 9, .85)
                pw = share * spw ** 2 + (1 - share) * (shrink(*pen[o], Lw, 1320) / Lw) ** 2
                mu[s] = max(W["ratings_weight"] * rating + W["matchup_weight"] * L[s] * (lw / Lw) ** 2 * pw * pf, .5)
                for i, b in enumerate(nine[g.game_pk, top][0]):
                    q = slot_[i, :-1] / max(slot_[i, -1], 1)
                    res["bat"][s, i] = shrink(bf_[b][:-1], bf_[b][-1], q, freq_k)
                res["sp"][1 - s] = shrink(sf_[sp][:-1], sf_[sp][-1], spl[:-1] / max(spl[-1], 1), 15)
                ck, cp, pk = ks[g.season, sp], ks[g.season - 1, sp], lk[0] / lk[1]
                rate = k1.log5(k1.pitcher_rate(*ck, k1.pitcher_prior(*cp, pk)), k1.opp_rate(*opp[g.season, t], pk), pk)
                res["k1", 1 - s] = np.array(k1.k_pmf(k1.expected_bf(starts[sp], lk[2] / lk[3]), rate))
            res["native"], res["league"] = mu, L.copy()
            out[g.game_pk] = res
        if day not in pa_d:
            continue
        for d in (bat, pit, pen):
            fade(d, .9985)
        for d in (off, deff):
            fade(d, .995)
        lg["r"] *= .985; lg["n"] *= .985; lg["w"] *= .97
        q = pa_d[day]
        w = WOBA[q.cls]
        lg["w"] += (w.sum(), len(w))
        fld = np.where(q.top, q.home_team_id, q.away_team_id)
        for d, key in ((bat, q.batter.to_numpy()), (pit, q.pitcher.to_numpy())):
            for k, x in zip(key, w):
                d[k] += (x, 1)
        for k, x, sp in zip(fld, w, q.is_sp):
            if not sp:
                pen[k] += (x, 1)
        kk = (q.cls == 0).to_numpy()
        bt = np.where(q.top, q.away_team_id, q.home_team_id)
        for k, y, p, t in zip(kk, q.season, q.pitcher, bt):
            ks[y, p] += (k, 1)
            opp[y, t] += (k, 1)
        lk[:2] += (kk.sum(), len(kk))
        for g in gm_d.get(day, fr.games[:0]).itertuples(index=False):
            a, h = gl.loc[g.game_pk]
            L = lg["r"] / lg["n"]
            off[g.away_team_id] += (a / L[0], 1); off[g.home_team_id] += (h / L[1], 1)
            deff[g.away_team_id] += (h / L[1], 1); deff[g.home_team_id] += (a / L[0], 1)
            park[g.venue_id] += ((a + h) / L.sum(), 1)
            lg["r"] += (a, h); lg["n"] += 1
        d = bl_d[day]
        over = np.stack([(d[k] > x).to_numpy() for k, xs in LINES.items() for x in xs] + [np.ones(len(d))], 1)
        first = d.slot.to_numpy()
        for b, s, v in zip(d.batter, first, over):
            bf_[b] *= freq_fade
            bf_[b] += v
            slot_[s] = slot_[s] * .9998 + v
        d = pl_d[day]
        over = np.stack([(d[k] > x).to_numpy() for k, xs in SP_LINES.items() for x in xs] + [np.ones(len(d))], 1)
        for p, v, n in zip(d.pitcher, over, d.bf):
            sf_[p] *= .98
            sf_[p] += v
            spl[:] = spl * .9995 + v
            starts[p].append(int(n))
            lk[2:] += (n, 1)
    return out


def nb_tables(mu, ratio=None, share=1.0):
    """(runs pmf away, home) by the native negative binomial."""
    return np.array([nb_pmf(m * share, ratio) for m in mu])
