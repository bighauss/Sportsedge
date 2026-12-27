"""Performance of logged forecasts, from the log alone. PAPER / 0u, never a promotion.

One group per sport, engine, model version and market, plus ALL for each engine. In each group:
  accuracy    one side of each quote (home / over / yes), pushes and voids left out: Brier, log loss,
              calibration, and the same rows against the DraftKings no-vig number;
  returns     flat 1 hypothetical unit on every logged side whose model EV was positive, at the
              logged price, pushes counted as 0 and voids left out; ALL also has returns_as_carded,
              only the best side per event side, total or player, which is what a card lists;
  intervals   resample whole events, so several markets on one game are one piece of evidence;
  drift       event-average residual, first events against later ones.

Only the first time a market was logged counts: a later quote on the same market is a repeat, so
nobody can choose the flattering one afterwards. Forecasts without a settled result are counted by
reason and scored nowhere. Nothing logged or nothing settled is NO_DATA, never a zero.
"""
from __future__ import annotations

from collections import Counter
import argparse
import json
from pathlib import Path

from models.common.alt_line_pricing import decimal
from research.shared_bootstrap import MIN_BLOCKS, mean_difference
from sportsedge.sim import toolkit as T
from sportsedge.sim.evaluate import score_binary
from sportsedge.sim.risk import CAPS
from sportsedge.validation import forecast_log as L
from sportsedge.validation.paper_ledger import Blocked

DRIFT_REFERENCE = 40             # events that set the baseline; the rest are monitored
DRIFT_MINIMUM = 60


def first_look(forecasts):
    """(kept, repeats): for each engine and market of an event, the rows of its first logged quote."""
    slot = lambda d: (L.game_key(d), *(d[k] for k in ("sport", "engine", "model_version", "market", "period", "player_id", "opponents", "book")))
    first = {}
    for d in forecasts:
        first.setdefault(slot(d), (d["logged_utc"], d["captured_utc"]))
    kept = [d for d in forecasts if (d["logged_utc"], d["captured_utc"]) == first[slot(d)]]
    return kept, len(forecasts) - len(kept)


def _returns(rows, reps):
    bets = sorted((r for r in rows if r["f"]["ev"] > 0 and r["result"] != "VOID"), key=lambda r: (r["f"]["start_utc"], r["event"], r["f"]["pick_id"]))
    if not bets:
        return {"n": 0, "state": "NO_DATA"}
    by, days = {}, {}
    for r in bets:
        by.setdefault(r["event"], []).append(r["profit"])
        days.setdefault(r["f"]["start_utc"][:10], []).append(r)
    profit = [r["profit"] for r in bets]
    daily = [sum(r["profit"] for r in d) for _, d in sorted(days.items())]
    worst = max(max(Counter(r["event"] for r in d).values()) for d in days.values())
    out = {"n": len(bets), "events": len(by), "results": dict(sorted(Counter(r["result"] for r in bets).items())),
           "return_per_unit": mean_difference(by, reps=reps, block_unit="event"),
           "expected_by_model": sum(r["f"]["ev"] for r in bets) / len(bets),
           "effective_n": T.effective_n(profit, [r["event"] for r in bets]),
           "drawdown_units": T.drawdown(daily)["max_drawdown"], "drawdown_read": "END_OF_EACH_UTC_DAY", "days": len(days),
           "exposure": {"most_on_one_event": worst, "most_on_one_day": max(map(len, days.values())),
                        "days_over_day_cap": sum(len(d) > CAPS["day"] for d in days.values()), "event_cap": CAPS["event"], "day_cap": CAPS["day"],
                        "note": "HYPOTHETICAL_1U_EACH; NOTHING IS STAKED"}}
    two = [{"p": r["p"], "p_dk": r["p_dk"], "dec": r["dec"], "won": r["won"], "event": r["event"]} for r in bets
           if r["won"] is not None and r["p_dk"] is not None]
    if two:
        out["attribution"] = T.attribute(two, block="event", reps=reps)["all"]
    return out


