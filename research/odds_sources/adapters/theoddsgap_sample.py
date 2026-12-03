"""The Odds Gap free sample week (Oct 19-25 2026 ET game dates), every scan.

``snapshot_ts`` = The Odds Gap capture time (UTC).  Free no-key download is the
same fixed sample week; full history requires a paid key.  Terms: free for
research with attribution; no resale/bulk scraping (HF mirror: CC BY-NC 4.0).
"""
from ._base import RAW, Rejects, emit, et_date, num, parse_utc, season_end_year
import csv, glob

SOURCE = "theoddsgap_sample_week"
SPORT = {"basketball_nba": "NBA", "basketball_ncaab": "CBB", "americanfootball_nfl": "NFL",
         "americanfootball_ncaaf": "CFB", "baseball_mlb": "MLB", "icehockey_nhl": "NHL"}
MKT = {"ml": ("moneyline", "fg"), "spread": ("spread", "fg"), "total": ("total", "fg")}


def default_path():
    g = sorted(glob.glob(str(RAW / "web" / "theoddsgap.com" / "api_odds-export-csv__*.body")))
    return g[0] if g else None


def load(path=None, limit=None, sports=None):
    rows, rej = [], Rejects()
    path = path or default_path()
    if not path:
        return rows, rej
    with open(path, newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            sp = SPORT.get(r["sport"])
            if sp is None or (sports and sp not in sports):
                continue
            mk = MKT.get(r["market"])
            if mk is None:
                rej.add(f"market_not_mapped:{r['market']}")
                continue
            ts, ct = r["snapshot_ts"], r["commence_time"]
            try:
                gd = et_date(ct)  # D12
                pre = bool(ts) and parse_utc(ts) < parse_utc(ct)  # D11: parsed aware datetimes, not strings
            except ValueError:
                rej.add("bad_timestamp")
                continue
            emit(rows, rej, source=SOURCE, sport=sp, season=season_end_year(gd, sp), game_date=gd,
                 commence_utc=ct, home_team_raw=r["home"], away_team_raw=r["away"],
                 sportsbook=r["book"].lower(), sportsbook_raw=r["book"], is_consensus=False,
                 market=mk[0], period=mk[1], side=r["side"], line=num(r["line"]), price_american=num(r["american_odds"]),
                 timestamp_utc=ts, timestamp_kind="snapshot",
                 close_trust="snapshot_pre_commence" if pre else "unknown",
                 source_event_id=r["game_id"], source_file="odds-export.csv(sample)",
                 note=None if pre else "captured_at_or_after_commence(live?)")
    return rows, rej
