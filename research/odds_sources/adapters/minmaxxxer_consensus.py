"""minmaxxxer/* Hugging Face datasets (CC BY 4.0): CONSENSUS open/close main
lines = median across ~15-26 bookmaker brands (Flashscore-sourced).  Never a
DraftKings price.  Moneyline is published only as no-vig probability, which is
not an offered price, so moneyline rows are not emitted.  Spread/total rows
carry the consensus line with no price.
"""
from ._base import RAW, Rejects, emit, num, season_end_year
import csv

SOURCE = "minmaxxxer_consensus"
BASE = RAW / "hf" / "minmaxxxer"
FILES = {
    "NBA": ["nba-closing-lines-ats-2024-25/nba_2024_25_closing_lines_ats.csv",
            "nba-closing-lines-ats-2025-26/nba_2025_26_closing_lines_ats.csv", "nba-odds-2026-27/nba_2026_27_odds.csv"],
    "NFL": ["nfl-closing-lines-ats-2025/nfl_2025_closing_lines_ats.csv", "nfl-odds-2026/nfl_2026_odds.csv"],
    "NHL": ["nhl-closing-odds-2025-26/nhl_2025_26_closing_odds.csv", "nhl-odds-2026-27/nhl_2026_27_odds.csv"],
    "MLB": ["mlb-closing-odds-2025/mlb_2025_closing_odds.csv"],
}


def load(base=BASE, limit=None):
    rows, rej = [], Rejects()
    for sp, fl in FILES.items():
        for fn in fl:
            p = base / fn
            if not p.exists():
                continue
            with open(p, newline="") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    if limit and i >= limit:
                        break
                    d = r["date_et"]
                    c = dict(source=SOURCE, sport=sp, season=season_end_year(d, sp), game_date=d,
                             commence_utc=r["start_time_utc"], home_team_raw=r["home_team"], away_team_raw=r["away_team"],
                             sportsbook="consensus:median_brands", sportsbook_raw=f"median of {r['bookmakers']} brands",
                             is_consensus=True, timestamp_utc=None, source_event_id=r["game_id"], source_file=fn, period="fg")
                    for kind, trust in (("open", "opening"), ("close", "asserted_close_untimed")):
                        k = dict(c, timestamp_kind=kind, close_trust=trust)
                        s = num(r.get(f"{kind}_spread_home"))
                        if s is not None:
                            emit(rows, rej, **k, market="spread", side="home", line=s, price_american=None)
                            emit(rows, rej, **k, market="spread", side="away", line=-s, price_american=None)
                        t = num(r.get(f"{kind}_total"))
                        if t is not None:
                            emit(rows, rej, **k, market="total", side="over", line=t, price_american=None)
    return rows, rej
