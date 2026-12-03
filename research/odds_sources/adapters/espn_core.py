"""ESPN core odds API (sports.core.api.espn.com .../events/{id}/competitions/{id}/odds),
read from a verbatim on-disk cache.  Pregame providers only: 'DraftKings' (id 100)
and 'ESPN BET' (id 58).  The '- Live Odds' providers (ids 200, 59) are in-game
and are excluded.  ESPN exposes open/close/current blocks with NO timestamps,
and our cache was read after the games => close is asserted_close_untimed.
Undocumented public endpoint (no key); not an authenticated book feed.
"""
from ._base import Rejects, emit, et_date, num, season_end_year
from pathlib import Path
import json, os

SOURCE = "espn_core_odds"
PREGAME = {"100": "draftkings", "58": "espn_bet"}
LIVE = {"200", "59"}
DEFAULT_RAW = Path(os.environ.get("ESPN_CBB_RAW", "/workspace/cbb_audit_grok/espn_raw"))  # read-only cache


def _am(block, key):
    try:
        v = block[key].get("american") or block[key].get("alternateDisplayValue")
        return num(str(v).replace("+", "")) if v not in (None, "", "EVEN") else (100.0 if v == "EVEN" else None)
    except (KeyError, AttributeError, TypeError):
        return None


def events_from_scoreboards(sb_dir: Path):
    ev = {}
    for p in sorted(sb_dir.glob("*.json")):
        for e in json.load(open(p)).get("events", []):
            c = e["competitions"][0]
            t = {x["homeAway"]: x["team"] for x in c["competitors"]}
            if "home" in t and "away" in t:
                ev[e["id"]] = dict(date=e["date"], neutral=c.get("neutralSite"), home=t["home"], away=t["away"],
                                   status=c.get("status", {}).get("type", {}).get("name"))
    return ev


def load(raw=DEFAULT_RAW, sport="CBB", limit=None, exclude_dates=None, event_ids=None):
    """exclude_dates: optional (start, end) ISO date strings to drop (e.g. a spent holdout)."""
    rows, rej = [], Rejects()
    raw = Path(raw)
    if not (raw / "odds").exists():
        return rows, rej
    ev = events_from_scoreboards(raw / "sb")
    for i, p in enumerate(sorted((raw / "odds").glob("*.json"))):
        if limit and i >= limit:
            break
        eid = p.stem
        if event_ids and eid not in event_ids:
            continue
        e = ev.get(eid)
        if e is None:
            rej.add("no_scoreboard_event")
            continue
        try:
            d = et_date(e["date"])  # D12: local (ET) game date, so the holdout window is applied on the right day
        except ValueError:
            rej.add("bad_event_date")
            continue
        if exclude_dates and exclude_dates[0] <= d <= exclude_dates[1]:
            rej.add("excluded_date_window")
            continue
        for it in json.load(open(p)).get("items", []):
            pid = it.get("provider", {}).get("id")
            if pid in LIVE:
                rej.add("live_provider_excluded")
                continue
            if pid not in PREGAME:
                rej.add(f"provider_{pid}")
                continue
            c = dict(source=SOURCE, sport=sport, season=season_end_year(d, sport), game_date=d, commence_utc=e["date"],
                     home_team_raw=e["home"]["displayName"], away_team_raw=e["away"]["displayName"],
                     home_team_id=e["home"]["id"], away_team_id=e["away"]["id"], sportsbook=PREGAME[pid],
                     sportsbook_raw=it["provider"]["name"], is_consensus=False, timestamp_utc=None,
                     source_event_id=eid, source_file=f"odds/{p.name}", period="fg")
            ho, ao = it.get("homeTeamOdds", {}), it.get("awayTeamOdds", {})
            for kind, trust in (("open", "opening"), ("close", "asserted_close_untimed")):
                hb, ab = ho.get(kind) or {}, ao.get(kind) or {}
                k = dict(c, timestamp_kind=kind, close_trust=trust)
                hs = _am(hb, "pointSpread")
                if hs is not None:
                    emit(rows, rej, **k, market="spread", side="home", line=hs, price_american=_am(hb, "spread"))
                    emit(rows, rej, **k, market="spread", side="away", line=-hs, price_american=_am(ab, "spread"))
                hm, am_ = _am(hb, "moneyLine"), _am(ab, "moneyLine")
                if hm is not None or am_ is not None:
                    emit(rows, rej, **k, market="moneyline", side="home", line=None, price_american=hm)
                    emit(rows, rej, **k, market="moneyline", side="away", line=None, price_american=am_)
                tb = (it.get(kind) or {}).get("total") or {}
                ob, ub = (it.get(kind) or {}).get("over") or {}, (it.get(kind) or {}).get("under") or {}
                tl = num(str(tb.get("american") or tb.get("alternateDisplayValue") or "").lstrip("ou")) if tb else None
                if tl is None and kind == "close":
                    tl = num(it.get("overUnder"))
                    if tl is not None:
                        emit(rows, rej, **k, market="total", side="over", line=tl, price_american=num(it.get("overOdds")),
                             note="top-level overUnder (ESPN 'current')")
                        emit(rows, rej, **k, market="total", side="under", line=tl, price_american=num(it.get("underOdds")),
                             note="top-level overUnder (ESPN 'current')")
                        continue
                if tl is not None:
                    emit(rows, rej, **k, market="total", side="over", line=tl, price_american=_am({"x": ob}, "x") if ob else None)
                    emit(rows, rej, **k, market="total", side="under", line=tl, price_american=_am({"x": ub}, "x") if ub else None)
    return rows, rej
