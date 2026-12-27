"""Local ETL for the MLB plate-appearance challenger. PAPER / 0u, research only.

Reads the SportsDataverse `mlb_pbp`, `mlb_runners`, `mlb_statcast` and `mlb_schedules` season parquet
files (never committed) and writes one row per plate appearance plus one row per game.

    python -m research.mlb_pa_sim.etl --data DIR --seasons 2021 2022 ...

Bases are a bit mask (1 = first, 2 = second, 4 = third). A "move code" packs where the batter and each
runner ended: 0 out, 1-3 base, 4 scored, 5 nobody there.
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

CLASSES = ("K", "BB", "HBP", "1B", "2B", "3B", "HR", "GO", "AO")
K, BB, HBP, S1, D2, T3, HR, GO, AO = range(9)
NO_PA = -1          # inning ended on the bases, the batter comes up again
ABSENT = 5
_FIXED = {"strikeout": K, "strikeout_double_play": K, "strikeout_triple_play": K, "walk": BB, "intent_walk": BB,
          "hit_by_pitch": HBP, "catcher_interf": HBP, "single": S1, "double": D2, "triple": T3, "home_run": HR,
          "sac_bunt": GO, "sac_bunt_double_play": GO, "grounded_into_double_play": GO,
          "sac_fly": AO, "sac_fly_double_play": AO}
_BATTED_OUT = ("field_out", "force_out", "field_error", "fielders_choice", "fielders_choice_out", "double_play",
               "triple_play", "fan_interference", "batter_interference", "other_out")
_BASE = {"1B": 1, "2B": 2, "3B": 3, "score": 4, "4B": 4}


def outcome_class(event_type, bb_type):
    if event_type in _FIXED:
        return _FIXED[event_type]
    if event_type in _BATTED_OUT:
        if event_type == "other_out" and bb_type is None:
            return NO_PA
        return GO if bb_type in ("ground_ball", None) else AO
    return NO_PA


def pack(batter, r1=ABSENT, r2=ABSENT, r3=ABSENT):
    return batter + 6 * r1 + 36 * r2 + 216 * r3


def unpack(code):
    return code % 6, code // 6 % 6, code // 36 % 6, code // 216 % 6


def apply_moves(code):
    """(bases after, outs, runs) of a packed move code."""
    base = outs = runs = 0
    for d in unpack(code):
        if d == 0:
            outs += 1
        elif d == 4:
            runs += 1
        elif d in (1, 2, 3):
            base |= 1 << (d - 1)
    return base, outs, runs


def _stay(mask):
    return [i if mask >> (i - 1) & 1 else ABSENT for i in (1, 2, 3)]


def _dest(rows):
    """Follow one runner's segments: (start, end) with None start = batter, end 0 = out."""
    ends = {e for _, e in rows}
    start = next((s for s, _ in rows if s not in ends), rows[0][0])
    at, seen = start, 0
    nxt = dict(rows)
    while at in nxt and seen < 5:
        at = nxt.pop(at)
        seen += 1
        if at in (0, 4):
            break
    return start, at


def game_moves(pa, runners):
    """pa: list of dicts of one game in order. runners: {at_bat_index: [(runner, start, end, terminal)]}.

    Adds base0/outs0 (at the start of the PA), mid (packed runner moves before the last pitch),
    base1/outs1 (when the PA ended) and move (packed moves on the terminal play).
    """
    half, base, outs = None, 0, 0
    for p in pa:
        h = (p["inning"], p["top"])
        if h != half:
            half, base, outs = h, 0, 0
            if p["extra_runner"]:
                base = 2
        rows = runners.get(p["idx"], [])
        p["base0"], p["outs0"] = base, outs
        for terminal in (False, True):
            chains = {}
            for r, s, e, t in rows:
                if t == terminal:
                    chains.setdefault(r, []).append((s, e))
            moves, batter = _stay(base), ABSENT
            for c in chains.values():
                s, e = _dest(c)
                if s is None:
                    batter = e
                elif 1 <= s <= 3:
                    moves[s - 1] = e
            code = pack(batter, *moves)
            base, o, runs = apply_moves(code)
            if terminal:
                p["move"] = code
            else:
                p["mid"], p["base1"] = code, base
                p["outs1"] = min(outs + o, 3)
            outs = min(outs + o, 3)
            p["runs_mid" if not terminal else "runs"] = runs
        p["outs2"] = outs
        base = p["post_base"] if outs < 3 else 0     # trust the feed's bases for the next batter
    return pa


STAT = ["game_pk", "at_bat_number", "pitch_number", "stand", "p_throws", "launch_speed", "launch_angle", "bb_type",
        "hc_x", "hc_y", "fielder_2", "estimated_ba_using_speedangle", "estimated_slg_using_speedangle",
        "estimated_woba_using_speedangle"]


def charged(run):
    """Earned (er) and all (r) runs charged to each pitcher."""
    d = run[run.is_scoring_event.astype(bool)].drop_duplicates(["game_pk", "at_bat_index", "runner_id"])
    d = d.assign(er=d.earned.astype(bool)).groupby(["game_pk", "responsible_pitcher_id"]).er.agg(["sum", "size"])
    return d.reset_index().rename(columns={"responsible_pitcher_id": "pitcher", "sum": "er", "size": "r"})


def played_games(sched):
    """One schedule row per finished game, dated the day it began.

    A resumed game is listed under both days with its final score; the earlier row is the one a forecast was
    due for. Postponed rows are not finished, so a make-up game keeps the day it was played."""
    s = sched[sched.detailed_state.isin(["Final", "Completed Early"])]
    return s.sort_values("game_date", kind="stable").drop_duplicates("game_pk", keep="first")


