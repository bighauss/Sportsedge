"""Board runner adapter for the hole-by-hole golf simulator. CHALLENGER, PAPER / 0u, never run on real golf data.

`inputs` is a folder with two files already on disk; nothing is downloaded and no price is read:
  event.json   see load_event(): field, first-round tee times, pars, cut rule, playoff rule, withdrawal rates;
  rounds.csv   round-score history, columns of skill.COLUMNS plus optional `wave`.

Every rule the engine needs is event data. A missing one is refused by name, never filled with the usual
rule. Forecasts are made before the first tee shot only: the runner's one start time is the first tee time,
so a price for a later round quoted during the event is refused as late.

`synthetic` in event.json must be true or false. Made-up inputs run under ENGINE_SYNTHETIC only, which the
forecast report leaves out unless asked; ENGINE refuses them. No permitted real source exists yet
(DATA_REQUIREMENT.md), so ENGINE has nothing to run on today.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from functools import partial
import json
import math
from pathlib import Path

import pandas as pd

from research.pga_hole_sim import skill
from research.pga_hole_sim.engine import ASSUMED_BASE, REL, Cut, Event, simulate_event
from research.pga_hole_sim.pricing import board_settler
from sportsedge.data.entities import person
from sportsedge.sim.draws import NoModel
from sportsedge.sim.engines import Engine

SCHEMA = "pga-hole-sim-event-v1"
START_SLACK = timedelta(minutes=30)
FIELD_MAX_AGE, HISTORY_MAX_AGE = timedelta(days=7), timedelta(days=75)     # 75 days covers the winter break
MAX_UNSEEN = .25                       # share of the field without a single past round


def _no(why):
    raise NoModel("NO_MODEL:" + why)


def _need(ok, why):
    if not ok:
        _no(why)


def _utc(text, code):
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        t = None
    return t if t is not None and t.tzinfo is not None else _no(code)


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def _rate(doc, key):
    x = doc.get(key)
    _need(type(x) in (int, float) and 0 <= x <= .5, key.upper() + "_REQUIRED")        # 0 is allowed, silence is not
    return float(x)


def load_event(folder):
    """event.json, checked:
    {"schema", "synthetic": bool, "source", "event_id", "course_id", "start_utc" (first tee time), "captured_utc",
     "history_source", "history_captured_utc", "pars": [18], "hole_over_par": [18] or null,
     "rounds": 1-4, "cuts": [{"after_round", "top", "within" or null}] ([] = no cut),
     "playoff": {"format": "SUDDEN_DEATH", "hole": 1-18}, "p_no_start", "p_wd_round",
     "field": [{"player_id", "name", "tee_utc": {"R1", "R2"} or null (not announced)}]}"""
    path = Path(folder) / "event.json"
    _need(path.is_file(), "EVENT_FILE_MISSING")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda _: 1 / 0)
        ok = isinstance(doc, dict) and doc.get("schema") == SCHEMA
    except (ValueError, ZeroDivisionError):
        ok = False
    _need(ok, "EVENT_FILE_UNREADABLE")
    _need(type(doc.get("synthetic")) is bool, "SYNTHETIC_TRUE_OR_FALSE_REQUIRED")
    for k in ("event_id", "course_id", "source", "history_source"):
        _need(_text(doc.get(k)), k.upper() + "_REQUIRED")
    field = doc.get("field")
    _need(isinstance(field, list) and len(field) >= 2 and all(isinstance(g, dict) and _text(g.get("player_id")) and
                                                               _text(g.get("name")) for g in field), "FIELD_REQUIRED")
    pars = doc.get("pars")
    _need(isinstance(pars, list) and len(pars) == 18 and all(type(p) is int and p in ASSUMED_BASE for p in pars), "PARS_REQUIRED_18")
    _need(len({g["player_id"] for g in field}) == len(field), "DUPLICATE_PLAYER")
    return doc


def golfer_ids(doc):
    """{name key: player id} for names only one golfer of the field has."""
    n = Counter(person(g["name"]) for g in doc["field"])
    return {person(g["name"]): g["player_id"] for g in doc["field"] if n[person(g["name"])] == 1}


def waves(doc, start):
    """{player id: wave per round}. Rounds 1-2 split at the middle of the day's tee times; 0 when not announced.
    Rounds 3-4 are paired by score, so nobody has a wave there yet."""
    times = [g.get("tee_utc") for g in doc["field"]]
    if all(t is None for t in times):
        return {}
    _need(all(isinstance(t, dict) and {"R1", "R2"} <= set(t) for t in times), "TEE_TIMES_FOR_PART_OF_THE_FIELD")
    per = []
    for r in ("R1", "R2"):
        t = [_utc(x[r], "TEE_TIME_INVALID") for x in times]
        lo, hi = min(t), max(t)
        _need(hi - lo <= timedelta(hours=16), "TEE_TIMES_SPAN_MORE_THAN_A_DAY")
        if r == "R1":
            _need(abs(lo - start) <= START_SLACK, "FIRST_TEE_TIME_IS_NOT_THE_START")
            first = hi
        else:
            _need(lo > first, "ROUND_2_TEE_TIMES_BEFORE_ROUND_1")
        per.append([int(x > lo + (hi - lo) / 2) for x in t])
    return {g["player_id"]: (a, b, 0, 0) for g, a, b in zip(doc["field"], *per)}


def _cuts(doc):
    raw = doc.get("cuts")
    _need(isinstance(raw, list), "CUT_RULE_REQUIRED")
    try:
        return tuple(Cut(c["after_round"], c["top"], c["within"]) for c in raw)
    except (KeyError, TypeError):
        _no("CUT_RULE_INCOMPLETE")


def _playoff_hole(doc):
    p = doc.get("playoff")
    _need(isinstance(p, dict) and _text(p.get("format")), "PLAYOFF_RULE_REQUIRED")
    _need(p["format"] == "SUDDEN_DEATH", "PLAYOFF_FORMAT_NOT_COVERED")     # e.g. a three-hole aggregate
    _need(type(p.get("hole")) is int, "PLAYOFF_HOLE_REQUIRED")
    return p["hole"]


def _holes(doc, over_par):
    """18 (par, expected strokes over par), shifted together so they add up to the course's `over_par`."""
    pars, over = doc["pars"], doc.get("hole_over_par")
    if over is None:
        over = [sum(s * int(r) for s, r in zip(ASSUMED_BASE[p], REL)) for p in pars]
    _need(isinstance(over, list) and len(over) == 18 and all(type(x) in (int, float) and math.isfinite(x) for x in over),
          "HOLE_OVER_PAR_NEEDS_18")
    add = (over_par - sum(over)) / 18
    return tuple((p, float(x + add)) for p, x in zip(pars, over))


