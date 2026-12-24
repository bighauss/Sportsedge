"""Run the book check with no screenshots, on The Odds API's free plan. PAPER / 0u.

    python ledger/odds_feed.py --fetch CBB PRIVATE_DIR             every game: moneyline, spread, total (3 credits)
    python ledger/odds_feed.py --fetch CBB PRIVATE_DIR GAME_ID     one game: main lines, team totals, first half, alternates
                                                                   (up to 9 credits), and player props in the NFL (up to 15)
    python ledger/odds_feed.py SAVED_RESPONSE.json                 read a saved response again (offline)

DraftKings and the other books come in one response, each with the time the provider last saw it. The original response is kept in
PRIVATE_DIR, so it is also the before-the-game record. The provider is not DraftKings: check the price in the app before a bet.

It stops before going over the monthly budget in research/proj_capture/dk_capture.py. DraftKings' own site is never opened. Run it
only while docs/SECURITY.md lists The Odds API as allowed.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import book_check as K  # noqa: E402
from prediction_log import _utc  # noqa: E402
from research.proj_capture.dk_capture import QuotaStop, check_budget, http_get  # noqa: E402
from sportsedge.odds.free_odds_aggregator_intake import private_archive_root  # noqa: E402

SPORTS = {"americanfootball_nfl": "NFL", "americanfootball_ncaaf": "CFB", "basketball_ncaab": "CBB"}
BOOKS = ("draftkings", "fanduel", "betmgm", "betrivers", "betonlineag", "bovada", "espnbet", "hardrockbet")    # up to 10 cost the same as 1
MAIN = ("h2h", "spreads", "totals")
ONE_GAME = MAIN + ("team_totals", "h2h_h1", "spreads_h1", "totals_h1", "alternate_spreads", "alternate_totals")
NFL_PROPS = ("player_pass_yds", "player_pass_tds", "player_rush_yds", "player_reception_yds", "player_receptions", "player_anytime_td")
PERIODS = {"h1": "1H ", "h2": "2H ", "q1": "1Q ", "q2": "2Q ", "q3": "3Q ", "q4": "4Q "}
KINDS = {"h2h": "Moneyline", "spreads": "Spread", "totals": "Total", "team_totals": "Team Total", "player_anytime_td": "Anytime TD"}
# The provider writes "Northern Illinois Huskies"; the owner's list says "Northern Illinois".
OWNER_LIST = {"illinois state redbirds": "Illinois State", "northern illinois huskies": "Northern Illinois", "uic flames": "UIC",
              "southern illinois salukis": "Southern Illinois", "siu-edwardsville cougars": "SIUE", "siue cougars": "SIUE",
              "eastern illinois panthers": "Eastern Illinois", "western illinois leathernecks": "Western Illinois",
              "illinois-chicago flames": "UIC", "loyola (chi) ramblers": "Loyola Chicago", "loyola chicago ramblers": "Loyola Chicago",
              "bradley braves": "Bradley", "depaul blue demons": "DePaul", "northwestern wildcats": "Northwestern",
              "chicago state cougars": "Chicago State", "illinois fighting illini": "Illinois"}


def _team(name, sport):
    low = " ".join(name.lower().split())
    if sport == "NFL":
        return name
    if low in OWNER_LIST:
        return OWNER_LIST[low]
    if any(w in low for w in ("illinois", "chicago", "(chi)")):
        raise ValueError("TEAM_NAME_NOT_RECOGNIZED: may be on the owner's excluded list")
    return name


def _market(key):
    """'alternate_team_totals_h1' -> ('1H Team Total', 'team_totals'). An alternate line is the same bet as a main line."""
    base, period = (key[:-3], PERIODS[key[-2:]]) if key[-3:-2] == "_" and key[-2:] in PERIODS else (key, "")
    base = base.removeprefix("alternate_")
    if base.startswith("player_"):
        base = base.removesuffix("_alternate")
    if base not in KINDS and not base.startswith("player_"):
        raise ValueError("MARKET_NOT_SUPPORTED")
    return period + KINDS.get(base, base.replace("_", " ")), base


def _pairs(ev, base, outcomes):
    """Outcomes -> [(side a, line a, price a, side b, line b, price b)]. Home, Over and Yes come first."""
    home, away, groups = ev["home_team"], ev["away_team"], {}
    for o in outcomes:
        name, point, who = o["name"], o.get("point"), (o.get("description") or "").strip()
        if base in ("h2h", "spreads"):
            if name not in (home, away) or (base == "spreads") != (point is not None):
                raise ValueError("SIDES_NOT_RECOGNIZED")
            key, first = (None if point is None else float(point) if name == home else -float(point)), name == home
            label = name
        else:
            if name not in ("Over", "Under", "Yes", "No") or (base != "totals" and not who) or (point is None and name in ("Over", "Under")):
                raise ValueError("SIDES_NOT_RECOGNIZED")
            key, first, label = (who, point, name in ("Yes", "No")), name in ("Over", "Yes"), f"{who} {name}".strip()
        if first in groups.setdefault(key, {}):
            raise ValueError("SAME_SIDE_TWICE")
        groups[key][first] = (label, "" if point is None else f"{float(point):+g}" if base == "spreads" else f"{float(point):g}", o["price"])
    for g in groups.values():
        a, b = g.get(True), g.get(False)
        yield (*a, *b) if a and b else (*(a or b), "not shown", "", "NOT_OFFERED")


def rows(events, source):
    """(DraftKings rows, other books' rows, reasons for everything left out), in ledger/book_check.py's columns."""
    dk, others, out = [], [], []
    for ev in events:
        try:
            sport = SPORTS[ev["sport_key"]]
            game = f"{_team(ev['away_team'], sport)} @ {_team(ev['home_team'], sport)}"
        except (KeyError, ValueError) as exc:
            out.append((f"{ev.get('away_team')} @ {ev.get('home_team')}", str(exc))); continue
        for book in ev["bookmakers"]:
            made = {}
            for m in book["markets"]:
                try:
                    name, base = _market(m["key"])
                    if _utc(m.get("last_update")) is None:
                        raise ValueError("NO_TIME_SEEN")
                    for sa, la, pa, sb, lb, pb in _pairs(ev, base, m["outcomes"]):
                        r = dict(sport=sport, event_id=ev["id"], game=game, start_utc=ev["commence_time"], market=name, side_a=sa, line_a=la,
                                 price_a=str(pa), side_b=sb, line_b=lb, price_b=str(pb), seen_utc=m["last_update"], screenshot=source)
                        # the main line is listed again among the alternates: keep one copy if the prices agree
                        made.setdefault((name, sa, la, str(pa), str(pb)), r)
                except (KeyError, ValueError, TypeError) as exc:
                    out.append((f"{game}, {book.get('key')}, {m.get('key')}", str(exc) or type(exc).__name__))
            if book["key"] == "draftkings":
                dk += made.values()
            else:
                others += [dict(r, book=book["key"]) for r in made.values()]
    return dk, others, out


def fetch(sport, folder, game_id=None, get=http_get):
    """One paid call, saved exactly as received. Returns (saved file, credits left)."""
    code, markets = {v: k for k, v in SPORTS.items()}[sport], ONE_GAME + (NFL_PROPS if sport == "NFL" else ()) if game_id else MAIN
    if game_id and not game_id.isalnum():
        raise ValueError("GAME_ID_INVALID")
    root, key = private_archive_root(folder), os.environ.get("ODDS_API_KEY", "proxy-injected")
    check_budget(get("/sports/", None, key)[1], len(markets))    # this call is free
    body, quota = get(f"/sports/{code}/events/{game_id}/odds" if game_id else f"/sports/{code}/odds",
                      dict(bookmakers=",".join(BOOKS), markets=",".join(markets), oddsFormat="american", dateFormat="iso"), key)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / f"{sport}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{hashlib.sha256(body).hexdigest()[:16]}.json"
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(body)
    if quota["last"] is None or quota["last"] > len(markets):
        raise QuotaStop(f"CHARGED_MORE_THAN_PLANNED: {quota['last']} for {len(markets)}. The response is saved in {path}")
    return path, quota["remaining"]


def main(argv, get=http_get):
    if argv[:1] == ["--fetch"] and len(argv) in (3, 4) and argv[1] in SPORTS.values():
        path, left = fetch(*argv[1:], get=get)
        print(f"saved {path}, {left} credits left this month"); argv = [str(path)]
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__); return 2
    with open(argv[0], encoding="utf-8") as f:
        doc = json.load(f)
    dk, others, out = rows(doc if isinstance(doc, list) else [doc], os.path.basename(argv[0]))
    print(K.report(dk, others, datetime.now(timezone.utc)))
    print("\n".join(f"left out: {what}: {why}" for what, why in out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
