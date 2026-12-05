"""Smaller Kaggle game-line datasets (each: closing lines, no timestamps).
* cviaxmiwnptr NBA 2007-2026 (CC0): SBRO (unattributed) to 2023-01-16, ESPN
  2023-01-17..2025-06-22, SBR *median* from 2025-10-21 (consensus).
* tobycrabtree spreadspoke NFL 1966- (CC BY-NC-SA 4.0): unattributed closing
  favourite spread + total; no prices.
* caseydurfee MGM Grand NBA/NFL 2021-2026 (CC BY-SA 4.0): BetMGM closing lines via Yahoo.
"""
from ._base import RAW, Rejects, emit, num, season_end_year
import csv

BASE = RAW / "kaggle"


def load_cviax(limit=None, path=None):
    rows, rej = [], Rejects()
    p = path or (BASE / "cviaxmiwnptr_nba-betting-data-october-2007-to-june-2024" / "files" / "nba_2008-2026.csv")
    if not p.exists():
        return rows, rej
    with open(p, newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            d = r["date"]
            if d <= "2023-01-16":
                book, raw, cons = "unattributed:sbro", "SBRO (unnamed)", False
            elif d <= "2025-06-22":
                book, raw, cons = "unattributed:espn", "ESPN (provider unnamed)", False
            else:
                book, raw, cons = "consensus:sbr_median", "Sportsbook Review median", True
            c = dict(source="cviaxmiwnptr_nba", sport="NBA", season=int(r["season"]), game_date=d, commence_utc=None,
                     home_team_raw=r["home"], away_team_raw=r["away"], sportsbook=book, sportsbook_raw=raw, is_consensus=cons,
                     timestamp_utc=None, timestamp_kind="close", close_trust="asserted_close_untimed",
                     source_event_id=f"{d}:{r['away']}@{r['home']}", source_file="nba_2008-2026.csv", period="fg")
            sp = num(r["spread"])
            if sp is not None and r["whos_favored"] in ("home", "away"):
                hl = -sp if r["whos_favored"] == "home" else sp
                emit(rows, rej, **c, market="spread", side="home", line=hl, price_american=None)
                emit(rows, rej, **c, market="spread", side="away", line=-hl, price_american=None)
            t = num(r["total"])
            if t:
                emit(rows, rej, **c, market="total", side="over", line=t, price_american=None)
            h, a = num(r["moneyline_home"]), num(r["moneyline_away"])
            if h is not None or a is not None:
                emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=h)
                emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=a)
            h2s, h2t = num(r["h2_spread"]), num(r["h2_total"])
            if h2s is not None and r["whos_favored"] in ("home", "away"):
                # SBRO 2H spread is unsigned and its favourite is NOT given; sign unknown -> not emitted.
                rej.add("h2_spread_unsigned_skipped")
            if h2t:
                emit(rows, rej, **{**c, "period": "h2"}, market="total", side="over", line=h2t, price_american=None)
    return rows, rej


def load_spreadspoke(limit=None):
    rows, rej = [], Rejects()
    b = BASE / "tobycrabtree_nfl-scores-and-betting-data" / "files"
    if not (b / "spreadspoke_scores.csv").exists():
        return rows, rej
    tid = {}
    with open(b / "nfl_teams.csv", newline="") as f:
        for r in csv.DictReader(f):
            tid[r["team_name"]] = r["team_id"]
    with open(b / "spreadspoke_scores.csv", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if limit and i >= limit:
                break
            m, dd, y = r["schedule_date"].split("/")
            d = f"{y}-{int(m):02d}-{int(dd):02d}"
            c = dict(source="spreadspoke_nfl", sport="NFL", season=int(r["schedule_season"]), game_date=d, commence_utc=None,
                     home_team_raw=r["team_home"], away_team_raw=r["team_away"], sportsbook="unattributed:spreadspoke",
                     sportsbook_raw="(unnamed)", is_consensus=False, timestamp_utc=None, timestamp_kind="close",
                     close_trust="asserted_close_untimed", source_event_id=f"{d}:{r['team_away']}@{r['team_home']}",
                     source_file="spreadspoke_scores.csv", period="fg")
            sf = num(r["spread_favorite"])
            fav = r["team_favorite_id"]
            if sf is not None and fav:
                if fav == "PICK":
                    hl = 0.0
                elif tid.get(r["team_home"]) == fav:
                    hl = sf
                elif tid.get(r["team_away"]) == fav:
                    hl = -sf
                else:
                    rej.add("favorite_id_unmatched")
                    hl = None
                if hl is not None:
                    emit(rows, rej, **c, market="spread", side="home", line=hl, price_american=None)
                    emit(rows, rej, **c, market="spread", side="away", line=-hl, price_american=None)
            t = num(r["over_under_line"])
            if t:
                emit(rows, rej, **c, market="total", side="over", line=t, price_american=None)
    return rows, rej


def load_mgm(limit=None):
    rows, rej = [], Rejects()
    for sp, d in (("NBA", "caseydurfee_mgm-grand-nba-betting-data"), ("NFL", "caseydurfee_mgm-grand-nfl-betting-data")):
        p = BASE / d / "files" / "all_odds.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if limit and i >= limit:
                    break
                dt = r["game_date"][:10]
                c = dict(source="mgm_via_yahoo", sport=sp, season=season_end_year(dt, sp), game_date=dt, commence_utc=None,
                         home_team_raw=r["home_team"], away_team_raw=r["away_team"], sportsbook="betmgm",
                         sportsbook_raw="MGM Grand (via Yahoo Sports)", is_consensus=False, timestamp_utc=None,
                         # uploader asserts "closing-line odds" for NFL only; NBA is just "pregame odds"
                         timestamp_kind=("close" if sp == "NFL" else "last_listed"),
                         close_trust=("asserted_close_untimed" if sp == "NFL" else "archived_final_untimed"),
                         source_event_id=r["game_id"], source_file=f"{d}/all_odds.csv", period="fg")
                hs = num(r["spread_home_points"])
                if hs is not None:
                    emit(rows, rej, **c, market="spread", side="home", line=hs, price_american=num(r["spread_home_odds"]))
                    emit(rows, rej, **c, market="spread", side="away", line=num(r["spread_away_points"]), price_american=num(r["spread_away_odds"]))
                t = num(r["total_over_points"])
                if t is not None:
                    emit(rows, rej, **c, market="total", side="over", line=t, price_american=num(r["total_over_odds"]))
                    emit(rows, rej, **c, market="total", side="under", line=num(r["total_under_points"]), price_american=num(r["total_under_odds"]))
                h, a = num(r["money_home_odds"]), num(r["money_away_odds"])
                if h is not None or a is not None:
                    emit(rows, rej, **c, market="moneyline", side="home", line=None, price_american=h)
                    emit(rows, rej, **c, market="moneyline", side="away", line=None, price_american=a)
    return rows, rej
