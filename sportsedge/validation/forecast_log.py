"""The one prediction log for every sport. Append-only, hash-chained, private. PAPER / 0u.

A row is one priced selection, written before the event starts. It lives in the same SQLite
`ledger` table and hash chain as sportsedge/validation/paper_ledger.py, so that module's path rules
and `verify_chain` apply unchanged and both kinds of record can share one database.

Three kinds of row, each with a unique pick_id:
  FORECAST  one selection at one quote, with everything needed to score it later;
  RUN       one per board: how many rows were offered, priced, unpriced and refused, and why;
  OUTCOME   written later by forecast_grade.py; it points at a FORECAST and never changes it.

Refused, each with a named reason: a row at or after the start, a missing book, capture time or
start, a quote or a model dated after the clock, a selection already logged with other content.
A refused row never blocks the others. A damaged chain blocks everything.

The clock is this machine's: the log shows order, not an outside timestamp. `public_summary` holds
counts and the chain head only; publish it and any later cut or rewrite of the log can be shown.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
from urllib.parse import quote

from models.common.alt_line_pricing import AltLineError, american
from sportsedge.validation.paper_ledger import Blocked, private_file, time_utc

SCHEMA = "sportsedge-forecast-log-v1"
STATUS = "PAPER_0U_UNVALIDATED"
GENESIS = "0" * 64
SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
BOOKS = {"dk": "DraftKings", "draftkings": "DraftKings", "draft kings": "DraftKings"}
NOT_A_BOOK = {"", "unknown", "unverified", "not_captured", "n/a", "none", "null", "missing", "nan"}
IDENTITY = ("sport", "event_id", "start_utc", "market", "period", "side", "line", "player_id", "opponents",
            "book", "captured_utc", "engine", "model_version")
TEXT = ("sport", "event_id", "market", "period", "side", "engine", "model_version", "status")
HASHES = ("source_sha256", "inputs_sha256", "draws_sha256")
OPTIONAL = ("player_id", "player", "opponents", "home", "away", "board_market", "exposure_group", "reason")


class Refused(ValueError):
    """This row cannot be logged. The message is a plain code."""


def _need(ok, code):
    if not ok:
        raise Refused(code)


def _iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _when(raw, code):
    _need(isinstance(raw, str) and raw.strip(), code + "_REQUIRED")
    try:
        return time_utc(raw)
    except Blocked:
        raise Refused(code + "_INVALID") from None


def _number(x, code, lo=-math.inf, hi=math.inf):
    _need(not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x) and lo <= x <= hi, code)
    return x


def _price(x, code):
    try:
        return american(x)
    except AltLineError:
        raise Refused(code) from None


def book_name(raw):
    s = " ".join(str(raw if raw is not None else "").split())
    _need(s.lower().replace(" ", "_") not in NOT_A_BOOK, "BOOK_REQUIRED")
    return BOOKS.get(s.lower(), s)


def _sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _stable(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def forecast(row, now):
    """One validated FORECAST payload, or Refused."""
    out = {"schema": SCHEMA, "kind": "FORECAST"}
    for k in TEXT:
        _need(isinstance(row.get(k), str) and row[k].strip(), k.upper() + "_REQUIRED")
        out[k] = row[k].strip()
    _need(out["sport"] in SPORTS, "SPORT_UNSUPPORTED")
    for k in OPTIONAL:
        out[k] = str(row[k]) if row.get(k) not in (None, "") else None
    _need(out["sport"] == "PGA" or (out["home"] and out["away"]), "TEAMS_REQUIRED")
    _need(out["player_id"] or not out["player"], "PLAYER_ID_REQUIRED")
    for k in HASHES:
        v = row.get(k)
        _need(isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef"), k.upper() + "_REQUIRED")
        out[k] = v
    out["book"] = book_name(row.get("book"))
    start, seen = _when(row.get("start_utc"), "START"), _when(row.get("captured_utc"), "CAPTURE_TIME")
    asof = _when(row.get("model_asof_utc"), "MODEL_ASOF")
    _need(now < start, "LATE_ROW_EVENT_STARTED")
    _need(seen < start, "CAPTURED_AFTER_START")
    _need(seen <= now, "CAPTURED_IN_THE_FUTURE")
    _need(asof <= now, "MODEL_ASOF_IN_THE_FUTURE")
    out.update(start_utc=_iso(start), captured_utc=_iso(seen), model_asof_utc=_iso(asof))
    out["line"] = None if row.get("line") is None else float(_number(row["line"], "LINE_INVALID")) + 0.0    # -0.0 is 0.0
    out["price"] = _price(row.get("price"), "PRICE_INVALID")
    out["price_other"] = None if row.get("price_other") is None else _price(row["price_other"], "OTHER_PRICE_INVALID")
    out["p_win"] = _number(row.get("p_win"), "MODEL_P_INVALID", 0, 1)
    out["p_push"] = _number(row.get("p_push"), "PUSH_P_INVALID", 0, 1)
    _need(out["p_win"] + out["p_push"] <= 1 + 1e-9, "MODEL_P_INVALID")
    out["p_model"] = None if row.get("p_model") is None else _number(row["p_model"], "MODEL_P_INVALID", 0, 1)
    out["p_novig"] = None if row.get("p_novig") is None else _number(row["p_novig"], "NOVIG_P_INVALID", 0, 1)
    _need((out["p_novig"] is None) == (out["price_other"] is None), "NOVIG_NEEDS_BOTH_PRICES")
    out["ev"] = _number(row.get("ev"), "EV_INVALID")
    for k in ("ev_mc_se", "p_mc_se"):
        out[k] = _number(row.get(k), "MC_ERROR_INVALID", 0)
    out["n_draws"] = _number(row.get("n_draws"), "DRAW_COUNT_INVALID", 1)
    _need(row.get("side_index") in (0, 1), "SIDE_INDEX_INVALID")
    out.update(side_index=row["side_index"], input_gap=bool(row.get("input_gap")), synthetic=bool(row.get("synthetic")),
               official_model_weight=0.0, official_counted=0, approved_stake_u=0)
    ident = ["FORECAST", *(out[k] for k in IDENTITY)]
    return {**out, "pick_id": "F" + _sha(_stable(ident))[:40], "selection_identity": ident}


# -- storage --------------------------------------------------------------------------------------
def _create(path):
    path = private_file(path, "FORECAST_LOG", required=False)
    if not path.exists():
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
        except FileExistsError:
            pass
    return private_file(path, "FORECAST_LOG")


@contextmanager
def _readable():
    """A truncated, overwritten or foreign file is a named block, not a database traceback."""
    try:
        yield
    except sqlite3.IntegrityError:
        raise
    except sqlite3.DatabaseError as e:
        busy = str(e).startswith("database is locked")
        raise Blocked("FORECAST_LOG_BUSY" if busy else "FORECAST_LOG_UNREADABLE") from None


def _rows(db):
    """[(record sha, payload)] of a chain checked from the first row, or Blocked."""
    out, prev = [], GENESIS
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger'").fetchone():
        return out
    for pid, payload, before, sha in db.execute("SELECT pick_id,payload,prev_sha,record_sha FROM ledger ORDER BY seq"):
        if before != prev or sha != _sha(prev + "\n" + payload):
            raise Blocked("FORECAST_LOG_CHAIN_DAMAGED")
        doc = json.loads(payload)
        if doc.get("pick_id") != pid:
            raise Blocked("FORECAST_LOG_CHAIN_DAMAGED")
        out.append((sha, doc))
        prev = sha
    return out


def read(path, *, anchor=None):
    """[(record sha, payload)] in order. anchor: {"rows", "head_sha256"} from an earlier public
    summary; a log cut back or rewritten since then is refused."""
    path = private_file(path, "FORECAST_LOG")
    if anchor is not None and not (isinstance(anchor, dict) and type(anchor.get("rows")) is int and anchor["rows"] >= 0
                                   and isinstance(anchor.get("head_sha256"), str)):
        raise Blocked("FORECAST_LOG_ANCHOR_INVALID")
    with _readable(), closing(sqlite3.connect("file:" + quote(str(path), safe="/") + "?mode=ro", uri=True)) as db:
        rows = _rows(db)
    if anchor is not None:
        n = anchor["rows"]
        if n > len(rows) or (rows[n - 1][0] if n else GENESIS) != anchor["head_sha256"]:
            raise Blocked("FORECAST_LOG_DOES_NOT_CONTAIN_ANCHOR")
    return rows


CLOCKS = ("logged_utc", "model_asof_utc")     # not content: same inputs and draws sent twice are one forecast


def append(path, build, *, now=None):
    """Lock, check the whole chain, then add the payloads `build(existing, now)` returns, all or none.
    Each payload carries pick_id and selection_identity. Returns {"appended", "already", "refused"}."""
    path = _create(path)
    added, already, refused = [], [], []
    with _readable(), closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS ledger(seq INTEGER PRIMARY KEY AUTOINCREMENT,"
                   "pick_id TEXT NOT NULL UNIQUE,payload TEXT NOT NULL,prev_sha TEXT NOT NULL,record_sha TEXT NOT NULL)")
        for verb in ("UPDATE", "DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS ledger_no_{verb.lower()} BEFORE {verb} ON ledger "
                       "BEGIN SELECT RAISE(ABORT,'APPEND_ONLY'); END")
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        # Read after the wait for the lock: another writer may have logged since, and an event may have started.
        now = now or datetime.now(timezone.utc)
        rows = _rows(db)
        have = {d["pick_id"]: d for _, d in rows}
        prev = rows[-1][0] if rows else GENESIS
        last = max((d["logged_utc"] for _, d in rows if "logged_utc" in d), default="")
        if _iso(now) < last:
            raise Blocked("CLOCK_BEFORE_LAST_LOGGED_ROW")
        payloads, refused = build([d for _, d in rows], now)
        for doc in payloads:
            doc = {**doc, "logged_utc": _iso(now)}
            old = have.get(doc["pick_id"])
            if old is not None:
                same = all(old.get(k) == doc.get(k) for k in set(old) | set(doc) if k not in CLOCKS)
                (already if same else refused).append(
                    doc["pick_id"] if same else {"pick_id": doc["pick_id"], "reason": "ALREADY_LOGGED_WITH_OTHER_CONTENT"})
                continue
            text = _stable(doc)
            sha = _sha(prev + "\n" + text)
            db.execute("INSERT INTO ledger (pick_id,payload,prev_sha,record_sha) VALUES(?,?,?,?)", (doc["pick_id"], text, prev, sha))
            prev = sha
            have[doc["pick_id"]] = doc
            added.append(doc["pick_id"])
    return {"appended": added, "already": already, "refused": refused, "rows": len(rows) + len(added), "head_sha256": prev}


def log_board(path, rows, run, *, now=None):
    """Append one board: a FORECAST per acceptable row plus one RUN row with the full denominator.
    run: {"sport", "engine", "source_sha256", "counts", ...}. Sending the same board again adds nothing.
    "accepted" in the answer is every forecast that now stands in the log as sent."""
    report = {}

    def build(existing, clock):
        docs, refused = [], []
        for i, row in enumerate(rows):
            try:
                docs.append(forecast(row, clock))
            except Refused as e:
                refused.append({"row": row.get("row", i), "side": row.get("side"), "reason": str(e)})
        have = {d["pick_id"]: d for d in existing}
        fresh = [d for d in docs if d["pick_id"] not in have]
        ids = sorted(d["pick_id"] for d in docs)
        why = Counter(r["reason"] for r in refused)
        doc = {"schema": SCHEMA, "kind": "RUN", **run, "status": STATUS, "forecasts": len(docs), "new_forecasts": len(fresh),
               "refused": dict(sorted(why.items())), "forecasts_sha256": _sha(_stable(ids)),
               "official_counted": 0, "approved_stake_u": 0}
        ident = ["RUN", run["sport"], run["engine"], run["source_sha256"], doc["forecasts_sha256"], _iso(clock)]
        report.update(run=doc, docs=docs)
        doc.update(pick_id="R" + _sha(_stable(ident))[:40], selection_identity=ident)
        repeat = docs and not fresh
        return docs + ([] if repeat else [doc]), refused
    out = append(path, build, now=now)
    n = sum(p.startswith("F") for p in out["appended"])
    stands = {*out["appended"], *out["already"]} - {r.get("pick_id") for r in out["refused"]}
    return {**out, "accepted": [d for d in report["docs"] if d["pick_id"] in stands], "forecasts_added": n, "forecasts_already_logged": sum(p.startswith("F") for p in out["already"]),
            "run_id": report["run"]["pick_id"]}


def game_key(d):
    """One key per game, whatever its announced start was when the row was logged. A provider's event id is
    the game; a key made of the two team names also needs the day, and in baseball the start itself."""
    eid = d["event_id"]
    if eid not in (f"{d['away']}@{d['home']}", "@"):
        return eid
    if d["sport"] in ("MLB", "PGA"):
        return f"{eid}|{d['start_utc']}"
    return f"{eid}|{(time_utc(d['start_utc']) - timedelta(hours=8)).date()}"      # US evening games stay on their day


def public_summary(rows):
    """Counts and the chain head. No price, line, probability, EV, player or team."""
    out = {"schema": SCHEMA + "-summary", "status": STATUS, "official_counted": 0, "approved_stake_u": 0, "rows": len(rows),
           "head_sha256": rows[-1][0] if rows else GENESIS, "state": "LOG" if rows else "NO_DATA", "groups": []}
    docs = [d for _, d in rows]
    groups = {}
    for d in docs:
        if d.get("kind") == "FORECAST":
            g = groups.setdefault((d["sport"], d["engine"], d["model_version"], d["synthetic"], d["market"]), [set(), 0])
            g[0].add(game_key(d))
            g[1] += 1
    for (sport, engine, version, synthetic, market), (events, n) in sorted(groups.items()):
        out["groups"].append({"sport": sport, "engine": engine, "model_version": version, "synthetic": synthetic,
                              "market": market, "events": len(events), "forecasts": n})
    out["runs"] = sum(d.get("kind") == "RUN" for d in docs)
    out["outcomes"] = dict(sorted(Counter(d["state"] for d in docs if d.get("kind") == "OUTCOME").items()))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a forecast log and print its price-free summary.")
    p.add_argument("log", type=Path)
    p.add_argument("--anchor", type=Path, help="an earlier price-free summary the log must still contain")
    a = p.parse_args(argv)
    try:
        anchor = None
        if a.anchor:
            try:
                anchor = json.loads(a.anchor.read_text())
            except (OSError, ValueError):
                anchor = {}
            anchor = {} if anchor is None else anchor       # a file holding null is not "no anchor"
        rows = read(a.log, anchor=anchor)
    except Blocked as e:
        print("BLOCKED:" + str(e))
        return 2
    print(json.dumps(public_summary(rows), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