def build(data, season):
    f = lambda n: os.path.join(data, f"{n}_{season}.parquet")
    sched = played_games(pd.read_parquet(f("mlb_schedule")))
    pbp = pd.read_parquet(f("mlb_pbp"))
    pbp = pbp[pbp.game_type.isin(list("RFDLW")) & pbp.game_pk.isin(sched.game_pk)]
    pbp = pbp.sort_values(["game_pk", "at_bat_index"]).reset_index(drop=True)
    st = pd.read_parquet(f("mlb_statcast"), columns=STAT).sort_values(["game_pk", "at_bat_number", "pitch_number"])
    g = st.groupby(["game_pk", "at_bat_number"], sort=False)
    last = g.last()                      # last non-null value inside the PA
    end = st.drop_duplicates(["game_pk", "at_bat_number"], keep="last").set_index(["game_pk", "at_bat_number"])
    for c in ("launch_speed", "launch_angle", "bb_type", "hc_x", "hc_y", "estimated_ba_using_speedangle",
              "estimated_slg_using_speedangle", "estimated_woba_using_speedangle"):
        last[c] = end[c]                 # batted-ball fields only from the final pitch
    last["npitch"] = g.size()
    last = last.drop(columns="pitch_number").reset_index()
    last["at_bat_index"] = last.at_bat_number - 1
    pbp = pbp.merge(last.drop(columns="at_bat_number"), on=["game_pk", "at_bat_index"], how="left")

    run = pd.read_parquet(f("mlb_runners"))
    run = run[run.game_pk.isin(set(pbp.game_pk))]
    ev = pbp[["game_pk", "at_bat_index", "event_type"]].rename(columns={"event_type": "pa_event"})
    run = run.merge(ev, on=["game_pk", "at_bat_index"], how="inner")
    by_game = {}
    for gm, ab, rid, s, e, out, et, pe in zip(
            run.game_pk, run.at_bat_index, run.runner_id, run.start_base, run.end_base, run.is_out,
            run.event_type, run.pa_event):
        s = _BASE.get(s) if isinstance(s, str) else None
        e = 0 if out else _BASE.get(e, 0) if isinstance(e, str) else None
        if e is None:
            continue
        by_game.setdefault(gm, {}).setdefault(ab, []).append((rid, s, e, et == pe or s is None))
    season_type = dict(zip(sched.game_pk, sched.game_type))
    out = []
    cols = ["game_pk", "at_bat_index", "inning", "half_inning", "batter_id", "pitcher_id", "event_type", "rbi",
            "away_score", "home_score", "post_on_first_id", "post_on_second_id", "post_on_third_id", "bb_type"]
    recs = []
    for r in pbp[cols].itertuples(index=False):
        bb = r.bb_type if isinstance(r.bb_type, str) else None
        recs.append({"game_pk": r.game_pk, "idx": r.at_bat_index, "inning": r.inning, "top": r.half_inning == "top",
                     "batter": r.batter_id, "pitcher": r.pitcher_id, "event": r.event_type,
                     "cls": outcome_class(r.event_type, bb), "rbi": r.rbi, "away_post": r.away_score,
                     "home_post": r.home_score, "err": r.event_type == "field_error",
                     "extra_runner": r.inning > 9 and season_type[r.game_pk] == "R",
                     "post_base": (r.post_on_first_id == r.post_on_first_id) + 2 * (
                         r.post_on_second_id == r.post_on_second_id) + 4 * (r.post_on_third_id == r.post_on_third_id)})
    by = {}
    for p in recs:
        by.setdefault(p["game_pk"], []).append(p)
    for gm, pas in by.items():
        game_moves(pas, by_game.get(gm, {}))
        n, starter = {True: 0, False: 0}, {}
        a = h = 0
        for p in pas:
            t = p["top"]
            p["slot"] = n[t] % 9
            p["team_pa"] = n[t]
            n[t] += p["cls"] != NO_PA
            starter.setdefault(t, p["pitcher"])
            p["is_sp"] = p["pitcher"] == starter[t]
            p["bat_lead"] = (a - h) if t else (h - a)       # before the PA, batting side's view
            a, h = p["away_post"], p["home_post"]
        out += pas
    pa = pd.DataFrame(out).sort_values(["game_pk", "idx"]).reset_index(drop=True)
    for c in ("stand", "p_throws", "npitch", "launch_speed", "launch_angle", "hc_x", "hc_y", "fielder_2",
              "estimated_ba_using_speedangle", "estimated_slg_using_speedangle", "estimated_woba_using_speedangle"):
        pa[c] = pbp[c].to_numpy()
    fin = pd.to_datetime(pbp.groupby("game_pk").end_time.max(), utc=True, format="ISO8601")
    # Feed day on which the game was finished (US evening games end after midnight UTC).
    fin = (fin - pd.Timedelta(hours=11)).dt.strftime("%Y-%m-%d")
    games = sched[sched.game_pk.isin(by)].copy()
    games["final_date"] = games.game_pk.map(fin)
    er = charged(run)
    scored = run[run.end_base.eq("score") & ~run.is_out.astype(bool)].drop_duplicates(
        ["game_pk", "at_bat_index", "runner_id"])
    scored = scored.groupby(["game_pk", "runner_id"]).size().rename("runs").reset_index()
    pa["season"] = season
    return pa, games, er, scored


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", required=True)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.data, "derived"), exist_ok=True)
    for y in a.seasons:
        for name, df in zip(("pa", "games", "er", "scored"), build(a.data, y)):
            df.to_parquet(os.path.join(a.data, "derived", f"{name}_{y}.parquet"), index=False)
        print(y, "ok", flush=True)


if __name__ == "__main__":
    main()
