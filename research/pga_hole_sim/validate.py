"""Walk-forward scoring of the PGA challenger against simple baselines. PAPER / 0u, no odds used.

For each event in time order: fit skills on events that ended before it started, simulate it, and compare
with what happened. Real results are turned into one GolfDraws row, so they settle through exactly the
same code as the simulations. Baselines on the same rows:
  uniform  every golfer in the field is equal;
  raw      shrunk average score against the field, with no field-strength adjustment, decay or form.

Input tables (see DATA_REQUIREMENT.md): rounds, events, results.
    OPENBLAS_NUM_THREADS=1 python -m research.pga_hole_sim.validate --synthetic normal --out DIR
    OPENBLAS_NUM_THREADS=1 python -m research.pga_hole_sim.validate --rounds r.csv --events e.csv \
        --results s.csv --tune-from 2015-01-01 --holdout-from 2022-01-01 --out DIR
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from research.pga_hole_sim import pricing as px
from research.pga_hole_sim.engine import (COMPLETED, NOT_STARTED, STARTED, UNOFFICIAL, Cut, Event, GolfDraws,
                                          Golfer, simulate_event, standard_course)
from research.pga_hole_sim.skill import Params, check_rounds, fit, golfers
from research.shared_bootstrap import mean_difference
from sportsedge.sim.evaluate import score_binary

STATUSES = ("FINISHED", "CUT", "MDF", "WD", "DQ")
MARKETS = ("MAKE_CUT", "TOP_20", "TOP_20_INC_TIES", "MATCHUP", "R1_SCORE_OVER")
EPS = 1e-4


def _ll(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def cuts_of(ev):
    """The event's own cut rule. A blank rule is refused: a no-cut event says cut_after = 0."""
    if pd.isna(ev.cut_after):
        raise ValueError(f"CUT_RULE_MISSING:{ev.event_id}")
    if int(ev.cut_after) == 0:
        return ()
    return (Cut(int(ev.cut_after), int(ev.cut_top), None if pd.isna(ev.cut_within) else int(ev.cut_within)),)


def actual_draws(rounds, results, ev):
    """One real event as a single GolfDraws row."""
    s = rounds.pivot(index="player_id", columns="round", values="strokes")
    status = results.set_index("player_id")["status"]
    if not status.isin(STATUSES).all() or not status.index.is_unique or set(s.index) - set(status.index):
        raise ValueError(f"RESULTS_DO_NOT_MATCH_ROUNDS:{ev.event_id}")
    R = int(ev.rounds)
    s = s.reindex(index=sorted(status.index), columns=range(1, R + 1))
    fin = status[status == "FINISHED"].index
    if s.loc[fin].isna().any().any():
        raise ValueError(f"FINISHER_MISSING_A_ROUND:{ev.event_id}")
    total = s.loc[fin].sum(axis=1)
    d = GolfDraws(sport="PGA", event_id=str(ev.event_id), n=1, seed=0, model_version="ACTUAL",
                  asof_utc=str(ev.event_end), inputs_sha256="0" * 64)
    cuts = cuts_of(ev)
    d.rounds, d.has_cut, d.player_ids = R, bool(cuts), tuple(s.index)
    for p in s.index:
        done = [not pd.isna(x) for x in s.loc[p]]
        n = sum(done)
        for r in range(R):
            state = COMPLETED if done[r] else STARTED if r == n and status[p] in ("WD", "DQ") else NOT_STARTED
            d.add(p, "ROUND_STATE", [state], f"R{r + 1}")
            d.add(p, "STROKES", [int(s.loc[p, r + 1]) if done[r] else 0], f"R{r + 1}")
        d.add(p, "STROKES", [int(s.loc[p].fillna(0).sum())]).add(p, "ROUNDS", [n]).add(p, "STARTED", [1])
        ok = p in total.index
        d.add(p, "FINISH", [1 + int((total < total[p]).sum()) if ok else UNOFFICIAL + 1])
        d.add(p, "FINISH_TIES", [int((total == total[p]).sum()) if ok else 1])
        if cuts:
            d.add(p, "MADE_CUT", [int(_made_cut(s, status, p, cuts[0].after_round))])
    return d


def _made_cut(s, status, p, after):
    """WD or DQ after exactly the cut round: read from the golfers whose cut status is known, never guessed."""
    n = int(s.loc[p].notna().sum())
    if status[p] in ("FINISHED", "MDF") or n > after:
        return True
    if status[p] == "CUT" or n < after:
        return False
    total = s[list(range(1, after + 1))].sum(axis=1, skipna=False)
    made = total[(status.reindex(s.index).isin(("FINISHED", "MDF"))) | (s.notna().sum(axis=1) > after)]
    out = total[status.reindex(s.index) == "CUT"]
    if len(made) and total[p] <= made.max():
        return True
    if len(out) and total[p] >= out.min():
        return False
    raise ValueError(f"CUT_STATUS_UNKNOWN:{p}")


