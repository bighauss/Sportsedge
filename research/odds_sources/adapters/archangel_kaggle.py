"""archangel0x01 Kaggle datasets (uploader-asserted MIT; "collected Oct 2026 by
web scraping publicly accessible odds comparison sites").
* NFL/MLB bookmaker_odds: provider list (ESPN BET, Caesars Sportsbook (New Jersey),
  numberFire, TeamRankings, Consensus, Westgate ...) matches ESPN's core odds
  provider catalogue => treat as ESPN-DERIVED until the cross-check says
  otherwise (it is NOT an independent source).  price_type open/close/last_listed.
* CBB closing_odds: moneyline (European/offshore books) with last_update_utc; only
  game dates (no tip times), so pre-commence cannot be verified.
Book names kept exactly ('DraftKings (old)' != 'DraftKings').
"""
from ._base import RAW, Rejects, emit, num, season_end_year
import csv

SOURCE = "archangel0x01_kaggle"
BASE = RAW / "kaggle"
# Non-sportsbook providers (consensus / model projections) - never treated as a book.
NONBOOK = {"consensus": "consensus:espn_listed", "teamrankings": "consensus:teamrankings",
           "teamrankings consensus": "consensus:teamrankings", "numberfire": "consensus:numberfire_projection",
           "accuscore": "consensus:accuscore_projection"}
TRUST = {"open": "opening", "close": "asserted_close_untimed", "last_listed": "archived_final_untimed"}


def _games(p):
    with open(p, newline="") as f:
        return {r["game_id"]: r for r in csv.DictReader(f)}


def load(base=BASE, limit=None, sports=("NFL", "MLB", "CBB"), dirs=None):
    """dirs: optional {sport: path-to-files-dir} override (tests)."""
    rows, rej = [], Rejects()
    for sp, d in (("NFL", "archangel0x01_nfl-sportsbook-odds-and-results"), ("MLB", "archangel0x01_mlb-sportsbook-odds-and-results")):
        if sp not in sports:
            continue
        p = (dirs or {}).get(sp) or (base / d / "files")
        if not (p / "bookmaker_odds.csv").exists():
            continue
        g = _games(p / "games.csv")
        with open(p / "bookmaker_odds.csv", newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if limit and i >= limit:
                    break
                gm = g.get(r["game_id"])
                if gm is None:
                    rej.add("orphan_odds_row")
                    continue
                nb = NONBOOK.get(r["bookmaker"].strip().lower())
                cons = nb is not None
                c = dict(source=f"{SOURCE}_{sp.lower()}", sport=sp, season=int(gm["season"][:4]),
                         game_date=gm["date"], commence_utc=gm["start_time_utc"] or None,
                         home_team_raw=gm["home_team"], away_team_raw=gm["away_team"],
                         sportsbook=(nb if cons else r["bookmaker"].strip().lower().replace(" ", "_")),
                         sportsbook_raw=r["bookmaker"], is_consensus=cons, timestamp_utc=None,
                         timestamp_kind=r["price_type"], close_trust=TRUST.get(r["price_type"], "unknown"),
                         source_event_id=f"{sp}:{r['game_id']}", source_file="bookmaker_odds.csv", period="fg")
                m, line = r["market"], num(r["line"])
                if m == "moneyline":
                    emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=num(r["home_american"]))
                    emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=num(r["away_american"]))
                elif m == "spread":
                    emit(rows, rej, **c, market="spread", side="home", line=line, price_american=num(r["home_american"]))
                    emit(rows, rej, **c, market="spread", side="away", line=(-line if line is not None else None),
                         price_american=num(r["away_american"]))
                elif m == "total":
                    emit(rows, rej, **c, market="total", side="over", line=line, price_american=num(r["over_american"]))
                    emit(rows, rej, **c, market="total", side="under", line=line, price_american=num(r["under_american"]))
                else:
                    rej.add(f"market:{m}")
    if "LH" in sports:
        _line_history(base, dirs, limit, rows, rej)
    if "CBB" in sports:
        p = base / "archangel0x01_nba-nhl-and-college-basketball-results-and-odds" / "files"
        if (p / "closing_odds.csv").exists():
            g = _games(p / "games.csv")
            from ._base import dec_to_american
            with open(p / "closing_odds.csv", newline="") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    if limit and i >= limit:
                        break
                    gm = g.get(r["game_id"])
                    if gm is None or not gm["competition"].startswith("NCAA"):
                        continue
                    if r["market"] != "moneyline":
                        rej.add(f"cbb_market:{r['market']}")
                        continue
                    c = dict(source=f"{SOURCE}_cbb", sport="CBB", season=season_end_year(gm["date"], "CBB"),
                             game_date=gm["date"], commence_utc=None, home_team_raw=gm["home_team"], away_team_raw=gm["away_team"],
                             sportsbook=r["bookmaker"].strip().lower().replace(" ", "_"), sportsbook_raw=r["bookmaker"],
                             is_consensus=False, timestamp_utc=r["last_update_utc"] or None, timestamp_kind="close",
                             close_trust="asserted_close_untimed", source_event_id=f"CBB:{r['game_id']}",
                             source_file="closing_odds.csv", period="fg", note="last_update_utc only; tip time unknown")
                    emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=dec_to_american(num(r["home_odds"])))
                    emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=dec_to_american(num(r["away_odds"])))
    return rows, rej


