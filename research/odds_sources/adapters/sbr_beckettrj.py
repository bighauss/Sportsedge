"""beckettrj/sportsbook-scraper2 data/ncaa_2ndhalf_odds_*.csv — NCAA basketball
2nd-half TOTALS per named book, scraped from sportsbookreview.com
(opening + "current" read after the game, no timestamps).  SBR's Terms of Use
prohibit data-mining/bots, so we only inspect this third-party file; we do not
extend it by scraping SBR ourselves.
"""
from ._base import RAW, Rejects, emit, et_date, num, season_end_year
import csv, glob, re

SOURCE = "sbr_via_beckettrj"
BASE = RAW / "github" / "beckettrj_sportsbook-scraper2" / "data"


def load(base=BASE, limit=None):
    rows, rej = [], Rejects()
    files = sorted(glob.glob(str(base / "ncaa_2ndhalf_odds_*.csv")))
    for fn in files:
        with open(fn, newline="") as f:
            rdr = csv.DictReader(f)
            books = sorted({m.group(1) for c in rdr.fieldnames for m in [re.match(r"(.+)_opening_total$", c)] if m})
            for i, r in enumerate(rdr):
                if limit and i >= limit:
                    break
                if r["team_type"] != "home":          # each game appears twice (away row + home row)
                    continue
                try:
                    d = et_date(r["start_date"])  # D12: start_date is UTC with offset; game_date is local (ET)
                except ValueError:
                    rej.add("bad_start_date")
                    continue
                c = dict(source=SOURCE, sport="CBB", season=season_end_year(d, "CBB"), game_date=d,
                         commence_utc=r["start_date"], home_team_raw=r["team_name"], away_team_raw=r["opponent_name"],
                         is_consensus=False, timestamp_utc=None, source_event_id=f"sbr:{r['game_id']}",
                         source_file=fn.split("/")[-1], market="total", period="h2")
                for b in books:
                    for kind, col, trust in (("open", "opening", "opening"), ("last_listed", "current", "archived_final_untimed")):
                        line = num(r.get(f"{b}_{col}_total"))
                        if line is None:
                            continue
                        k = dict(c, sportsbook=b, sportsbook_raw=b, timestamp_kind=kind, close_trust=trust)
                        emit(rows, rej, **k, side="over", line=line, price_american=num(r.get(f"{b}_{col}_over_odds")))
                        emit(rows, rej, **k, side="under", line=line, price_american=num(r.get(f"{b}_{col}_under_odds")))
    return rows, rej
