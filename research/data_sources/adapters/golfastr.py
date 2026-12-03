"""golfastr release loaders (github.com/array-carpenter/golfastr, MIT package).

Only ESPN-derived columns are used.  golfastr's own pipeline adds ShotLink /
PGA Tour GraphQL derived data (tee_times, shots, course_setup, strokes_gained
releases, plus ``hole_order_source``/``win_prob*``/``wpa`` columns inside holes
files, which need ShotLink tee times).  The owner's rule bars pgatour.com
automated downloads, so those releases are never fetched and those columns
are dropped at load (EXCLUDED).

Leakage notes: ``position`` is the FINAL finishing position and ``field_avg`` /
``vs_field`` are same-round field statistics; they are kept in the loaded frame
for grading but never used by round_scores / prior_rounds (LEAKY).  ``skill_rating`` inside holes is golfastr's rating whose as-of
semantics are undocumented -> dropped.  Use per-round scores from PRIOR events
only (prior_rounds)."""
from __future__ import annotations
import pandas as pd
from ._base import REL, finish

D = REL / "array-carpenter_golfastr"
EXCLUDED = ["hole_order_source", "win_prob", "win_prob_before", "wpa"]           # ShotLink-derived
LEAKY = ["position", "field_avg", "vs_field", "skill_rating"]                     # post-hoc / undocumented as-of
EXCLUDED_RELEASES = ["shots", "tee_times", "course_setup", "strokes_gained"]


def load_holes(path):
    h = pd.read_parquet(path).drop(columns=EXCLUDED, errors="ignore")
    return finish(h, "golfastr_holes_espn", "PGA", None, "none")


def round_scores(holes, schedule=None):
    """Per player-event-round totals from ESPN hole scores (complete 18-hole rounds only)."""
    g = holes.groupby(["tournament_id", "tournament_name", "year", "player_id", "player_name", "round"])
    r = g.agg(holes=("hole", "nunique"), strokes=("score", "sum"), par=("par", "sum")).reset_index()
    r = r[r.holes == 18].copy()
    r["to_par"] = r.strokes - r.par
    if schedule is not None:
        r = r.merge(schedule[["event_id", "start_date"]].rename(columns={"event_id": "tournament_id"}), on="tournament_id", how="left")
    return r


def first_round_table(rounds):
    """Round-1 to-par and field-relative R1 score per player-event (grading / FRL research)."""
    r1 = rounds[rounds["round"] == 1].copy()
    r1["field_mean_r1"] = r1.groupby("tournament_id").to_par.transform("mean")
    r1["r1_vs_field"] = r1.to_par - r1.field_mean_r1
    r1["r1_rank"] = r1.groupby("tournament_id").to_par.rank(method="min")
    return r1


def prior_rounds(rounds, n=24):
    """Pre-event form: mean field-relative round score over the player's previous ``n`` rounds,
    using only events whose start_date is strictly earlier.  Requires start_date."""
    r = rounds.dropna(subset=["start_date"]).copy()
    r["vs_field"] = r.to_par - r.groupby(["tournament_id", "round"]).to_par.transform("mean")
    ev = r.groupby(["player_id", "tournament_id", "start_date"]).vs_field.apply(list).reset_index().sort_values(["player_id", "start_date"])
    out = []
    for pid, g in ev.groupby("player_id"):
        hist = []
        for _, row in g.iterrows():
            last = hist[-n:]
            out.append(dict(player_id=pid, tournament_id=row.tournament_id, start_date=row.start_date,
                            prior_rounds=len(last), prior_vs_field=(sum(last) / len(last)) if last else None))
            hist.extend(row.vs_field)
    return pd.DataFrame(out)