def _carded(rows):
    best = {}
    for r in sorted(rows, key=lambda r: (-r["f"]["ev"], r["f"]["pick_id"])):
        best.setdefault((r["event"], r["f"]["exposure_group"] or r["f"]["pick_id"]), r)
    return list(best.values())


def _drift(rows):
    by = {}
    for r in sorted(rows, key=lambda r: (r["f"]["start_utc"], r["event"])):
        by.setdefault(r["event"], []).append(r["won"] - r["p"])
    x = [sum(v) / len(v) for v in by.values()]
    if len(x) < DRIFT_MINIMUM:
        return {"state": "TOO_FEW_EVENTS", "events": len(x), "needed": DRIFT_MINIMUM}
    ref, new = x[:DRIFT_REFERENCE], x[DRIFT_REFERENCE:]
    try:
        c = T.cusum(ref, new, T.cusum_threshold(ref, len(new)))
    except ValueError as e:
        return {"state": str(e), "events": len(x)}
    return {"state": "ALARM" if c["alarm"] else "NO_ALARM", "events": len(x), "reference_events": DRIFT_REFERENCE,
            "direction": c["direction"], "first_alarm_event": c["first_alarm_index"], "peak": c["peak"], "threshold": c["threshold"]}


def _group(rows, reps):
    side_a = [r for r in rows if r["f"]["side_index"] == 0 and r["won"] is not None]
    for r in side_a:
        r["dec"] = decimal(r["f"]["price"])
    acc = score_binary([{k: r[k] for k in ("p", "won", "p_dk", "event")} for r in side_a], block="event", reps=reps)
    if side_a:
        ev = [r["event"] for r in side_a]
        acc["events"] = len(set(ev))
        acc["effective_n"] = T.effective_n([(r["p"] - r["won"]) ** 2 for r in side_a], ev)
        acc["enough_events_for_an_interval"] = acc["events"] >= MIN_BLOCKS
        try:
            b, s = T.calibration_line([r["p"] for r in side_a], [r["won"] for r in side_a])
            acc["calibration_line"] = {"intercept": b, "slope": s}
        except ValueError as e:
            acc["calibration_line"] = {"state": str(e)}
    return {"settled": len(rows), "results": dict(sorted(Counter(r["result"] for r in rows).items())), "accuracy": acc,
            "returns": _returns(rows, reps), "drift": _drift(side_a)}


def report(rows, *, include_synthetic=False, reps=2000):
    """rows: forecast_log.read(path)."""
    docs = [d for _, d in rows]
    every = [d for d in docs if d.get("kind") == "FORECAST"]
    forecasts = [d for d in every if include_synthetic or not d["synthetic"]]
    out = {"schema": "sportsedge-forecast-report-v1", "status": L.STATUS, "official_counted": 0, "approved_stake_u": 0, "state": "NO_DATA",
           "log_rows": len(rows), "log_head_sha256": rows[-1][0] if rows else L.GENESIS, "forecasts": len(forecasts),
           "synthetic_left_out": len(every) - len(forecasts), "groups": {}}
    runs = [d for d in docs if d.get("kind") == "RUN" and (include_synthetic or not d.get("synthetic"))]
    if runs:
        total = Counter()
        for d in runs:
            total.update(d.get("counts") or {})
        out["boards"] = {"runs": len(runs), "lines_offered": sum(d.get("denominator") or 0 for d in runs), "states": dict(sorted(total.items()))}
    if not forecasts:
        return out
    kept, repeats = first_look(forecasts)
    last = {}
    for d in docs:
        if d.get("kind") == "OUTCOME":
            last[d["forecast_pick_id"]] = d
    unsettled, by_engine, settled, groups = Counter(), {}, 0, {}
    for f in kept:
        o = last.get(f["pick_id"])
        if o is None or o["state"] != "SETTLED":
            why = "PENDING" if o is None else "HELD:" + o["reason"]
            unsettled[why] += 1
            by_engine.setdefault(f"{f['sport']}|{f['engine']}|{f['model_version']}", Counter())[why] += 1
            continue
        settled += 1
        won = {"W": True, "L": False}.get(o["result"]) if f["p_model"] is not None else None
        r = {"f": f, "event": L.game_key(f), "result": o["result"], "profit": o["profit_units"], "won": won, "p": f["p_model"],
             "p_dk": f["p_novig"] if f["book"] == "DraftKings" else None, "dec": decimal(f["price"])}
        lane = f"{f['sport']}|{f['engine']}|{f['model_version']}|"
        for name in (f["market"] + ("" if f["period"] == "FG" else "|" + f["period"]), "ALL"):
            groups.setdefault(lane + name, []).append(r)
    out.update(repeats_left_out=repeats, settled=settled, unsettled=dict(sorted(unsettled.items())),
               unsettled_by_engine={k: dict(sorted(c.items())) for k, c in sorted(by_engine.items())})
    if settled:
        out["state"] = "REPORT"
        out["groups"] = {k: _group(v, reps) for k, v in sorted(groups.items())}
        for k, v in groups.items():
            if k.endswith("|ALL"):
                out["groups"][k]["returns_as_carded"] = _returns(_carded(v), reps)
    return out


