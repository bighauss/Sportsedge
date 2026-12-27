"""Score simulated CFB games against a points ridge, the frozen normal curve and DraftKings. PAPER / 0u."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import score_binary, score_numeric

FROZEN_SD = {"margin": 15.5, "total": 15.0, "team": 11.0, "half": 11.0}   # models/cfb/sportsedge_cfb_model.py
QS = {"1H": [0, 1], "2H": [2, 3, 4], "1Q": [0], "2Q": [1], "3Q": [2], "4Q": [3], "FG": [0, 1, 2, 3, 4]}


def phi(z):
    return 0.5 * (1 + np.vectorize(math.erf)(np.asarray(z, float) / math.sqrt(2)))


def dk_games(lines, *, books=("DraftKings", "Draft Kings")):
    """Closing DraftKings numbers per game: home spread, total, no-vig home win probability.

    A game is dropped when its two spread rows do not mirror or no row names the home side of `away@home`.
    """
    d = lines[lines.book.isin(books) & lines.game_id.notna()].copy()
    d["game_id"] = d.game_id.astype("int64")
    d["home"] = d.game_desc.str.split("@").str[-1].str.strip() == d.abbr.str.strip()
    s = d[(d.market_type == "spread") & d.lines.notna()].drop_duplicates(["game_id", "home"])
    s = s.pivot(index="game_id", columns="home", values="lines").reindex(columns=[False, True])
    out = pd.DataFrame({"dk_spread": s[True].where((s[True] + s[False]).abs() < 1e-9)})
    t = d[(d.market_type == "total") & d.lines.notna()].groupby("game_id").lines.agg(["min", "max"])
    out = out.join(t["min"].where(t["min"] == t["max"]).rename("dk_total"), how="outer")
    m = d[(d.market_type == "money_line") & d.odds.notna() & (d.odds.abs() >= 100)].drop_duplicates(["game_id", "home"])
    m = m.assign(q=np.where(m.odds > 0, 100 / (m.odds + 100), -m.odds / (100 - m.odds)))
    m = m.pivot(index="game_id", columns="home", values="q").reindex(columns=[False, True])
    return out.join((m[True] / (m[True] + m[False])).rename("dk_pwin"), how="outer")


def pit(draws, actual):
    a = np.asarray(actual)[:, None]
    return (draws < a).mean(1) + .5 * (draws == a).mean(1)


def coverage(u, level):
    return float((np.abs(u - .5) < level / 2).mean())


def rows(G, res, base_sd):
    """One row per game. G: game table with x_pts/b0/b1 per side, quarter scores and optional dk columns."""
    q = res["pts"]
    tot, mar = q.sum((2, 3)), q[:, :, 0].sum(2) - q[:, :, 1].sum(2)
    act = G[[f"{s}_q{i}" for s in ("home", "away") for i in range(1, 6)]].to_numpy(float).reshape(-1, 2, 5)
    out = G[["game_id", "season", "week", "season_type", "neutral_site", "home_team", "away_team", "ot"]].copy()
    out["block"] = out.season.astype(str) + "-" + out.season_type + "-" + out.week.astype(str)
    out["margin"], out["total"] = (G.home_points - G.away_points).to_numpy(), (G.home_points + G.away_points).to_numpy()
    out["home_pts"], out["away_pts"] = G.home_points.to_numpy(), G.away_points.to_numpy()
    out["sim_margin"], out["sim_total"] = mar.mean(1), tot.mean(1)
    out["sim_home_pts"], out["sim_away_pts"] = q[:, :, 0].sum(2).mean(1), q[:, :, 1].sum(2).mean(1)
    out["pit_margin"], out["pit_total"] = pit(mar, out.margin), pit(tot, out.total)
    out["pit_home"], out["pit_away"] = pit(q[:, :, 0].sum(2), out.home_pts), pit(q[:, :, 1].sum(2), out.away_pts)
    out["sim_pwin"] = np.clip((mar > 0).mean(1), .5 / q.shape[1], 1 - .5 / q.shape[1])
    out["sim_ot"] = (q[:, :, :, 4].sum(2) > 0).mean(1)
    for k, c in (("screen", "b0"), ("ridge", "b1")):
        h, a = G[c + "_h"].to_numpy(), G[c + "_a"].to_numpy()
        out[k + "_margin"], out[k + "_total"], out[k + "_home_pts"], out[k + "_away_pts"] = h - a, h + a, h, a
        out[k + "_pwin"] = phi((h - a) / base_sd[k])
    for per, ix in QS.items():
        if per != "FG":
            out["m_" + per] = act[:, 0, ix].sum(1) - act[:, 1, ix].sum(1)
            out["t_" + per] = act[:, :, ix].sum((1, 2))
            pm, pt = q[:, :, 0][:, :, ix].sum(2) - q[:, :, 1][:, :, ix].sum(2), q[:, :, :, ix].sum((2, 3))
            out["sim_m_" + per], out["sim_t_" + per] = pm.mean(1), pt.mean(1)
            out["pit_m_" + per], out["pit_t_" + per] = pit(pm, out["m_" + per]), pit(pt, out["t_" + per])
            out["sim_tie_" + per] = (pm == 0).mean(1)
    for c in ("dk_spread", "dk_total", "dk_pwin"):
        out[c] = G[c].to_numpy() if c in G else np.nan
    # P(home covers), P(over) at the DraftKings number, pushes removed
    for c, dr, ln in (("cover", mar, -out.dk_spread.to_numpy()), ("over", tot, out.dk_total.to_numpy())):
        w, l = (dr > ln[:, None]).mean(1), (dr < ln[:, None]).mean(1)
        out["sim_p_" + c] = np.where(np.isfinite(ln) & (w + l > 0), w / np.maximum(w + l, 1e-9), np.nan)
    return out


def tails(G, res):
    """Alternate-line rows: simulated tail against the frozen normal curve on the same centre."""
    q = res["pts"]
    out = []
    for kind, dr, act, steps in (
            ("margin", q[:, :, 0].sum(2) - q[:, :, 1].sum(2), G.home_points - G.away_points, (-28, -21, -14, -7, 7, 14, 21, 28)),
            ("total", q.sum((2, 3)), G.home_points + G.away_points, (-21, -14, -7, 7, 14, 21))):
        mu = dr.mean(1)
        for s in steps:
            line = np.floor(mu + s) + .5
            out.append(pd.DataFrame({
                "game_id": G.game_id, "season": G.season, "season_type": G.season_type,
                "block": G.season.astype(str) + "-" + G.season_type + "-" + G.week.astype(str), "kind": kind,
                "step": s, "line": line, "won": act.to_numpy() > line,
                "p": np.clip((dr > line[:, None]).mean(1), .5 / dr.shape[1], 1 - .5 / dr.shape[1]),
                "p_dk": 1 - phi((line - mu) / FROZEN_SD[kind])}))  # p_dk slot = the frozen curve here
    return pd.concat(out, ignore_index=True)


def vs(r, pred, base, actual):
    d = r[[pred, base, actual, "block"]].dropna()
    if d.empty:
        return {"n": 0, "state": "NO_DATA"}
    s = score_numeric([dict(pred=a, dk=b, actual=c, block=k) for a, b, c, k in d.itertuples(index=False)], block="block")
    return {"n": s["n"], "mae": s["mae"], "bias": s["bias"], "mae_base": s["vs_dk"]["mae_dk"], "diff": s["vs_dk"]["diff"]}


def vs_prob(r, pred, base, won):
    d = r[[pred, base, "block"]].assign(w=won).dropna()
    if d.empty:
        return {"n": 0, "state": "NO_DATA"}
    s = score_binary([dict(p=a, p_dk=b, won=bool(w), block=k) for a, b, k, w in d.itertuples(index=False)], block="block")
    return {"n": s["n"], "log_loss": s["log_loss"], "log_loss_base": s["vs_dk"]["log_loss_dk"],
            "diff": s["vs_dk"]["log_loss_diff"], "calibration": s["calibration"]}


def summary(r, tl, half_share):
    out = {"n": len(r)}
    r = r.assign(dk_margin=-r.dk_spread, dk_home=(r.dk_total - r.dk_spread) / 2, dk_away=(r.dk_total + r.dk_spread) / 2)
    for per, sh in half_share.items():
        r["screen_m_" + per], r["screen_t_" + per] = r.screen_margin * sh[0], r.screen_total * sh[1]
    for b in ("screen", "ridge", "dk"):
        out["margin_vs_" + b] = vs(r, "sim_margin", b + "_margin", "margin")
        out["total_vs_" + b] = vs(r, "sim_total", b + "_total", "total")
        k = ("dk_home", "dk_away") if b == "dk" else (b + "_home_pts", b + "_away_pts")
        t = pd.concat([pd.DataFrame({"p": r["sim_" + s], "b": r[c], "a": r[s], "block": r.block}) for s, c in zip(("home_pts", "away_pts"), k)])
        out["team_total_vs_" + b] = vs(t, "p", "b", "a")
        if r[b + "_pwin"].notna().any():
            out["win_vs_" + b] = vs_prob(r, "sim_pwin", b + "_pwin", r.margin > 0)
    for per in half_share:
        for k in ("m_", "t_"):
            out[k + per + "_vs_screen"] = vs(r, "sim_" + k + per, "screen_" + k + per, k + per)
        out["tie_" + per] = {"sim": float(r["sim_tie_" + per].mean()), "actual": float((r["m_" + per].dropna() == 0).mean())}
    for c in [c for c in r if c.startswith("pit_")]:
        u = r[c].dropna().to_numpy()
        out["coverage_" + c[4:]] = {str(v): coverage(u, v) for v in (.5, .8, .95)}
    out["ot"] = {"sim": float(r.sim_ot.mean()), "actual": float(r.ot.mean())}
    for k in ("margin", "total"):
        x = tl[(tl.kind == k) & tl.game_id.isin(r.game_id)]
        out["alt_" + k + "_vs_frozen_curve"] = vs_prob(x, "p", "p_dk", x.won.to_numpy())
        out["alt_" + k + "_by_step"] = {int(s): {"n": len(g), "observed": float(g.won.mean()), "sim": float(g.p.mean()),
                                                 "frozen": float(g.p_dk.mean())} for s, g in x.groupby("step")}
    for c, a, ln in (("cover", r.margin + r.dk_spread, "dk_spread"), ("over", r.total - r.dk_total, "dk_total")):
        m = a.notna() & (a != 0)
        if m.any():
            p, w = r["sim_p_" + c][m], a[m] > 0
            pick = np.where(p > .5, w, ~w)
            strong = np.abs(p - .5) > .05
            out["dk_" + c] = {"n": int(m.sum()), "log_loss": float(-np.log(np.where(w, p, 1 - p).clip(1e-6)).mean()), "coin": math.log(2),
                              "side_right": float(pick.mean()), "n_5pt": int(strong.sum()),
                              "side_right_5pt": float(pick[strong].mean()) if strong.any() else None}
    return out
