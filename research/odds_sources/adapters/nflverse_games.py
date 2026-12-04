"""nflverse/nfldata data/games.csv (Lee Sharpe).  Closing spread/total since
1999, moneylines + spread/total prices since 2006.  Book never named, no
timestamp => unattributed close.  spread_line is HOME-favoured-positive; we
convert to home handicap (negative = home favoured).  No LICENSE file.
"""
from ._base import RAW, Rejects, emit, num
import csv

SOURCE = "nflverse_nfldata_games"
PATH = RAW / "github" / "nflverse_nfldata" / "games.csv"
BOOK = "unattributed:nflverse"


def load(path=PATH, limit=None):
    rows, rej = [], Rejects()
    if not path.exists():
        return rows, rej
    with open(path, newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            if not r["result"]:            # unplayed / future games carry lines that may still move
                continue
            c = dict(source=SOURCE, sport="NFL", season=int(r["season"]), game_date=r["gameday"],
                     commence_utc=None, home_team_raw=r["home_team"], away_team_raw=r["away_team"],
                     sportsbook=BOOK, sportsbook_raw="(unnamed)", is_consensus=False, timestamp_utc=None,
                     timestamp_kind="close", close_trust="asserted_close_untimed",
                     source_event_id=r["game_id"], source_file="games.csv", period="fg",
                     home_team_id=None, away_team_id=None)
            sl = num(r["spread_line"])
            if sl is not None:
                emit(rows, rej, **c, market="spread", side="home", line=-sl, price_american=num(r["home_spread_odds"]))
                emit(rows, rej, **c, market="spread", side="away", line=sl, price_american=num(r["away_spread_odds"]))
            tl = num(r["total_line"])
            if tl is not None:
                emit(rows, rej, **c, market="total", side="over", line=tl, price_american=num(r["over_odds"]))
                emit(rows, rej, **c, market="total", side="under", line=tl, price_american=num(r["under_odds"]))
            h, a = num(r["home_moneyline"]), num(r["away_moneyline"])
            if h is not None or a is not None:
                emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=h)
                emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=a)
    return rows, rej
