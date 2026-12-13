#!/usr/bin/env python3
"""MLB StatsAPI second source + two-source grader for PAPER research, OFFLINE by default.

Reads original MLB StatsAPI ``/api/v1.1/game/{gamePk}/feed/live`` bytes
(gameData.status + liveData.linescore + liveData.boxscore) as an independent
second source to the ESPN summary staged by ``espn_final_evidence``. A market
is graded only when BOTH sources produce the same result; any difference is
DISAGREE and anything uncertain is NO_GRADE with a named reason. Never changes
odds, CLV, the paper ledger or frozen v5; nothing here is official settlement.

Book-rule constants below are NOT present in repository docs, so every grade
they influence carries ``rule_label = UNVERIFIED_DK_RULE``. Reference to check
before any promotion: DraftKings Sportsbook "Baseball" house rules
(sportsbook.draftkings.com/help/sports-betting-rules) -- not fetched here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from sportsedge.validation.espn_final_evidence import NoRedirect, Reject
from sportsedge.validation.paper_ledger import Blocked, strict_json, time_utc

STATSAPI_BASE = "https://statsapi.mlb.com/api/v1.1/game/"
MAX_RAW = 8_000_000
RULE_LABEL = "UNVERIFIED_DK_RULE"
# UNVERIFIED_DK_RULE constants (see module docstring).
REGULATION_INNINGS = 9          # totals / run line / team totals / props need 9 (8.5 home lead)
ML_OFFICIAL_INNINGS = 5         # moneyline official after 5 (4.5 with home lead)
F5_INNINGS = 5                  # F5 markets need five complete innings
F5_ML_TIE = "P"                 # two-way F5 moneyline pushes on a tie
RESULTS = ("W", "L", "P", "VOID", "NO_GRADE", "DISAGREE")

PITCHER_STATS = {"P_K": "strikeOuts", "P_OUTS": "outs", "P_H": "hits", "P_ER": "earnedRuns",
                 "P_BB": "baseOnBalls", "P_HR": "homeRuns", "P_PITCHES": "numberOfPitches"}
BATTER_STATS = {"B_H": "hits", "B_TB": "totalBases", "B_HR": "homeRuns", "B_R": "runs",
                "B_RBI": "rbi", "B_BB": "baseOnBalls", "B_SB": "stolenBases",
                "B_2B": "doubles", "B_3B": "triples", "B_1B": None}
# ESPN MLB boxscore labels that can confirm a stat; others stay single-source -> NO_GRADE.
ESPN_PITCH = {"P_K": "K", "P_H": "H", "P_ER": "ER", "P_BB": "BB", "P_HR": "HR",
              "P_OUTS": "IP", "P_PITCHES": "PC"}
ESPN_BAT = {"B_H": "H", "B_HR": "HR", "B_R": "R", "B_RBI": "RBI", "B_BB": "BB"}
_IP = re.compile(r"^(0|[1-9][0-9]?)\.([012])$")
_INT = re.compile(r"^(?:0|[1-9][0-9]{0,3})$")


def _nonneg(v, label):
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 9999:
        raise Reject(label + "_INVALID")
    return v


def _doc(raw, label):
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_RAW:
        raise Reject(label + "_RAW_BYTES_EMPTY_OR_TOO_LARGE")
    try:
        doc = strict_json(raw)
    except Blocked as exc:
        raise Reject(label + "_INVALID_OR_DUPLICATE_JSON") from exc
    if not isinstance(doc, dict):
        raise Reject(label + "_UNEXPECTED_SHAPE")
    return doc


def _status_class(status, scheduled):
    """FINAL / SHORTENED / HOLD:<reason> from StatsAPI gameData.status."""
    if not isinstance(status, dict):
        return "HOLD:STATUS_MISSING"
    detailed = status.get("detailedState")
    if scheduled != REGULATION_INNINGS:
        return "HOLD:SCHEDULED_INNINGS_NOT_9"
    if status.get("abstractGameState") != "Final":
        return "HOLD:NOT_FINAL"
    if detailed == "Final" and status.get("codedGameState") == "F":
        return "FINAL"
    if isinstance(detailed, str) and detailed.startswith("Completed Early"):
        return "SHORTENED"
    return "HOLD:STATUS_" + re.sub(r"[^A-Z0-9]+", "_", str(detailed).upper()).strip("_")


def _innings(raw_innings):
    """List of [away, home]; an unplayed half is None. Order and halves validated."""
    if not isinstance(raw_innings, list) or not raw_innings or len(raw_innings) > 30:
        raise Reject("STATSAPI_INNINGS_MISSING")
    out = []
    for idx, inn in enumerate(raw_innings, 1):
        if not isinstance(inn, dict) or inn.get("num") != idx:
            raise Reject("STATSAPI_INNING_ORDER_MISMATCH")
        pair = []
        for side in ("away", "home"):
            half = inn.get(side)
            if not isinstance(half, dict):
                raise Reject("STATSAPI_INNING_HALF_MISSING")
            pair.append(_nonneg(half["runs"], "STATSAPI_INNING_RUNS") if "runs" in half else None)
        if pair[0] is None:
            raise Reject("STATSAPI_TOP_HALF_UNPLAYED")
        if pair[1] is None and idx != len(raw_innings):
            raise Reject("STATSAPI_MID_GAME_HALF_UNPLAYED")
        out.append(pair)
    return out


def inspect_statsapi(raw, *, game_pk, observed_utc):
    """Stage a StatsAPI feed/live original. Candidate only, not official settlement."""
    if not isinstance(game_pk, int) or isinstance(game_pk, bool) or not 0 < game_pk < 10**8:
        raise Reject("GAME_PK_INVALID")
    try:
        clock = time_utc(observed_utc)
    except Blocked as exc:
        raise Reject("OBSERVED_UTC_INVALID") from exc
    doc = _doc(raw, "STATSAPI")
    game, live = doc.get("gameData"), doc.get("liveData")
    if not isinstance(game, dict) or not isinstance(live, dict):
        raise Reject("STATSAPI_FEED_SHAPE")
    if (game.get("game") or {}).get("pk") != game_pk or doc.get("gamePk", game_pk) != game_pk:
        raise Reject("STATSAPI_GAME_PK_MISMATCH")
    try:
        start = time_utc((game.get("datetime") or {}).get("dateTime"))
    except Blocked as exc:
        raise Reject("STATSAPI_START_MISSING") from exc
    if clock <= start:
        raise Reject("OBSERVATION_NOT_POSTGAME")
    line = live.get("linescore")
    if not isinstance(line, dict):
        raise Reject("STATSAPI_LINESCORE_MISSING")
    innings = _innings(line.get("innings"))
    teams = line.get("teams") or {}
    finals = [_nonneg((teams.get(s) or {}).get("runs"), "STATSAPI_FINAL_RUNS") for s in ("away", "home")]
    for i in (0, 1):
        if sum(p[i] or 0 for p in innings) != finals[i]:
            raise Reject("STATSAPI_INNING_SUM_NOT_FINAL")
    ids = {}
    for side in ("away", "home"):
        tid = ((game.get("teams") or {}).get(side) or {}).get("id")
        if not isinstance(tid, int) or isinstance(tid, bool):
            raise Reject("STATSAPI_TEAM_ID_MISSING")
        ids[side] = tid
    if ids["away"] == ids["home"]:
        raise Reject("SAME_HOME_AND_AWAY_ID")
    status = _status_class(game.get("status"), line.get("scheduledInnings"))
    return {"source": "MLB_STATSAPI_FEED_LIVE", "game_pk": game_pk,
            "source_original_sha256": hashlib.sha256(raw).hexdigest(),
            "local_observation_utc": clock.isoformat(), "start_utc": start.isoformat(),
            "provider_publication_authenticated": False, "status": status,
            "team_ids": ids, "innings": innings, "final": finals,
            "players": _statsapi_players(live.get("boxscore"))}


def _statsapi_players(box):
    """mlbam id -> {name, side, batted, started_pitching, batting, pitching}; dup ids -> None."""
    out = {}
    if not isinstance(box, dict):
        return out
    for side in ("away", "home"):
        team = (box.get("teams") or {}).get(side)
        if not isinstance(team, dict):
            continue
        pitchers = team.get("pitchers") if isinstance(team.get("pitchers"), list) else []
        batters = team.get("batters") if isinstance(team.get("batters"), list) else []
        for key, p in (team.get("players") or {}).items():
            person = (p or {}).get("person") or {}
            pid = person.get("id")
            if not isinstance(pid, int) or key != f"ID{pid}":
                continue
            stats = (p.get("stats") or {})
            rec = {"name": person.get("fullName"), "side": side, "batted": pid in batters,
                   "started_pitching": bool(pitchers) and pitchers[0] == pid,
                   "batting": stats.get("batting") or {}, "pitching": stats.get("pitching") or {}}
            out[pid] = None if pid in out else rec
    return out


def espn_innings(candidate):
    """[away, home] innings from an espn_final_evidence candidate (extras aggregated)."""
    periods = candidate["periods"]
    inns = [[periods[f"I{i}"][1], periods[f"I{i}"][0]] for i in range(1, 10)]
    if "EXTRA" in periods:
        inns.append([periods["EXTRA"][1], periods["EXTRA"][0]])
    return inns


def _complete(innings, n):
    return len(innings) >= n and all(None not in p for p in innings[:n])


def _official(innings, status, need):
    """True when ``need`` innings are complete, or need-0.5 with the home side leading."""
    if status not in ("FINAL", "SHORTENED"):
        return False
    if _complete(innings, need):
        return True
    if len(innings) == need and innings[need - 1][1] is None:
        away = sum(p[0] for p in innings)
        home = sum(p[1] or 0 for p in innings)
        return home > away
    return False


def _valid_line(line):
    return (isinstance(line, (int, float)) and not isinstance(line, bool)
            and (isinstance(line, int) or math.isfinite(line)))


def _ou(value, side, line):
    if side not in ("over", "under") or not _valid_line(line):
        raise Reject("OU_SELECTION_INVALID")
    if value == line:
        return "P"
    return "W" if (value > line) == (side == "over") else "L"


def _grade(result, reason=None):
    return {"result": result, "reason": reason, "rule_label": RULE_LABEL}


def grade_game(market, innings, status):
    """Grade one game market from one source's innings. Unchecked -> NO_GRADE."""
    if status not in ("FINAL", "SHORTENED"):
        return _grade("NO_GRADE", status)
    kind, side = market.get("market"), market.get("side")
    totals = [sum(p[i] or 0 for p in innings) for i in (0, 1)]
    regulation = status == "FINAL" and _official(innings, status, REGULATION_INNINGS)
    if kind == "ML":
        if side not in ("away", "home"):
            raise Reject("ML_SIDE_INVALID")
        if not _official(innings, status, ML_OFFICIAL_INNINGS):
            return _grade("NO_GRADE", "ML_NOT_OFFICIAL")
        if totals[0] == totals[1]:
            return _grade("NO_GRADE", "TIED_FINAL")
        return _grade("W" if (totals[1] > totals[0]) == (side == "home") else "L")
    if kind in ("RL", "TOTAL", "TEAM_TOTAL"):
        if not regulation:
            return _grade("NO_GRADE", "REGULATION_NOT_COMPLETE")
        if kind == "TOTAL":
            return _grade(_ou(sum(totals), side, market.get("line")))
        if kind == "TEAM_TOTAL":
            team = market.get("team")
            if team not in ("away", "home"):
                raise Reject("TEAM_INVALID")
            return _grade(_ou(totals[team == "home"], side, market.get("line")))
        if side not in ("away", "home"):
            raise Reject("RL_SIDE_INVALID")
        margin = (totals[1] - totals[0]) * (1 if side == "home" else -1)
        line = market.get("line")
        if not _valid_line(line):
            raise Reject("RL_LINE_INVALID")
        adj = margin + line
        return _grade("P" if adj == 0 else ("W" if adj > 0 else "L"))
    if kind in ("F5_ML", "F5_TOTAL"):
        if kind == "F5_ML" and side not in ("away", "home"):
            raise Reject("F5_ML_SIDE_INVALID")
        if not _complete(innings, F5_INNINGS):
            return _grade("NO_GRADE", "F5_NOT_COMPLETE")
        f5 = [sum(p[i] for p in innings[:F5_INNINGS]) for i in (0, 1)]
        if kind == "F5_TOTAL":
            return _grade(_ou(sum(f5), side, market.get("line")))
        if f5[0] == f5[1]:
            return _grade(F5_ML_TIE, "F5_TIE")
        return _grade("W" if (f5[1] > f5[0]) == (side == "home") else "L")
    if kind in ("NRFI", "YRFI"):
        if not _complete(innings, 1):
            return _grade("NO_GRADE", "FIRST_INNING_NOT_COMPLETE")
        scored = sum(innings[0]) > 0
        return _grade("W" if scored == (kind == "YRFI") else "L")
    if kind == "INNING_TOTAL":
        n = market.get("inning")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 9:
            raise Reject("INNING_INVALID")
        if not _complete(innings, n):
            return _grade("NO_GRADE", "INNING_NOT_COMPLETE")
        return _grade(_ou(sum(innings[n - 1]), side, market.get("line")))
    return _grade("NO_GRADE", "MARKET_NOT_SUPPORTED")


