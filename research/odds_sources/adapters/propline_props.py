"""andyt338/graded-player-props-mlb-nfl-23-sportsbooks (Kaggle, CC BY 4.0;
from PropLine).  14 days of MLB+NFL player props with opening_at/closing_at
timestamps per book.  DFS pick'em apps and prediction markets are excluded
(not two-way sportsbook prices)."""
from ._base import RAW, Rejects, emit, num, season_end_year
import csv, glob

SOURCE = "propline_props_kaggle"
BASE = RAW / "kaggle" / "andyt338_graded-player-props-mlb-nfl-23-sportsbooks" / "files"
NON_BOOK = {"prizepicks", "underdog", "sleeper", "dabble", "parlayplay", "kalshi", "polymarket_us", "polymarket",
            "novig", "prophetx", "betopenly"}


def load(base=BASE, limit=None):
    rows, rej = [], Rejects()
    for fn in sorted(glob.glob(str(base / "*graded_props*.csv"))):
        sp = "NFL" if "nfl" in fn else "MLB"
        with open(fn, newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if limit and i >= limit:
                    break
                b = r["bookmaker"].lower()
                if b in NON_BOOK or r.get("dfs_odds_type"):
                    rej.add("non_sportsbook_excluded")
                    continue
                side = r["outcome_name"].lower()
                if side not in ("over", "under"):
                    rej.add("milestone_outcome_skipped")
                    continue
                ct = r["commence_time"]
                c = dict(source=SOURCE, sport=sp, season=season_end_year(ct[:10], sp), game_date=ct[:10], commence_utc=ct,
                         home_team_raw=r["home_team"], away_team_raw=r["away_team"], sportsbook=b, sportsbook_raw=r["bookmaker"],
                         is_consensus=False, source_event_id=f"{r['event_id']}:{r['outcome_id']}", source_file=fn.split("/")[-1],
                         market="player_prop", period="fg", side=side, player=f"{r['player_name']}|{r['market']}")
                oa, ca = r["opening_at"], r["closing_at"]
                if r["opening_price"]:
                    emit(rows, rej, **c, line=num(r["opening_point"]), price_american=num(r["opening_price"]), timestamp_utc=oa or None,
                         timestamp_kind="open", close_trust="opening")
                if r["closing_price"]:
                    ok = bool(ca) and ca < ct
                    emit(rows, rej, **c, line=num(r["closing_point"]), price_american=num(r["closing_price"]), timestamp_utc=ca or None,
                         timestamp_kind="close", close_trust="verified_pregame_timestamp" if ok else "unknown")
    return rows, rej