def raw_golfers(history, as_of, field, f):
    """Baseline skills: shrunk average score against the event-round field average, nothing else."""
    h = history[history["event_end"] < pd.Timestamp(as_of)]
    gap = h.groupby(["event_id", "round"])["strokes"].transform("mean") - h["strokes"]
    g = gap.groupby(h["player_id"]).agg(["sum", "size"])
    k = (f.round_sd / f.skill_sd) ** 2
    out = []
    for p in field:
        tot, n = (g.loc[p, "sum"], g.loc[p, "size"]) if p in g.index else (0.0, 0)
        out.append(Golfer(p, float(tot / (n + k)), f.round_sd, f.round_sd / math.sqrt(n + k)))
    return out


def _event_codes(d, pairs, line):
    out = {}
    for p in d.player_ids:
        if d.has_cut:
            out["MAKE_CUT", p] = px.cut_codes(d, p)
        out["TOP_20", p] = px.top_k_codes(d, p, 20)
        out["TOP_20_INC_TIES", p] = px.top_k_codes(d, p, 20, inc_ties=True)
        out["R1_SCORE_OVER", p] = px.round_ou_codes(d, p, "STROKES", "R1", "OVER", line)
    for a, b in pairs:
        out["MATCHUP", a] = px.matchup_codes(d, a, b)
    return out


def _fair(code):
    act = code >= 0
    return float(code[act].mean()) if act.any() else None


def walk_forward(rounds, events, results, event_ids, params=Params(), *, n=2000, seed=11, truth=None,
                 baselines=True):
    """One row per event, market and golfer (matchups: per pair) with p, baseline p and outcome y."""
    rounds = check_rounds(rounds)
    events = events.assign(event_start=pd.to_datetime(events["event_start"]),
                           event_end=pd.to_datetime(events["event_end"]))
    if not events["event_id"].is_unique or (events["event_start"] > events["event_end"]).any():
        raise ValueError("INVALID_EVENTS")
    rows = []
    for ev in events[events["event_id"].isin(set(event_ids))].sort_values("event_start").itertuples():
        mine, res = rounds[rounds["event_id"] == ev.event_id], results[results["event_id"] == ev.event_id]
        field = sorted(res["player_id"])
        f = fit(rounds, ev.event_start, params, checked=True)
        mean = f.course_mean.get(ev.course_id, f.mean_strokes)
        p3, p5 = int(getattr(ev, "par3_holes", 4)), int(getattr(ev, "par5_holes", 4))
        spec = Event(str(ev.event_id), standard_course(p3, p5, mean - (72 - p3 + p5)), cuts_of(ev), rounds=int(ev.rounds),
                     common_sd=f.common_sd, wave_sd=f.wave_sd or 0.0, week_sd=f.week_sd)
        waves = None
        if "wave" in mine:
            w = mine[mine["round"] <= 2].pivot(index="player_id", columns="round", values="wave").reindex(columns=[1, 2])
            waves = {p: (*(0 if pd.isna(x) else int(x) for x in r), 0, 0) for p, r in zip(w.index, w.to_numpy())}
        model, unseen = golfers(f, field, ev.course_id, waves=waves)
        # matchup pairs come from a hash of event and golfer, so no result or price can steer them
        order = sorted(field, key=lambda p: hashlib.sha256(f"{ev.event_id}|{p}".encode()).hexdigest())
        pairs = list(zip(order[::2], order[1::2]))
        line = math.floor(mean) + .5
        fields = {"p": model}
        if baselines:
            fields["p_uniform"] = [Golfer(p, 0.0, f.round_sd) for p in field]
            fields["p_raw"] = raw_golfers(rounds, ev.event_start, field, f)
        if truth is not None:
            t = truth[truth["event_id"] == ev.event_id].set_index("player_id")
            fields["p_oracle"] = [Golfer(p, float(t.loc[p, "skill"] + t.loc[p, "course_effect"]),
                                         float(t.loc[p, "round_sd"])) for p in field]
        codes = {k: _event_codes(simulate_event(spec, g, n=n, seed=seed, asof_utc=str(ev.event_start),
                                                count_players=()), pairs, line) for k, g in fields.items()}
        actual = _event_codes(actual_draws(mine, res, ev), pairs, line)
        for key in codes["p"]:
            y = float(actual[key][0])
            rows.append({"event_id": ev.event_id, "event_start": ev.event_start, "market": key[0],
                         "player_id": key[1], "unseen": key[1] in unseen, "y": y if y >= 0 else None,
                         **{k: _fair(c[key]) for k, c in codes.items()}})
    return pd.DataFrame(rows)


def calibration_slope(p, y):
    """Logistic recalibration (intercept, slope); slope 1 and intercept 0 are perfect."""
    x = np.log(np.clip(p, EPS, 1 - EPS) / (1 - np.clip(p, EPS, 1 - EPS)))
    X, b = np.stack([np.ones_like(x), x], 1), np.array([0.0, 1.0])
    for _ in range(50):
        q = 1 / (1 + np.exp(-X @ b))
        step = np.linalg.solve(X.T @ (X * (q * (1 - q))[:, None]) + 1e-9 * np.eye(2), X.T @ (y - q))
        b = b + step
        if np.abs(step).max() < 1e-9:
            break
    return float(b[0]), float(b[1])