def _espn_status(candidate):
    return "FINAL" if candidate.get("final_status") == "FINAL" else "HOLD:ESPN_NOT_FINAL"


def _identity(espn_report, statsapi, crosswalk):
    """Operator crosswalk must tie ESPN event/teams to gamePk/teams exactly."""
    cand = espn_report["candidate"]
    want = {"espn_event_id": cand["event_id"], "game_pk": statsapi["game_pk"],
            "espn_home_id": cand["home_id"], "espn_away_id": cand["away_id"],
            "mlb_home_id": statsapi["team_ids"]["home"], "mlb_away_id": statsapi["team_ids"]["away"]}
    if not isinstance(crosswalk, dict) or any(crosswalk.get(k) != v for k, v in want.items()):
        return "IDENTITY_CROSSWALK_MISMATCH"
    if espn_report.get("source_original_sha256") == statsapi["source_original_sha256"]:
        return "SOURCES_NOT_INDEPENDENT"
    return None


def two_source_game(market, espn_report, statsapi, crosswalk):
    """ESPN and StatsAPI must agree on result (and final score) else DISAGREE."""
    bad = _identity(espn_report, statsapi, crosswalk)
    if bad:
        return _grade("NO_GRADE", bad)
    e_inn = espn_innings(espn_report["candidate"])
    e = grade_game(market, e_inn, _espn_status(espn_report["candidate"]))
    s = grade_game(market, statsapi["innings"], statsapi["status"])
    finals_e = [sum(p[i] for p in e_inn) for i in (0, 1)]
    if s["result"] == "NO_GRADE":
        return s
    if finals_e != statsapi["final"]:
        return _grade("DISAGREE", "FINAL_SCORE_DISAGREE")
    if e["result"] != s["result"]:
        return _grade("DISAGREE", f"RESULT_DISAGREE:ESPN={e['result']}:STATSAPI={s['result']}")
    return {**s, "sources": [espn_report["source_original_sha256"], statsapi["source_original_sha256"]]}


