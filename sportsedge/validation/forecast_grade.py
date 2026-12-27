"""Attach results to logged forecasts. The forecast row is never touched. PAPER / 0u.

A forecast is settled only when two results files with different origins give the same answer through
extra_markets.settle_any. Anything else is HELD with the reason, and can be settled by a later run.
Once settled, a different answer is refused, not written over.

Results file (one per source, strict JSON):
  {"schema": "sportsedge-results-v1", "name": "nflverse weekly", "origin": "NFLVERSE",
   "captured_utc": "...", "events": [{"sport", "event_id" and/or "home_team" + "away_team",
   "start_utc", "status", ...the fields settlement.py and extra_markets.py read...,
   "players": {player id: box record}}]}
`origin` names where the numbers were first recorded: two copies of one feed share an origin and
count once. The origin is the supplier's claim; nothing here can prove it. A file the owner fills in
is origin OWNER and is one source like any other. No source is fetched here.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import json
import math
from pathlib import Path

from sportsedge.grading.extra_markets import settle_any
from sportsedge.grading.settlement import SettlementInputError
from sportsedge.validation import forecast_log as L
from sportsedge.validation.paper_ledger import Blocked, private_file, strict_json, time_utc

SCHEMA = "sportsedge-results-v1"
START_SLACK = timedelta(hours=12)
# Baseball teams can meet twice in a day. Without an event id only the start time tells the games apart.
MLB_NAME_SLACK = timedelta(hours=1)
PERIODS = {"1H": "H1", "2H": "H2", "1Q": "Q1", "2Q": "Q2", "3Q": "Q3", "4Q": "Q4"}
GAME = {"ML": "moneyline", "SPREAD": "spread", "ALT_SPREAD": "spread", "TOTAL": "total", "ALT_TOTAL": "total",
        "NRFI": "nrfi", "YRFI": "yrfi"}
PROPS = {"points": "pts", "rebounds": "reb", "assists": "ast", "threes": "tpm", "interceptions": "pass_int"}


def selection(f):
    """A FORECAST row in the shape settlement reads, or SettlementInputError."""
    m, side = f["market"], f["side"].lower()
    out = {"sport": f["sport"], "event_id": f["event_id"], "price": f["price"], "period": PERIODS.get(f["period"], f["period"])}
    if f["sport"] != "PGA":
        out.update(home_team=f["home"], away_team=f["away"])
    if m.removeprefix("ALT_") in ("TT_HOME", "TT_AWAY"):
        return {**out, "market": "team_total", "team": m.rsplit("_", 1)[1].lower(), "side": side, "line": f["line"]}
    if m in GAME:
        if m in ("NRFI", "YRFI"):
            out["period"] = "FG"
        return {**out, "market": GAME[m], "side": side, **({} if f["line"] is None else {"line": f["line"]})}
    out["player_id"] = f["player_id"]
    others = [x for x in (f["opponents"] or "").split("|") if x]
    if m == "matchup" and side == "opponent":
        out["player_id"], others = others[0], [f["player_id"]]
    if others:
        out["opponents"] = others
    if m.endswith("_at_least"):          # 10+ is over 9.5
        base = m[:-9]
        return {**out, "market": PROPS.get(base, base), "side": {"yes": "over", "no": "under"}[side], "line": math.ceil(f["line"]) - .5}
    return {**out, "market": PROPS.get(m, m), "side": "yes" if m == "matchup" else side,
            **({} if f["line"] is None else {"line": f["line"]})}


def load_results(path):
    """One checked results file."""
    raw = Path(path).read_bytes()
    doc = strict_json(raw.decode("utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("events"), list):
        raise Blocked("RESULTS_FILE_SHAPE")
    for k in ("name", "origin"):
        if not isinstance(doc.get(k), str) or not doc[k].strip():
            raise Blocked("RESULTS_FILE_" + k.upper() + "_REQUIRED")
    for e in doc["events"]:
        if not isinstance(e, dict) or e.get("sport") not in L.SPORTS:
            raise Blocked("RESULTS_EVENT_SHAPE")
        time_utc(e.get("start_utc"))
    return {"name": doc["name"].strip(), "origin": " ".join(doc["origin"].split()).upper(), "captured": time_utc(doc.get("captured_utc")),
            "sha256": hashlib.sha256(raw).hexdigest(), "events": doc["events"]}


def _key(s):
    return " ".join(str(s or "").split()).casefold()


def _find(f, source):
    """(event, None) or (None, reason). The event id decides; without one, both team names do."""
    start = time_utc(f["start_utc"])
    same_id = [e for e in source["events"] if e["sport"] == f["sport"] and e.get("event_id") == f["event_id"]]
    hits = same_id or [e for e in source["events"] if e["sport"] == f["sport"] and not e.get("event_id") and f["home"] and
                       (_key(e.get("home_team")), _key(e.get("away_team"))) == (_key(f["home"]), _key(f["away"]))]
    if not hits:
        return None, "EVENT_NOT_IN_RESULTS"
    slack = MLB_NAME_SLACK if f["sport"] == "MLB" and not (same_id and f["event_id"] != f"{f['away']}@{f['home']}") else START_SLACK
    near = [e for e in hits if abs(time_utc(e["start_utc"]) - start) <= slack]
    if len(near) != 1:
        return None, "EVENT_START_DOES_NOT_MATCH" if not near else "EVENT_AMBIGUOUS"
    if source["captured"] <= start:
        return None, "RESULTS_CAPTURED_BEFORE_START"
    return {**near[0], "event_id": f["event_id"]}, None


def _settle(f, source):
    e, why = _find(f, source)
    if e is None:
        return None, why
    try:
        r = settle_any(selection(f), e, e.get("players"))
    except (SettlementInputError, AttributeError, KeyError, TypeError, IndexError, ValueError) as ex:
        return None, str(ex) if isinstance(ex, SettlementInputError) else "RESULTS_NOT_USABLE:" + type(ex).__name__
    return (None, r.reason) if r.result == "UNGRADED" else (r, None)


def judge(f, sources):
    """{"state": "SETTLED" | "HELD", ...} for one forecast."""
    got, notes = {}, []
    for s in sources:
        r, why = _settle(f, s)
        if r is None:
            notes.append(f"{s['origin']}:{why}")
        elif s["origin"] in got and _answer(got[s["origin"]][1]) != _answer(r):
            return {"state": "HELD", "reason": "ONE_ORIGIN_CONTRADICTS_ITSELF", "detail": s["origin"], "sources": _cite(got, s)}
        else:
            got.setdefault(s["origin"], (s, r))
    answers = {_answer(r) for _, r in got.values()}
    base = {"sources": _cite(got), "detail": "; ".join(sorted(notes)) or None}
    if len(answers) > 1:
        return {"state": "HELD", "reason": "SOURCES_DISAGREE", **base}
    if len(got) < 2:
        return {"state": "HELD", "reason": "SECOND_SOURCE_MISSING" if got else "NO_USABLE_RESULT", **base}
    r = next(iter(got.values()))[1]
    return {"state": "SETTLED", "reason": r.reason, "result": r.result, "profit_units": float(r.profit_units),
            "graded_value": r.graded_value, **base}


def _answer(r):
    return r.result, round(float(r.profit_units), 9), r.graded_value


def _cite(got, *more):
    return [{"origin": s["origin"], "name": s["name"], "sha256": s["sha256"], "captured_utc": L._iso(s["captured"])}
            for s in sorted([x for x, _ in got.values()] + list(more), key=lambda s: (s["origin"], s["sha256"]))]


def grade(path, sources, *, now=None):
    """Judge every started, unsettled forecast and append what changed. Returns counts by state and reason."""
    if len({s["sha256"] for s in sources}) != len(sources):
        raise Blocked("SAME_RESULTS_FILE_TWICE")
    counts, conflicts = Counter(), []

    def build(existing, clock):
        if any(s["captured"] > clock for s in sources):
            raise Blocked("RESULTS_CAPTURED_IN_THE_FUTURE")
        past = {}
        for d in existing:
            if d.get("kind") == "OUTCOME":
                past.setdefault(d["forecast_pick_id"], []).append(d)
        docs = []
        for f in (d for d in existing if d.get("kind") == "FORECAST"):
            if clock <= time_utc(f["start_utc"]):
                counts["NOT_STARTED"] += 1
                continue
            old = past.get(f["pick_id"], [])
            res = judge(f, sources)
            if old and old[-1]["state"] == "SETTLED":
                changed = res["state"] == "SETTLED" and any(res[k] != old[-1][k] for k in ("result", "profit_units", "graded_value"))
                counts["CONFLICTS_WITH_SETTLED" if changed else "ALREADY_SETTLED"] += 1
                if changed:
                    conflicts.append(f["pick_id"])
                continue
            counts[res["state"] if res["state"] == "SETTLED" else "HELD:" + res["reason"]] += 1
            if old and all(old[-1].get(k) == res.get(k) for k in ("state", "reason", "detail", "sources")):
                continue
            ident = ["OUTCOME", f["pick_id"], len(old)]
            docs.append({"schema": L.SCHEMA, "kind": "OUTCOME", "pick_id": f"O{f['pick_id'][1:]}-{len(old)}", "selection_identity": ident,
                         "forecast_pick_id": f["pick_id"], **{k: res.get(k) for k in ("state", "reason", "result", "profit_units",
                                                                                      "graded_value", "detail", "sources")},
                         "official_counted": 0, "approved_stake_u": 0})
        return docs, []
    out = L.append(path, build, now=now)
    return {"counts": dict(sorted(counts.items())), "outcomes_added": len(out["appended"]), "conflicts": conflicts,
            "head_sha256": out["head_sha256"], "status": L.STATUS}


def main(argv=None):
    p = argparse.ArgumentParser(description="Settle a forecast log from results files you supply.")
    p.add_argument("log", type=Path)
    p.add_argument("--results", type=Path, action="append", required=True, help="one per source; two different origins settle")
    a = p.parse_args(argv)
    try:
        private_file(a.log, "FORECAST_LOG")
        out = grade(a.log, [load_results(x) for x in a.results], now=datetime.now(timezone.utc))
    except Blocked as e:
        print("BLOCKED:" + str(e))
        return 2
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