def _pct(x):
    return "n/a" if x is None else f"{x:+.1%}"


def text(rep):
    """The report in plain lines for a phone."""
    out = ["Forecast report (paper only, 0 units, nothing here is validated)"]
    if rep["state"] == "NO_DATA":
        out.append("NO_DATA: " + (f"{rep['forecasts']} forecasts logged, none settled." if rep["forecasts"] else "no forecasts logged."))
    for name, g in rep["groups"].items():
        a = g["accuracy"]
        out += ["", name.replace("|", " / ")]
        if a["n"]:
            line = f"  Accuracy: {a['n']} results, {a['events']} events. Brier {a['brier']:.4f}, log loss {a['log_loss']:.4f}"
            if "vs_dk" in a:
                d = a["vs_dk"]
                ci = d["log_loss_diff"]["ci95"]
                line += (f". DraftKings on {d['n']}: Brier {d['brier_dk']:.4f}, log loss {d['log_loss_dk']:.4f}. Model minus DraftKings log loss "
                         f"{d['log_loss_diff']['mean']:+.4f}" + (f" ({ci[0]:+.4f} to {ci[1]:+.4f})" if ci else " (too few events for a range)"))
            out.append(line)
        else:
            out.append("  Accuracy: NO_DATA")
        for r, what in ((g["returns"], "positive-EV sides"), (g.get("returns_as_carded"), "plays as a card lists them")):
            if r is None:
                continue
            if not r["n"]:
                out.append(f"  Return on {what}: NO_DATA")
                continue
            m = r["return_per_unit"]
            out.append(f"  Return on {r['n']} {what}: {_pct(m['mean'])} a unit"
                       + (f" ({_pct(m['ci95'][0])} to {_pct(m['ci95'][1])})" if m["ci95"] else " (too few events for a range)")
                       + f", worst drawdown {r['drawdown_units']:.1f} units")
        out.append(f"  Drift: {g['drift']['state']}")
    if rep.get("unsettled"):
        out += ["", "Not settled, so in no number above:"]
        out += [f"  {name.replace('|', ' / ')}: " + ", ".join(f"{n} {k}" for k, n in c.items()) for name, c in rep["unsettled_by_engine"].items()]
    if rep["synthetic_left_out"]:
        out.append(f"Made-up demo forecasts left out: {rep['synthetic_left_out']}")
    return "\n".join(out) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Report on a forecast log. The output has no prices.")
    p.add_argument("log", type=Path)
    p.add_argument("--json", action="store_true")
    p.add_argument("--include-synthetic", action="store_true")
    a = p.parse_args(argv)
    try:
        rep = report(L.read(a.log), include_synthetic=a.include_synthetic)
    except Blocked as e:
        print("BLOCKED:" + str(e))
        return 2
    print(json.dumps(rep, indent=1, allow_nan=False) if a.json else text(rep), end="\n" if a.json else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