def norm_name(name):
    if not isinstance(name, str):
        return None
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]+", "", s.replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def espn_players(raw):
    """ESPN athlete id -> {name, team_id, batting, pitching}; dup -> None."""
    doc = _doc(raw, "ESPN")
    out = {}
    for team in (doc.get("boxscore") or {}).get("players") or []:
        team_id = ((team or {}).get("team") or {}).get("id")
        for group in (team or {}).get("statistics") or []:
            kind = (group or {}).get("type") or (group or {}).get("name")
            labels = (group or {}).get("labels")
            if kind not in ("batting", "pitching") or not isinstance(labels, list):
                continue
            labels_valid = all(isinstance(label, str) and label for label in labels)
            labels_valid = labels_valid and len(labels) == len(set(labels))
            for ath in group.get("athletes") or []:
                a = (ath or {}).get("athlete") or {}
                aid, stats = str(a.get("id", "")), ath.get("stats")
                if not aid or not isinstance(stats, list) or len(stats) != len(labels):
                    continue
                rec = out.setdefault(aid, {"name": a.get("displayName"), "team_id": team_id,
                                           "batting": None, "pitching": None})
                if rec is None or rec["team_id"] != team_id or rec[kind] is not None:
                    out[aid] = None
                    continue
                rec[kind] = dict(zip(labels, stats)) if labels_valid else {}
    return out