def _line_history(base, dirs, limit, rows, rej):
    """line_history.csv: timestamped quote sequence (only 'TeamRankings consensus'
    in the data: NFL 2017-2023, MLB 2018-2023).  Every quote is checked < start."""
    for sp, d in (("NFL", "archangel0x01_nfl-sportsbook-odds-and-results"), ("MLB", "archangel0x01_mlb-sportsbook-odds-and-results")):
        p = (dirs or {}).get(sp) or (base / d / "files")
        if not (p / "line_history.csv").exists():
            continue
        g = _games(p / "games.csv")
        with open(p / "line_history.csv", newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if limit and i >= limit:
                    break
                gm = g.get(r["game_id"])
                if gm is None:
                    rej.add("orphan_line_history_row")
                    continue
                b = r["bookmaker"].strip().lower()
                key = NONBOOK.get(b)
                st, ts = gm["start_time_utc"] or None, r["quote_time_utc"] or None
                pre = bool(st and ts and ts < st)
                c = dict(source=f"{SOURCE}_{sp.lower()}_line_history", sport=sp, season=int(gm["season"][:4]),
                         game_date=gm["date"], commence_utc=st, home_team_raw=gm["home_team"], away_team_raw=gm["away_team"],
                         sportsbook=key or b.replace(" ", "_"), sportsbook_raw=r["bookmaker"], is_consensus=key is not None,
                         timestamp_utc=ts, timestamp_kind="snapshot",
                         close_trust="snapshot_pre_commence" if pre else "unknown",
                         source_event_id=f"{sp}:{r['game_id']}", source_file="line_history.csv", period="fg",
                         note=f"seq={r['sequence']}")
                m, line = r["market"], num(r["line"])
                if m == "moneyline":
                    emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=num(r["home_american"]))
                    emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=num(r["away_american"]))
                elif m == "spread":
                    emit(rows, rej, **c, market="spread", side="home", line=line, price_american=num(r["home_american"]))
                    emit(rows, rej, **c, market="spread", side="away", line=(-line if line is not None else None),
                         price_american=num(r["away_american"]))
                elif m == "total":
                    emit(rows, rej, **c, market="total", side="over", line=line, price_american=num(r["over_american"]))
                    emit(rows, rej, **c, market="total", side="under", line=line, price_american=num(r["under_american"]))
                else:
                    rej.add(f"lh_market:{m}")
