"""finned-tech/sportsbookreview-scraper pre-scraped archives (NFL/NBA/NHL/MLB
2011-2021), originally parsed from sportsbookreviewsonline.com (SBRO) yearly
spreadsheets.  SBRO never named the book; the lines are an unattributed
single-source "open"/"close" with no timestamps.  The scraper's 2H fields are
mis-parsed (e.g. NFL home_2H_spread -24.5 with 2H_total 0.0) and are therefore
NOT ingested (documented defect).  Code is MIT; SBRO's own site is now 404.
"""
from ._base import RAW, Rejects, emit, num, season_end_year
import json

SOURCE = "sbro_via_finned_tech"
BASE = RAW / "github" / "finned-tech_sportsbookreview-scraper" / "data"
FILES = {"NFL": "nfl_archive_10Y.json", "NBA": "nba_archive_10Y.json", "NHL": "nhl_archive_10Y.json",
         "MLB": "mlb_archive_10Y.json"}
BOOK = "unattributed:sbro"


def _date(x):
    s = str(int(float(x)))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def load(base=BASE, sports=None, limit=None):
    rows, rej = [], Rejects()
    for sp, fn in FILES.items():
        if sports and sp not in sports:
            continue
        p = base / fn
        if not p.exists():
            continue
        for i, g in enumerate(json.load(open(p))):
            if limit and i >= limit:
                break
            try:
                d = _date(g["date"])
            except Exception:
                rej.add("bad_date")
                continue
            c = dict(source=SOURCE, sport=sp, season=season_end_year(d, sp), game_date=d, commence_utc=None,
                     home_team_raw=g["home_team"], away_team_raw=g["away_team"], sportsbook=BOOK,
                     sportsbook_raw="(unnamed SBRO line)", is_consensus=False, timestamp_utc=None,
                     source_event_id=f"{d}:{g['away_team']}@{g['home_team']}", source_file=fn)
            for kind, trust in (("open", "opening"), ("close", "asserted_close_untimed")):
                k = dict(c, timestamp_kind=kind, close_trust=trust)
                # moneyline
                h, a = num(g.get(f"home_{kind}_ml")), num(g.get(f"away_{kind}_ml"))
                if h is not None or a is not None:
                    emit(rows, rej, **k, market="moneyline", period="fg", side="home", line=None, price_american=h)
                    emit(rows, rej, **k, market="moneyline", period="fg", side="away", line=None, price_american=a)
                # spread (NFL/NBA = point spread; NHL/MLB = puck/run line, close only, 0.0 means missing)
                hs = num(g.get(f"home_{kind}_spread"))
                if hs is not None and not (sp in ("NHL", "MLB") and hs == 0.0):
                    ho = num(g.get(f"home_{kind}_spread_odds")) if sp in ("NHL", "MLB") else None
                    ao = num(g.get(f"away_{kind}_spread_odds")) if sp in ("NHL", "MLB") else None
                    ho = None if ho == 0.0 else ho
                    ao = None if ao == 0.0 else ao
                    emit(rows, rej, **k, market="spread", period="fg", side="home", line=hs, price_american=ho)
                    emit(rows, rej, **k, market="spread", period="fg", side="away", line=-hs, price_american=ao)
                t = num(g.get(f"{kind}_over_under"))
                if t:
                    to = num(g.get(f"{kind}_over_under_odds"))
                    emit(rows, rej, **k, market="total", period="fg", side="over", line=t,
                         price_american=None if not to else to,
                         note="SBRO publishes one total price (side unspecified)" if to else None)
    return rows, rej