def _espn_value(stat, rec):
    if stat in ESPN_PITCH:
        v = (rec.get("pitching") or {}).get(ESPN_PITCH[stat])
        if stat == "P_OUTS":
            m = _IP.fullmatch(v) if isinstance(v, str) else None
            return int(m.group(1)) * 3 + int(m.group(2)) if m else None
    else:
        v = (rec.get("batting") or {}).get(ESPN_BAT[stat])
    return int(v) if isinstance(v, str) and _INT.fullmatch(v) else None


def _statsapi_value(stat, rec):
    if stat in PITCHER_STATS:
        v = rec["pitching"].get(PITCHER_STATS[stat])
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
    b = rec["batting"]
    if stat == "B_1B":
        parts = [b.get(k) for k in ("hits", "doubles", "triples", "homeRuns")]
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in parts):
            return None
        return parts[0] - parts[1] - parts[2] - parts[3] if parts[0] >= sum(parts[1:]) else None
    v = b.get(BATTER_STATS[stat])
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def two_source_player(prop, espn_report, espn_raw, statsapi, crosswalk):
    """Player prop graded from StatsAPI boxscore, confirmed by ESPN boxscore."""
    bad = _identity(espn_report, statsapi, crosswalk)
    if bad:
        return _grade("NO_GRADE", bad)
    if hashlib.sha256(espn_raw).hexdigest() != espn_report.get("source_original_sha256"):
        return _grade("NO_GRADE", "ESPN_RAW_HASH_MISMATCH")
    stat = prop.get("stat")
    if stat not in PITCHER_STATS and stat not in BATTER_STATS:
        return _grade("NO_GRADE", "PLAYER_STAT_NOT_SUPPORTED")
    if not (statsapi["status"] == "FINAL"
            and _official(statsapi["innings"], "FINAL", REGULATION_INNINGS)):
        return _grade("NO_GRADE", "REGULATION_NOT_COMPLETE")
    candidate = espn_report["candidate"]
    if _espn_status(candidate) != "FINAL":
        return _grade("NO_GRADE", "HOLD:ESPN_NOT_FINAL")
    e_inn = espn_innings(candidate)
    if [sum(p[i] for p in e_inn) for i in (0, 1)] != statsapi["final"]:
        return _grade("DISAGREE", "FINAL_SCORE_DISAGREE")
    mlbam = prop.get("mlbam_id")
    if mlbam not in statsapi["players"]:
        return _grade("NO_GRADE", "PLAYER_NOT_IN_STATSAPI_BOXSCORE")
    rec = statsapi["players"][mlbam]
    if rec is None:
        return _grade("NO_GRADE", "PLAYER_DUPLICATE_IN_STATSAPI")
    source_name, prop_name = norm_name(rec["name"]), norm_name(prop.get("name"))
    if not source_name or not prop_name:
        return _grade("NO_GRADE", "PLAYER_NAME_UNAVAILABLE")
    if source_name != prop_name:
        return _grade("NO_GRADE", "PROP_NAME_NOT_STATSAPI_NAME")
    if stat in PITCHER_STATS and not rec["started_pitching"]:
        return _grade("VOID", "PITCHER_DID_NOT_START")
    if stat in BATTER_STATS and not rec["batted"]:
        return _grade("VOID", "PLAYER_DID_NOT_PLAY")
    if stat not in ESPN_BAT and stat not in ESPN_PITCH:
        return _grade("NO_GRADE", "ESPN_STAT_UNAVAILABLE_SINGLE_SOURCE")
    eplayers = espn_players(espn_raw)
    erec = eplayers.get(str(prop.get("espn_id", "")))
    if erec is None:
        return _grade("NO_GRADE", "PLAYER_MISSING_OR_DUPLICATE_IN_ESPN")
    if not erec["team_id"]:
        return _grade("NO_GRADE", "ESPN_PLAYER_TEAM_UNAVAILABLE")
    if str(erec["team_id"]) != str(candidate[f"{rec['side']}_id"]):
        return _grade("DISAGREE", "PLAYER_TEAM_DISAGREE")
    espn_name = norm_name(erec["name"])
    if not espn_name:
        return _grade("NO_GRADE", "PLAYER_NAME_UNAVAILABLE")
    if espn_name != source_name:
        return _grade("DISAGREE", "PLAYER_NAME_DISAGREE")
    sv, ev = _statsapi_value(stat, rec), _espn_value(stat, erec)
    if sv is None or ev is None:
        return _grade("NO_GRADE", "PLAYER_STAT_MISSING")
    if sv != ev:
        return _grade("DISAGREE", f"STAT_DISAGREE:ESPN={ev}:STATSAPI={sv}")
    return {**_grade(_ou(sv, prop.get("side"), prop.get("line"))), "value": sv,
            "sources": [espn_report["source_original_sha256"], statsapi["source_original_sha256"]]}


