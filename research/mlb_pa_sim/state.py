"""One saved state per day, so a game does not need a walk through six seasons. PAPER / 0u, research only.

    python -m research.mlb_pa_sim.state --data DIR --through 2026-09-19 --out INPUTS/state.npz

A state holds what forecast.Walk knows once every game finished up to and including `through` is in, plus
the season's fitted tables (seasons before it only). It is valid for games on the next day and no other:
load() gives the cut-off and adapter.py refuses the rest. Plain arrays, read without pickle.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import fields, replace
import hashlib
import json
import os

import numpy as np
import pandas as pd

from . import fit, forecast, frame, quality, sim

SCHEMA = "mlb-pa-sim-state-v1"
HERE = os.path.dirname(os.path.abspath(__file__))
RAW = ("mlb_pbp", "mlb_runners", "mlb_statcast", "mlb_schedule", "mlb_officials")
Q_KEYS = [(w, t) for w in ("pit", "bat") for t in (quality.FAST, quality.SLOW)]


class StateError(ValueError):
    """The data or the state file cannot be used. The message is a plain code."""


def iso(day):
    return str(np.datetime64(int(day), "D"))


def day(text):
    return int(np.datetime64(text, "D").astype(int))


def check_data(data, season, through):
    """The season files must hold every game up to `through`, finished, and the tables must be built from them."""
    s = pd.read_parquet(os.path.join(data, f"mlb_schedule_{season}.parquet"))
    if s.game_date.max() < through:
        raise StateError(f"SCHEDULE_ENDS_{s.game_date.max()}_BEFORE_{through}")
    s = s[s.game_type.isin(list("RFDLW")) & (s.game_date <= through)]
    if len(s) == 0:
        raise StateError("NO_GAME_THIS_SEASON_YET")
    s = s[~s.detailed_state.str.startswith("Suspended")]       # unfinished for days or months; in no derived table until resumed
    if (s.abstract_state != "Final").any():
        raise StateError(f"RESULTS_NOT_FINAL:{int((s.abstract_state != 'Final').sum())}_GAMES")
    have = set(pd.read_parquet(os.path.join(data, "derived", f"games_{season}.parquet"), columns=["game_pk"]).game_pk)
    lost = set(s.game_pk[s.detailed_state.isin(["Final", "Completed Early"])]) - have
    if lost:
        raise StateError(f"DERIVED_TABLES_BEHIND:{len(lost)}_GAMES")


def walk(fr, tables, beta, *, rate_cfg=None, league_tau=80.0, drop=("slot",), daily=None, coef=None):
    """forecast.Walk after every finished day of the frame."""
    sz = {k: v for k, v in frame.sizes(fr).items() if k not in drop}
    W = forecast.Walk(fr.code, sz, beta, rate_cfg=rate_cfg, league_tau=league_tau, daily=daily, coef=coef)
    for x in forecast.days_of(fr):
        W.finished(*x)
    return W


def build(data, season, through):
    """(Walk, tables, meta) from the season files; everything fitted comes from earlier seasons."""
    check_data(data, season, through)
    last = day(through)
    fr = frame.load(data, range(2021, season + 1), through=last)
    cfg = json.load(open(os.path.join(HERE, "rates_config.json")))
    kw = dict(rate_cfg=cfg["cfg"], league_tau=cfg["league_tau"])
    tables, beta = forecast.fitted_parts(fr, season)
    daily = quality.load_daily(data, range(2021, season + 1), fr.code["player"])
    walked = forecast.pa_walk(fr, daily, **kw)
    coef = forecast.residual_coef(walked, season)
    tables = replace(tables, form=forecast.spread(walked, coef, season))
    W = walk(fr, tables, beta, daily=daily, coef=coef, **kw)
    W.Q.to(last + 1)
    ends = pd.read_parquet(os.path.join(data, f"mlb_pbp_{season}.parquet"), columns=["game_pk", "end_time"])
    asof = ends.end_time[ends.game_pk.isin(fr.games.game_pk)].max()
    r = fr.games[fr.games.season == season].drop_duplicates("home_team_id")
    files = [f"{n}_{y}.parquet" for y in range(2021, season + 1) for n in RAW]
    sha = lambda f: hashlib.sha256(open(os.path.join(data, f), "rb").read()).hexdigest()
    return W, tables, {"season": season, "through": through, "asof_utc": pd.Timestamp(asof).isoformat().replace("+00:00", "Z"),
                       "teams": {str(int(k)): v for k, v in zip(r.home_team_id, r.home_team_name)},
                       "rate_cfg": cfg["cfg"], "league_tau": cfg["league_tau"], "sources": {f: sha(f) for f in files}}


def save(path, W, tables, meta):
    a = {"LO": W.R.LO, "hands_bat": W.H.bat, "hands_thr": W.H.thr, "beta": np.asarray(W.beta)}
    for k, f in W.R.fam.items():
        a["O_" + k], a["E_" + k] = f.O, f.E
    for k, c in W.code.items():
        a["code_" + k] = c.vals
    log = W.U.log
    a["use_id"], a["use_n"] = np.array(list(log), np.int64), np.array([len(v) for v in log.values()], np.int64)
    a["use_rows"] = np.array([x for v in log.values() for x in v], float).reshape(-1, 5)
    a["use_team"] = np.array(list(W.U.team.items()), np.int64).reshape(-1, 2)       # order matters: it is the bullpen order
    if W.Q is not None:
        a["coef"] = W.coef
        for w, t in Q_KEYS:
            a[f"Q_{w}_{t:g}"] = W.Q.S[w, t]
        meta = {**meta, "q_cols": {w: list(W.Q.daily[w][1]) for w in ("pit", "bat")}}
    for f in fields(sim.Tables):
        a["T_" + f.name] = np.asarray(getattr(tables, f.name))
    meta = {**meta, "schema": SCHEMA, "model": sim.MODEL_VERSION, "families": list(W.R.fam), "rate_day": W.R.day}
    a["meta"] = np.array(json.dumps(meta, sort_keys=True))
    tmp = str(path) + ".tmp.npz"
    np.savez_compressed(tmp, **a)
    os.replace(tmp, path)


def load(path):
    """(Walk, tables, meta), or StateError."""
    try:
        with np.load(path, allow_pickle=False) as z:
            a = {k: z[k] for k in z.files}
        meta = json.loads(str(a["meta"]))
    except FileNotFoundError:
        raise StateError("STATE_FILE_MISSING") from None
    except Exception:
        raise StateError("STATE_FILE_UNREADABLE") from None
    if (meta.get("schema"), meta.get("model")) != (SCHEMA, sim.MODEL_VERSION):
        raise StateError("STATE_OF_ANOTHER_MODEL_VERSION")
    code = {}
    for k in ("player", "park", "ump", "team"):
        code[k] = frame.Coder([0])
        code[k].vals = a["code_" + k]
    sz = {k: len(a["O_" + k]) for k in meta["families"]}
    daily = {w: ({}, {c: i for i, c in enumerate(v)}) for w, v in meta.get("q_cols", {}).items()} or None
    W = forecast.Walk(code, sz, a["beta"], rate_cfg=meta["rate_cfg"], league_tau=meta["league_tau"], daily=daily, coef=a.get("coef"))
    for k, f in W.R.fam.items():
        f.O, f.E = a["O_" + k], a["E_" + k]
    W.R.LO, W.R.day = a["LO"], meta["rate_day"]
    W.H.bat, W.H.thr = a["hands_bat"], a["hands_thr"]
    rows = iter(a["use_rows"])
    for p, n in zip(a["use_id"], a["use_n"]):
        W.U.log[int(p)] = deque(((int(d), v, bool(s), int(c), int(b)) for d, v, s, c, b in (next(rows) for _ in range(n))), maxlen=40)
    W.U.team = {int(p): int(t) for p, t in a["use_team"]}
    if W.Q is not None:
        for w, t in Q_KEYS:
            W.Q.S[w, t] = a[f"Q_{w}_{t:g}"]
    t = {f.name: a["T_" + f.name] for f in fields(sim.Tables)}
    return W, sim.Tables(**{**t, "unearned": float(t["unearned"])}), meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--through", required=True, help="last finished day to include, YYYY-MM-DD")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        W, tables, meta = build(a.data, int(a.through[:4]), iso(day(a.through)))
    except StateError as e:
        raise SystemExit("BLOCKED:" + str(e))
    save(a.out, W, tables, meta)
    print(json.dumps({"through": meta["through"], "asof_utc": meta["asof_utc"], "bytes": os.path.getsize(a.out)}))


if __name__ == "__main__":
    main()
