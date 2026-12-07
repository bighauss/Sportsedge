"""odds-api-io/historical-closing-odds-sample (HF, CC BY 4.0, (c) Outlier AS).
NBA + NHL 2025-26 closing odds per named bookmaker (DraftKings, FanDuel,
Bet365 ...), decimal prices, no per-row timestamp (kickoff only)."""
from ._base import RAW, Rejects, emit, num, season_end_year, dec_to_american, et_date
import csv

SOURCE = "oddsapiio_closing_sample"
PATH = RAW / "hf" / "odds-api-io" / "historical-closing-odds-sample" / "closing_odds.csv"
SPORT = {"NBA": "NBA", "NHL": "NHL"}


def load(path=PATH, limit=None):
    rows, rej = [], Rejects()
    if not path.exists():
        return rows, rej
    with open(path, newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            sp = SPORT.get(r["league"])
            if not sp:
                continue
            try:
                d = et_date(r["kickoff_utc"])  # D12
            except ValueError:
                rej.add("bad_kickoff_utc")
                continue
            c = dict(source=SOURCE, sport=sp, season=season_end_year(d, sp), game_date=d, commence_utc=r["kickoff_utc"],
                     home_team_raw=r["home_team"], away_team_raw=r["away_team"], sportsbook=r["bookmaker"].lower().replace(" ", "_"),
                     sportsbook_raw=r["bookmaker"], is_consensus=False, timestamp_utc=None, timestamp_kind="close",
                     close_trust="asserted_close_untimed", source_event_id=r["event_id"], source_file="closing_odds.csv", period="fg")
            m, line = r["market"], num(r["line"])
            if m == "ML":
                if num(r["price_draw"]) is not None:
                    rej.add("three_way_ml_skipped")
                    continue
                emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=dec_to_american(num(r["price_home"])))
                emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=dec_to_american(num(r["price_away"])))
            elif m == "Spread":
                emit(rows, rej, **c, market="spread", side="home", line=line, price_american=dec_to_american(num(r["price_home"])))
                emit(rows, rej, **c, market="spread", side="away", line=(-line if line is not None else None),
                     price_american=dec_to_american(num(r["price_away"])))
            elif m == "Totals":
                emit(rows, rej, **c, market="total", side="over", line=line, price_american=dec_to_american(num(r["price_over"])))
                emit(rows, rej, **c, market="total", side="under", line=line, price_american=dec_to_american(num(r["price_under"])))
            else:
                rej.add(f"market:{m}")
    return rows, rej