def summarize(rows, *, reps=2000):
    out = {}
    others = [c for c in ("p_uniform", "p_raw", "p_oracle") if c in rows]
    for m, g in rows.dropna(subset=["y", "p"]).groupby("market"):
        r = {"n": len(g), "events": int(g["event_id"].nunique()), "log_loss": float(_ll(g["p"], g["y"]).mean()),
             "brier": float(((g["p"] - g["y"]) ** 2).mean()), "mean_p": float(g["p"].mean()),
             "mean_y": float(g["y"].mean())}
        r["cal_intercept"], r["cal_slope"] = calibration_slope(g["p"].to_numpy(), g["y"].to_numpy())
        for c in others:
            diff = _ll(g["p"], g["y"]) - _ll(g[c], g["y"])
            r["vs_" + c[2:]] = mean_difference({k: list(v) for k, v in diff.groupby(g["event_id"])}, reps=reps,
                                               block_unit="event_id")
        if g["y"].isin((0, 1)).all():
            r["buckets"] = score_binary([{"p": p, "won": bool(y), "event_id": e} for p, y, e in
                                         zip(g["p"], g["y"], g["event_id"])], block="event_id")["calibration"]
        out[m] = r
    return out


def tune(rounds, events, results, event_ids, grid, *, n=1000, seed=11):
    """Lowest mean of the MAKE_CUT and MATCHUP log losses. Use tuning events only, never the holdout."""
    table = []
    for combo in itertools.product(*grid.values()):
        kw = dict(zip(grid, combo))
        s = walk_forward(rounds, events, results, event_ids, Params(**kw), n=n, seed=seed, baselines=False)
        s = s.dropna(subset=["y", "p"])
        ll = _ll(s["p"], s["y"]).groupby(s["market"]).mean()
        table.append({**kw, "score": float((ll.get("MAKE_CUT", np.nan) + ll["MATCHUP"]) / 2)})
    return min(table, key=lambda r: r["score"]), table


# form_sd = 0 is not offered: it says a golfer's level now is exactly the long-run average, and skill errors
# then ran 1.2 to 1.5 times the stated uncertainty (RESULTS_synthetic.md).
GRID = {"half_life": (180.0, 365.0, 730.0), "form_sd": (.35,), "course_sd": (0.0, .25)}


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--synthetic", choices=("normal", "holes"))
    for k in ("rounds", "events", "results", "tune-from", "holdout-from"):
        a.add_argument("--" + k)
    a.add_argument("--out", required=True)
    a.add_argument("--n", type=int, default=2000)
    a.add_argument("--seed", type=int, default=20261226)
    a = a.parse_args(argv)
    truth, label = None, "REAL_DATA_PAPER_0U_UNVALIDATED"
    if a.synthetic:
        from research.pga_hole_sim.synthetic import LABEL as label, seasons
        rounds, events, results, truth = seasons(mode=a.synthetic, seed=a.seed)
        ids = list(events.sort_values("event_start")["event_id"])
        tune_ids, hold = ids[45:60:3], ids[60:]
    else:
        rounds, events, results = (pd.read_csv(p) for p in (a.rounds, a.events, a.results))
        start = pd.to_datetime(events["event_start"])
        lo, hi = pd.Timestamp(a.tune_from), pd.Timestamp(a.holdout_from)
        tune_ids = list(events[(start >= lo) & (start < hi)]["event_id"])
        hold = list(events[start >= hi]["event_id"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    best, table = tune(rounds, events, results, tune_ids, GRID)
    params = Params(**{k: v for k, v in best.items() if k != "score"})
    rows = walk_forward(rounds, events, results, hold, params, n=a.n, seed=a.seed, truth=truth)
    tag = "SYNTHETIC_" + a.synthetic if a.synthetic else "holdout"
    rows.to_csv(out / f"{tag}_rows.csv.gz", index=False)
    summary = {"label": label, "tuned": best, "grid": table, "tune_events": len(tune_ids), "holdout_events": len(hold),
               "markets": summarize(rows)}
    if truth is not None:
        last = pd.Timestamp(events["event_end"].max()) + pd.Timedelta(days=1)
        f = fit(rounds, last, params)
        t = truth.groupby("player_id").last().join(f.skill, rsuffix="_fit")
        err = t["skill_fit"] + t["form"] - t["skill"]
        summary["recovery"] = {
            "corr": float(np.corrcoef(t["skill"], t["skill_fit"] + t["form"])[0, 1]), "rmse": float(err.std()),
            "z_sd": float((err / np.sqrt(t["skill_var"] + t["form_var"])).std()), "round_sd": f.round_sd,
            "round_sd_true_mean": float(t["round_sd"].mean()),
            "round_sd_corr": float(np.corrcoef(t["round_sd"], t["round_sd_fit"])[0, 1]),
            "week_sd": f.week_sd, "common_sd": f.common_sd, "wave_sd": f.wave_sd}
    (out / f"{tag}_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
