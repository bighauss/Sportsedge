"""Pre-run QB check: nflverse listed starter vs ESPN depth chart (warning only; PAPER / 0u).

On 2026-12-20 nflverse still listed injured/benched starters for JAX and MIA; the runner's qb_new fill
would have used them. This tool reports, per slate team: nflverse listed QB, the team's modal starter
over its last `window` completed games (by name), the ESPN expected starter (first depth-chart QB not
listed Out/Doubtful/IR/Suspension), and the qb_new value each source implies. It changes nothing: a
disagreement is a WARNING for the operator, who may set away_qb_new/home_qb_new on the board.

Source: https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/<id>/depthcharts (public JSON;
raw bytes, sha256 and UTC capture time are saved by `fetch`).
"""
import csv
import hashlib
import json
import re
import time
import urllib.request
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
UA = {"User-Agent": "sportsedge-research"}
ESPN_ALIAS = {"WSH": "WAS", "LAR": "LA"}
TEAM_ALIAS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
NOT_STARTING = {"out", "doubtful", "injured reserve", "ir", "suspension", "physically unable to perform"}


def norm(name):
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", (name or "").lower())
    return re.sub(r"[^a-z]", "", n)


def expected_starter(depthchart):
    """(name, flag). flag '' when clear; 'QUESTIONABLE' when the chosen QB is questionable;
    'NO_QB' when the chart has no usable QB."""
    for f in depthchart.get("depthchart", []):
        qb = f.get("positions", {}).get("qb")
        if not qb:
            continue
        for a in qb.get("athletes", []):
            st = {str(i.get("status", "")).lower() for i in a.get("injuries", [])}
            if st & NOT_STARTING:
                continue
            return a["displayName"], ("QUESTIONABLE" if "questionable" in st else "")
        break
    return None, "NO_QB"


def _team(t):
    return TEAM_ALIAS.get(t, t)


def eastern_day(asof_utc):
    """nflverse gameday is the US Eastern date, so asof is compared on that calendar (as runit_nfl does)."""
    t = datetime.fromisoformat(asof_utc.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("asof_utc must include a timezone")
    return t.astimezone(ZoneInfo("America/New_York")).date().isoformat()


def history_state(history_csv, asof_utc, window=8):
    """(modal starter name per team over last `window` completed games before asof day, upcoming rows)."""
    rows = list(csv.DictReader(open(history_csv)))
    day = eastern_day(asof_utc)
    done = sorted((r for r in rows if r.get("away_score") not in ("", None) and r.get("home_score") not in ("", None)
                   and r.get("gameday", "") < day), key=lambda r: (r["gameday"], r.get("gametime", "")))
    hist = defaultdict(lambda: deque(maxlen=window))
    for r in done:
        for s in ("home", "away"):
            hist[_team(r[s + "_team"])].append(r.get(s + "_qb_name", ""))
    modal = {t: (Counter(h).most_common(1)[0][0] if len(h) >= 3 else None) for t, h in hist.items()}
    upcoming = [r for r in rows if r.get("gameday", "") >= day and r.get("away_score", "") == ""]
    return modal, upcoming


def check(slate, history_csv, asof_utc, charts, window=8):
    """charts: {team abbr: depthchart dict}. Returns list of per-team dicts with a `warning` field."""
    modal, upcoming = history_state(history_csv, asof_utc, window)
    out = []
    for x in slate:
        a, h = _team(x["away"]), _team(x["home"])
        hits = sorted((r for r in upcoming if _team(r["away_team"]) == a and _team(r["home_team"]) == h),
                      key=lambda r: r["gameday"])
        r = hits[0] if hits else {}
        for side, team in (("away", a), ("home", h)):
            listed = r.get(side + "_qb_name") or None
            m = modal.get(team)
            espn, flag = expected_starter(charts[team]) if team in charts else (None, "NO_CHART")
            nv_new = int(m is not None and listed is not None and norm(listed) != norm(m))
            es_new = None if espn is None else int(m is not None and norm(espn) != norm(m))
            warn = []
            if not hits:
                warn.append("NO_NFLVERSE_ROW")
            if flag:
                warn.append(flag)
            if espn is not None and listed is not None and norm(espn) != norm(listed):
                warn.append("LISTED_QB_DISAGREES")
            if es_new is not None and es_new != nv_new:
                warn.append("QB_NEW_DISAGREES")
            out.append(dict(game=f"{x['away']}@{x['home']}", side=side, team=team, nflverse_listed=listed,
                            modal_last_n=m, espn_expected=espn, qb_new_nflverse=nv_new, qb_new_espn=es_new,
                            board_value=x.get(side + "_qb_new"), warning=",".join(warn)))
    return out


def fetch(teams, out_dir):
    """Fetch depth charts for `teams` (canonical abbrs) into out_dir; returns {team: chart} and writes
    manifest.json with url, sha256 and UTC capture time per file."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(f"{BASE}/teams", headers=UA)
    listing = json.loads(urllib.request.urlopen(req, timeout=30).read())
    ids = {}
    for t in listing["sports"][0]["leagues"][0]["teams"]:
        ab = t["team"]["abbreviation"]
        ids[ESPN_ALIAS.get(ab, ab)] = t["team"]["id"]
    charts, man = {}, []
    for team in sorted(set(teams)):
        if team not in ids:
            man.append(dict(team=team, error="NO_ESPN_TEAM_ID"))
            continue
        url = f"{BASE}/teams/{ids[team]}/depthcharts"
        raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
        cap = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = out_dir / f"depthchart_{team}.json"
        p.write_bytes(raw)
        man.append(dict(team=team, url=url, file=p.name, sha256=hashlib.sha256(raw).hexdigest(), captured_utc=cap))
        charts[team] = json.loads(raw)
        time.sleep(0.25)
    (out_dir / "manifest.json").write_text(json.dumps(man, indent=1))
    return charts


def load_dir(d):
    return {p.stem.split("_", 1)[1]: json.loads(p.read_text()) for p in Path(d).glob("depthchart_*.json")}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--board", required=True)
    ap.add_argument("--history", required=True, help="nflverse games.csv")
    ap.add_argument("--asof", required=True, help="UTC ISO time of the run")
    ap.add_argument("--charts", required=True, help="directory of depthchart_<TEAM>.json")
    ap.add_argument("--fetch", action="store_true", help="fetch charts into --charts first")
    a = ap.parse_args()
    slate = json.loads(Path(a.board).read_text())["games"]
    teams = [_team(t) for g in slate for t in (g["away"], g["home"])]
    charts = fetch(teams, a.charts) if a.fetch else load_dir(a.charts)
    rows = check(slate, a.history, a.asof, charts)
    for r in rows:
        print(f"{r['game']:<9} {r['team']:<4} nflverse={r['nflverse_listed']!s:<20} espn={r['espn_expected']!s:<20} "
              f"qb_new nv={r['qb_new_nflverse']} espn={r['qb_new_espn']} board={r['board_value']} {r['warning']}")
    print(f"warnings: {sum(bool(r['warning']) for r in rows)} of {len(rows)} team rows")