def _history(folder, start, seen):
    path = Path(folder) / "rounds.csv"
    _need(path.is_file(), "ROUND_HISTORY_MISSING")
    try:
        d = skill.check_rounds(pd.read_csv(path, dtype={"player_id": str, "event_id": str, "course_id": str}))
    except (ValueError, TypeError) as e:
        _no("ROUND_HISTORY_INVALID:" + str(e)[:60])
    newest = d.event_end.max()
    _need(newest.date() <= seen.date(), "ROUND_HISTORY_FROM_THE_FUTURE")
    _need(newest.date() < start.date(), "ROUND_HISTORY_REACHES_THE_EVENT")
    _need(start.date() - newest.date() <= HISTORY_MAX_AGE, "ROUND_HISTORY_STALE")
    return d


def simulate(event, *, n, seed, inputs=None, synthetic=False):
    _need(inputs is not None, "INPUTS_FOLDER_REQUIRED")
    doc = load_event(inputs)
    if doc["synthetic"] is not synthetic:
        _no("SYNTHETIC_INPUT_NEEDS_THE_SYNTHETIC_ENGINE" if doc["synthetic"] else "SYNTHETIC_ENGINE_TAKES_MADE_UP_INPUT_ONLY")
    _need(doc["event_id"] == event["event_id"], "EVENT_NOT_IN_INPUTS")
    now, start = _utc(event["now_utc"], "NOW_REQUIRED"), _utc(doc.get("start_utc"), "START_REQUIRED")
    _need(abs(_utc(event["start_utc"], "START_REQUIRED") - start) <= START_SLACK, "START_DOES_NOT_MATCH_INPUTS")
    seen, old = _utc(doc.get("captured_utc"), "CAPTURE_TIME_REQUIRED"), _utc(doc.get("history_captured_utc"), "HISTORY_TIME_REQUIRED")
    _need(max(seen, old) <= now, "INPUT_FROM_THE_FUTURE")
    _need(max(seen, old) < start, "INPUT_CAPTURED_AFTER_START")
    _need(start - seen <= FIELD_MAX_AGE, "FIELD_STALE")
    f_cuts, hole, wave = _cuts(doc), _playoff_hole(doc), waves(doc, start)
    p0, pw = _rate(doc, "p_no_start"), _rate(doc, "p_wd_round")
    rounds = _history(inputs, start, old)
    try:
        fit = skill.fit(rounds, pd.Timestamp(start.date()), checked=True)
        field, unseen = skill.golfers(fit, sorted(g["player_id"] for g in doc["field"]), doc["course_id"], waves=wave,
                                      p_no_start=p0, p_wd_round=pw)
        _need(len(unseen) <= MAX_UNSEEN * len(field), f"NO_HISTORY_FOR_{len(unseen)}_OF_{len(field)}_GOLFERS")
        course = fit.course_mean.get(doc["course_id"], fit.mean_strokes)
        spec = Event(doc["event_id"], _holes(doc, course - sum(doc["pars"])), f_cuts, rounds=doc.get("rounds"), common_sd=fit.common_sd, wave_sd=fit.wave_sd or 0.0,
                     week_sd=fit.week_sd, playoff_hole=hole)
        d = simulate_event(spec, field, n=n, seed=seed, asof_utc=max(seen, old).isoformat().replace("+00:00", "Z"))
    except NoModel:                                     # it is a ValueError too; keep its own reason
        raise
    except (ValueError, TypeError) as e:
        _no("INPUT_REFUSED:" + str(e)[:60])
    d.unseen = tuple(unseen)
    if synthetic:
        d.model_version += "+SYNTHETIC"
    return d


ENGINE = Engine("pga_hole", ("PGA",), simulate, settler=board_settler)
ENGINE_SYNTHETIC = Engine("pga_hole_synthetic", ("PGA",), partial(simulate, synthetic=True), settler=board_settler, synthetic=True)
