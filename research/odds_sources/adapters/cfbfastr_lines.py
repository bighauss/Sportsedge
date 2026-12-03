"""sportsdataverse/cfbfastR-data betting/csv/cfb_line_odds.csv.gz (repo DESCRIPTION
licence CC BY 4.0; upstream provenance = ESPN-style book list incl. 'consensus',
'SBR', offshore books 2006-2019, US books 2020-2025).  Rows are keyed by ESPN
game_id and ESPN team ids.  No quote timestamps: `lines`/`odds` are the last
value listed (archived_final_untimed); `opening_lines`/`opening_odds` are opening.
'Draft Kings' and 'DraftKings' both appear for the same game - both map to
draftkings and exact duplicates are dropped."""
from __future__ import annotations
import csv, gzip, os
from pathlib import Path
from ._base import Rejects, emit, num

SOURCE = "cfbfastr_cfb_line_odds"
DEFAULT = Path(os.environ.get("DATA_SOURCES_ROOT", "/workspace/data_sources")) / "raw" / "gh_contents" / \
    "sportsdataverse_cfbfastR-data" / "betting" / "csv" / "cfb_line_odds.csv.gz"
NONBOOK = {"consensus": "consensus:cfbfastr_listed", "sbr": "consensus:sbr_listed",
           "teamrankings": "consensus:teamrankings", "numberfire": "consensus:numberfire_projection"}


def _abbrs():
    import json
    t = json.loads((Path(__file__).parent.parent / "teams_espn.json").read_text())["CFB"]
    return {x["id"]: {x["abbreviation"].upper(), x["location"].upper(), x["displayName"].upper(),
                      x["shortDisplayName"].upper()} for x in t}


def _book(b):
    k = (b or "").strip().lower()
    if k in NONBOOK:
        return NONBOOK[k], True
    k = k.replace("draft kings", "draftkings")
    return "".join(ch if ch.isalnum() else "_" for ch in k).strip("_"), False


def _side(r, AB):
    desc = r["game_desc"] or ""
    away, home = desc.split("@", 1)
    abbr = (r["abbr"] or "").strip()
    if r["market_type"] == "total":
        return abbr.lower() if abbr.lower() in ("over", "under") else None
    if abbr == home:
        return "home"
    if abbr == away:
        return "away"
    hid = str(int(float(r["home_team_id"]))) if r["home_team_id"] else None
    aid = str(int(float(r["away_team_id"]))) if r["away_team_id"] else None
    u = abbr.upper()                              # older rows carry an abbreviation; exact match on ESPN ids only
    h, w = u in AB.get(hid, set()), u in AB.get(aid, set())
    return "home" if h and not w else "away" if w and not h else None


def load(path=DEFAULT, limit=None):
    rows, rej, seen = [], Rejects(), set()
    AB = _abbrs()
    op = gzip.open if str(path).endswith(".gz") else open
    raw = []
    with op(path, "rt", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            if not r["game_id"] or "@" not in (r["game_desc"] or ""):
                rej.add("no_game_id_or_desc")
                continue
            r["_side"] = _side(r, AB)
            raw.append(r)
    # pair completion: a 2-row team market (same game/book/market) with one side resolved
    # gives the other row the opposite side; anything else stays unresolved (never guessed)
    grp = {}
    for r in raw:
        if r["market_type"] != "total":
            grp.setdefault((r["game_id"], r["book"], r["market_type"]), []).append(r)
    for g in grp.values():
        if len(g) == 2:
            s0, s1 = g[0]["_side"], g[1]["_side"]
            if s0 and not s1:
                g[1]["_side"] = "away" if s0 == "home" else "home"
            elif s1 and not s0:
                g[0]["_side"] = "away" if s1 == "home" else "home"
            elif s0 and s0 == s1:
                g[0]["_side"] = g[1]["_side"] = None
    for r in raw:
        side = r["_side"]
        if side is None:
            rej.add("team_side_unresolved")
            continue
        away, home = r["game_desc"].split("@", 1)
        dt = (r["date_time"] or "").strip()
        iso = (dt[:19] + "Z") if dt.endswith("Z") else (dt.replace(" ", "T")[:19] if dt else None)
        book, cons = _book(r["book"])
        mt = r["market_type"]
        market = "total" if mt == "total" else "spread" if mt == "spread" else "moneyline" if mt == "money_line" else None
        if market is None:
            rej.add(f"market:{mt}")
            continue
        base = dict(source=SOURCE, sport="CFB", season=int(float(r["season"])), game_date=(iso or "")[:10] or None,
                    commence_utc=iso if dt.endswith("Z") else None, home_team_raw=home, away_team_raw=away,
                    home_team_id=(str(int(float(r["home_team_id"]))) if r["home_team_id"] else None),
                    away_team_id=(str(int(float(r["away_team_id"]))) if r["away_team_id"] else None),
                    sportsbook=book, sportsbook_raw=r["book"], is_consensus=cons, timestamp_utc=None,
                    source_event_id=str(int(float(r["game_id"]))), source_file="cfb_line_odds.csv.gz", period="fg",
                    market=market, side=side,
                    note=None if dt.endswith("Z") else "date_time has no timezone (pre-2020 rows)")
        for kind, trust, lc, oc in (("last_listed", "archived_final_untimed", "lines", "odds"),
                                    ("open", "opening", "opening_lines", "opening_odds")):
            line, price = num(r[lc]), num(r[oc])
            if line is None and price is None:
                continue
            key = (base["source_event_id"], book, market, side, kind)
            if key in seen:
                rej.add("duplicate_book_alias_row")
                continue
            seen.add(key)
            emit(rows, rej, **base, line=line, price_american=price, timestamp_kind=kind, close_trust=trust)
    return rows, rej
