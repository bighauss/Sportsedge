"""JDSB123/ncaam-historical-data — The Odds API historical snapshots (CBB).

Evidence: ``timestamp`` is the Odds API snapshot time (median 4.9 min before
``commence_time``, never after), ``bookmaker_last_update`` the book's own
last-change time.  So rows are pre-commence SNAPSHOTS, not certified closes.
Bookmaker keys are The Odds API keys (``draftkings`` is the book itself).
No LICENSE in the repo; upstream data is The Odds API's (paid historical
endpoint) – research inspection only, do not redistribute.
"""
from ._base import RAW, Rejects, emit, num
import csv

SOURCE = "jdsb123_ncaam_oddsapi"
BASE = RAW / "github" / "JDSB123_ncaam-historical-data" / "odds" / "normalized"
FILES = ["odds_consolidated_canonical.csv", "odds_h1_archive_matchups.csv"]

# (market, period, line_col, line_side, price_home_col, price_away_col)
SPECS = [
    ("spread", "fg", "spread", "spread_home_price", "spread_away_price"),
    ("total", "fg", "total", "total_over_price", "total_under_price"),
    ("moneyline", "fg", None, "moneyline_home_price", "moneyline_away_price"),
    ("spread", "h1", "h1_spread", "h1_spread_home_price", "h1_spread_away_price"),
    ("total", "h1", "h1_total", "h1_total_over_price", "h1_total_under_price"),
]


def load(base=BASE, files=FILES, limit=None):
    rows, rej = [], Rejects()
    for fn in files:
        p = base / fn
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if limit and i >= limit:
                    break
                ts = r.get("timestamp") or None
                common = dict(source=SOURCE, sport="CBB", season=int(r["season"]) if r.get("season") else None,
                              game_date=r.get("game_date") or None, commence_utc=r.get("commence_time") or None,
                              home_team_raw=r["home_team"], away_team_raw=r["away_team"],
                              sportsbook=r["bookmaker"].strip().lower(), sportsbook_raw=r.get("bookmaker_title") or r["bookmaker"],
                              is_consensus=False, timestamp_utc=ts, timestamp_kind="snapshot",
                              close_trust="snapshot_pre_commence", source_event_id=r["event_id"], source_file=fn,
                              note=f"book_last_update={r.get('bookmaker_last_update') or ''}")
                for market, period, lc, ph, pa in SPECS:
                    line = num(r.get(lc)) if lc else None
                    h, a = num(r.get(ph)), num(r.get(pa))
                    if lc and line is None:
                        continue
                    if not lc and h is None and a is None:
                        continue
                    if market == "total":
                        emit(rows, rej, **common, market=market, period=period, side="over", line=line, price_american=h)
                        emit(rows, rej, **common, market=market, period=period, side="under", line=line, price_american=a)
                    else:
                        emit(rows, rej, **common, market=market, period=period, side="home", line=line, price_american=h)
                        emit(rows, rej, **common, market=market, period=period, side="away",
                             line=(-line if line is not None else None), price_american=a)
    return rows, rej
