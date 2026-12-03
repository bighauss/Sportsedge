"""Point-in-time inputs for E1-E5 (see PREREGISTRATION.md). Research only."""
import os, sys, math, collections
from datetime import date
import numpy as np
import pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_calibration_audit", "cbb_challenger_v22", "cbb_hb_early"):
    sys.path.insert(0, os.path.join(H, "..", p))
import challenger_v2 as c2, returning_minutes as rm, hb_ratings as hb

SHRINK_MIN = 250.0


def roster_value(value_prev_path, roster_cur_path):
    """team -> dict(v_roster, v_prev_team, delta). value: minutes-weighted shrunk box BPM from season S-1."""
    v = pd.read_parquet(value_prev_path, columns=["player_id", "team_id", "min", "box_bpm"]).dropna(subset=["box_bpm"])
    v["player_id"] = v["player_id"].astype("int64").astype(str); v["team_id"] = v["team_id"].astype("int64").astype(str)
    v["shr"] = v["box_bpm"] * v["min"] / (v["min"] + SHRINK_MIN)
    pp = v.groupby("player_id").apply(lambda d: pd.Series(dict(min=d["min"].sum(), shr=(d["shr"] * d["min"]).sum() / max(d["min"].sum(), 1e-9))), include_groups=False)
    prevteam = v.groupby("team_id").apply(lambda d: (d["shr"] * d["min"]).sum() / max(d["min"].sum(), 1e-9), include_groups=False)
    r = pd.read_parquet(roster_cur_path, columns=["athlete_id", "team_id"]); r["athlete_id"] = r["athlete_id"].astype(str); r["team_id"] = r["team_id"].astype(str)
    j = r.merge(pp, left_on="athlete_id", right_index=True, how="inner")
    out = {}
    for t, d in j.groupby("team_id"):
        if d["min"].sum() <= 0 or t not in prevteam.index:
            continue
        vr = float((d["shr"] * d["min"]).sum() / d["min"].sum())
        out[t] = dict(v_roster=vr, v_prev_team=float(prevteam[t]), delta=vr - float(prevteam[t]))
    return out


def eff_pace_predictions(rows):
    """walk-forward (weekly refit, prior games only) efficiency (pts/100 poss) and pace (poss/40) ridge -> game id -> (margin_eff, total_eff)."""
    def pseudo(kind):
        out = []
        for r in rows:
            if not r.get("poss40"):
                continue
            g = dict(r)
            poss = r["poss40"] * (40 + 5 * max(r["periods"] - 2, 0)) / 40
            if kind == "eff":
                g["hs"], g["as_"] = 100 * r["hs"] / poss, 100 * r["as_"] / poss
            else:
                g["hs"] = g["as_"] = r["poss40"]
            out.append(g)
        return out
    cfg = c2.Cfg(lam=0.5, rho=0.8, lam_no_prior=0.1, refit_days=7)
    starts = {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)}
    E = {g["id"]: (hp, ap) for g, hp, ap, _ in c2.walk_forward(pseudo("eff"), cfg, starts)}
    P = {g["id"]: (hp + ap) / 2 for g, hp, ap, _ in c2.walk_forward(pseudo("pace"), cfg, starts)}
    out = {}
    for i in E:
        if i in P:
            eh, ea = E[i]; pace = P[i]
            out[i] = ((eh - ea) * pace / 100, (eh + ea) * pace / 100)
    return out


def hb_early(rows):
    prev = [r for r in rows if r["season"] == 2025]; cur = [r for r in rows if r["season"] == 2026 and r["d"] < date(2025, 12, 15)]
    return {o["g"]["id"]: o["m"] for o in hb.walk(prev, cur, date(2025, 11, 3), tune=False)}
