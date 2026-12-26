#!/usr/bin/env python3
"""Settlement matrix for the 2026-27 bowl forward validation. PAPER / 0u.

For every postseason game in a saved CFBD ``/games?seasonType=postseason`` response (plus any
CFP game present only in an optional saved ESPN scoreboard snapshot, e.g. still-TBD semifinals)
it reports: registration window, whether a pregame forecast is in the forward log, whether the
result is final, and whether it is settled. It reads files only and makes no network request.

A game with no logged pregame forecast is NOT_LOGGED. Nothing is backfilled: once kickoff has
passed (relative to ``as_of``) it is NOT_LOGGED_CLOSED for good. Output holds schedule and status
only: no scores and no prices.

Usage:
  python research/cfb_bowls/bowl_settlement_matrix.py CFBD_POSTSEASON.json --as-of 2026-12-26T00:38:00Z \
      [--log FORWARD_LOG.jsonl] [--espn-snapshot SCOREBOARD.json] --out-json X.json --out-md X.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bowl_forward_logger as BFL  # noqa: E402


def _utc(s: str) -> dt.datetime:
    return BFL._parse_utc(s, "time")


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _cfbd_rows(games: list[dict]) -> list[dict]:
    rows = []
    for g in games:
        fbs = g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs"
        rows.append({
            "game_id": str(g["id"]),
            "kickoff_utc": _utc(g["startDate"]).isoformat(),
            "bowl": g.get("notes") or "",
            "away_team": g.get("awayTeam"),
            "home_team": g.get("homeTeam"),
            "neutral_site": g.get("neutralSite"),
            "fbs": fbs,
            "completed": g.get("completed") is True,
            "schedule_source": "CFBD",
        })
    return rows


def _espn_extra(snapshot: dict, known: set[str]) -> list[dict]:
    rows = []
    for e in snapshot.get("events", []):
        gid = str(e.get("id"))
        notes = (e.get("competitions") or [{}])[0].get("notes") or []
        headline = notes[0].get("headline", "") if notes else ""
        if gid in known or "College Football Playoff" not in headline:
            continue
        rows.append({
            "game_id": gid,
            "kickoff_utc": _utc(e["date"]).isoformat(),
            "bowl": headline,
            "away_team": "TBD",
            "home_team": "TBD",
            "neutral_site": None,
            "fbs": True,
            "completed": False,
            "schedule_source": "ESPN_SNAPSHOT_NOT_IN_CFBD",
        })
    return rows


def build_matrix(cfbd_games: list[dict], *, as_of: str, log_entries: list[dict] | None = None,
                 espn_snapshot: dict | None = None) -> dict:
    asof = _utc(as_of)
    reg = _utc(BFL.REGISTRATION_UTC)
    rows = _cfbd_rows(cfbd_games)
    if espn_snapshot:
        rows += _espn_extra(espn_snapshot, {r["game_id"] for r in rows})
    log_entries = log_entries or []
    logged, settled = {}, {}
    for e in log_entries:
        gid = str(e.get("game_id"))
        if e.get("type") == "BOWL_PREDICTION":
            logged.setdefault(gid, []).append(e["family"])
        elif e.get("type") == "BOWL_OUTCOME":
            settled.setdefault(gid, []).append(e["family"])

    out = []
    for r in sorted(rows, key=lambda r: (r["kickoff_utc"], r["game_id"])):
        ko = _utc(r["kickoff_utc"])
        fams = sorted(logged.get(r["game_id"], []))
        sfams = sorted(settled.get(r["game_id"], []))
        result = "FINAL_SINGLE_SOURCE" if r["completed"] else ("TBD_NOT_IN_CFBD" if r["schedule_source"] != "CFBD" else "NOT_FINAL")
        if not r["fbs"]:
            status = "OUT_OF_SCOPE_NON_FBS"
        elif ko <= reg:
            status = "PRE_REGISTRATION_INADMISSIBLE"
        elif not fams:
            status = "NOT_LOGGED_CLOSED" if ko <= asof else "NOT_LOGGED_OPEN"
        elif sfams and set(sfams) == set(fams):
            status = "SETTLED"
        elif r["completed"]:
            status = "LOGGED_FINAL_AWAITING_SECOND_SOURCE"
        else:
            status = "LOGGED_PENDING_RESULT"
        out.append({**r, "forecast_logged": bool(fams), "logged_families": fams,
                    "result": result, "settled_families": sfams, "status": status})

    return {
        **BFL.STATUS_STAMP,
        "as_of_utc": asof.isoformat(),
        "registration_utc": BFL.REGISTRATION_UTC,
        "forward_log_entries": len(log_entries),
        "counts": dict(sorted(Counter(r["status"] for r in out).items())),
        "games": out,
    }


def to_markdown(m: dict, sources: dict) -> str:
    lines = [
        "# CFB bowl forward validation: settlement matrix (PAPER / 0u)",
        "",
        f"As of {m['as_of_utc']}. Registration {m['registration_utc']}. Forward-log entries: {m['forward_log_entries']}.",
        "No scores or prices are recorded here. `FINAL_SINGLE_SOURCE` = CFBD says completed; settlement "
        "still needs a second-source confirmation. Games with no logged pregame forecast are NOT_LOGGED and "
        "are never backfilled.",
        "",
        "Sources: " + "; ".join(f"`{k}` {v}" for k, v in sources.items()),
        "",
        "| status | games |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in m["counts"].items()],
        "",
        "| kickoff UTC | game id | bowl | away @ home | forecast logged | result | settled | status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in m["games"]:
        lines.append(
            f"| {r['kickoff_utc'][:16]} | {r['game_id']} | {r['bowl']} | {r['away_team']} @ {r['home_team']} | "
            f"{'yes: ' + ','.join(r['logged_families']) if r['forecast_logged'] else 'NOT_LOGGED'} | {r['result']} | "
            f"{','.join(r['settled_families']) or 'no'} | {r['status']} |"
        )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cfbd_postseason")
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--log")
    ap.add_argument("--espn-snapshot")
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    a = ap.parse_args(argv)
    cf = Path(a.cfbd_postseason)
    sources = {"cfbd_postseason": _sha(cf)}
    entries = []
    if a.log:
        entries = BFL.load_and_verify(Path(a.log))
        sources["forward_log"] = _sha(Path(a.log)) if Path(a.log).exists() else "ABSENT"
    else:
        sources["forward_log"] = "NONE_EXISTS"
    snap = None
    if a.espn_snapshot:
        snap = json.loads(Path(a.espn_snapshot).read_text(encoding="utf-8"))
        sources["espn_snapshot"] = _sha(Path(a.espn_snapshot))
    m = build_matrix(json.loads(cf.read_text(encoding="utf-8")), as_of=a.as_of, log_entries=entries, espn_snapshot=snap)
    m["sources"] = sources
    Path(a.out_json).write_text(json.dumps(m, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    Path(a.out_md).write_text(to_markdown(m, sources), encoding="utf-8")
    print(json.dumps(m["counts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