def fetch_feed(game_pk):
    """Fetch StatsAPI feed/live original bytes. Fails closed; no proxy workaround."""
    if not isinstance(game_pk, int) or not 0 < game_pk < 10**8:
        raise Reject("GAME_PK_INVALID")
    url = f"{STATSAPI_BASE}{game_pk}/feed/live"
    req = Request(url, headers={"Accept": "application/json", "Accept-Encoding": "identity",
                                "User-Agent": "SportsEdge-Paper-Results/1.0"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            if response.status != 200 or response.geturl() != url:
                raise Reject("STATSAPI_REDIRECT_OR_HTTP_INVALID")
            raw = response.read(MAX_RAW + 1)
    except HTTPError as exc:
        raise Reject("STATSAPI_HTTP_" + str(exc.code)) from None
    except (OSError, URLError, TimeoutError):
        raise Reject("STATSAPI_FETCH_UNAVAILABLE") from None
    return raw, url


def main(argv=None):
    ap = argparse.ArgumentParser(description="Stage an MLB StatsAPI feed/live original (PAPER only).")
    ap.add_argument("--game-pk", type=int, required=True)
    ap.add_argument("--import-raw", help="already saved original feed/live bytes")
    ap.add_argument("--observed-utc", required=True)
    ap.add_argument("--fetch", action="store_true", help="live fetch from statsapi.mlb.com")
    ap.add_argument("--save-raw", help="write fetched original bytes here")
    a = ap.parse_args(argv)
    try:
        if a.fetch == bool(a.import_raw):
            raise Reject("EXACTLY_ONE_OF_FETCH_OR_IMPORT_RAW")
        if a.fetch:
            raw, _ = fetch_feed(a.game_pk)
            if a.save_raw:
                with open(a.save_raw, "xb") as fh:
                    fh.write(raw)
        else:
            with open(a.import_raw, "rb") as fh:
                raw = fh.read(MAX_RAW + 1)
        report = inspect_statsapi(raw, game_pk=a.game_pk, observed_utc=a.observed_utc)
    except (Reject, OSError) as exc:
        print(json.dumps({"status": "REJECTED", "reason": str(exc)}))
        return 2
    report = {k: v for k, v in report.items() if k != "players"} | {"player_count": len(report["players"])}
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
