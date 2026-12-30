"""Run the book check with no screenshots, on The Odds API's free plan. PAPER / 0u.

    python ledger/odds_feed.py --fetch CBB PRIVATE_DIR --owner-says "run it"
        every game: moneyline, spread, total (3 credits)
    python ledger/odds_feed.py --fetch CBB PRIVATE_DIR GAME_ID --owner-says "run it"
        one game: main lines, team totals, first half (up to 7 credits), and player props in the NFL (up to 13).
        Alternate lines are never requested or admitted (owner rule: NO ALTS).
    python ledger/odds_feed.py SAVED.board.json                    verify a stamped board (offline)
    python ledger/odds_feed.py SAVED_RESPONSE.json                 read a saved response again (offline)

DraftKings and the other books come in one response, each with the time the provider last saw it. The original response is kept in
PRIVATE_DIR, so it is also the before-the-game record. The provider is not DraftKings: check the price in the app before a bet.

It stops before going over the monthly budget in research/proj_capture/dk_capture.py. DraftKings' own site is never opened.
Owner rulings (Dec 23 and 24, 2026): free plan only; current odds only, never historical; manual pulls only when Isaac says
"run it"; local ODDS_API_KEY only; every row records observed_utc and book; no prices posted publicly.
Each pull writes the unchanged response and a separate create-only .board.json with provenance, both outside the repository.
"""
import hashlib, json, math, os, re, sys, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import book_check as K  # noqa: E402
from prediction_log import _utc  # noqa: E402
from research.proj_capture.dk_capture import API, RESERVE, TARGET, QuotaStop, check_budget, http_get  # noqa: E402
from sportsedge.odds.free_odds_aggregator_intake import private_archive_root, strict_json  # noqa: E402

SPORTS = {"americanfootball_nfl": "NFL", "americanfootball_ncaaf": "CFB", "basketball_ncaab": "CBB"}
BOOKS = ("draftkings", "fanduel", "betmgm", "betrivers", "betonlineag", "bovada", "espnbet", "hardrockbet")    # up to 10 cost the same as 1
MAIN = ("h2h", "spreads", "totals")
ONE_GAME = MAIN + ("team_totals", "h2h_h1", "spreads_h1", "totals_h1")    # NO ALTS: alternate markets are never requested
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


def _is_alt(key):
    """Owner rule: NO ALTS. True for any alternate market key, e.g. alternate_spreads or player_points_alternate."""
    return isinstance(key, str) and bool(re.search(r"(?:^|_)alt(?:ernate)?(?:_|$)", key.lower()))


def _market(key):
    """'team_totals_h1' -> ('1H Team Total', 'team_totals'). Alternate markets are refused (owner rule: NO ALTS)."""
    if _is_alt(key):
        raise ValueError("NO_ALTS: alternate lines are never admitted (owner rule)")
    base, period = (key[:-3], PERIODS[key[-2:]]) if key[-3:-2] == "_" and key[-2:] in PERIODS else (key, "")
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
                    if not isinstance(ev.get("id"), str) or not ev["id"].strip():
                        raise ValueError("NO_EVENT_ID: comparisons need the exact event ID")
                    for sa, la, pa, sb, lb, pb in _pairs(ev, base, m["outcomes"]):
                        r = dict(sport=sport, event_id=ev["id"], game=game, start_utc=ev["commence_time"], market=name, side_a=sa, line_a=la,
                                 price_a=str(pa), side_b=sb, line_b=lb, price_b=str(pb), seen_utc=m["last_update"], screenshot=source)
                        # the same bet listed twice at one price is kept once
                        made.setdefault((name, sa, la, str(pa), str(pb)), r)
                except (KeyError, ValueError, TypeError) as exc:
                    out.append((f"{game}, {book.get('key')}, {m.get('key')}", str(exc) or type(exc).__name__))
            if book["key"] == "draftkings":
                dk += made.values()
            else:
                others += [dict(r, book=book["key"]) for r in made.values()]
    return dk, others, out


SOURCE = "TheOddsAPI"
SCHEMA = "sportsedge.odds_board.v1"
OWNER_RUN = "run it"


def _stamp(t=None):
    return (t or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha(body):
    return hashlib.sha256(body).hexdigest()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("ODDS_API_REDIRECT_REFUSED")


def guarded_http_get(path, params, key):
    """Only the free quota check and The Odds API's current-odds endpoints. No redirects and no retries."""
    codes = "|".join(re.escape(c) for c in SPORTS)
    quota_check = path == "/sports/" and params is None
    current = re.fullmatch(rf"/sports/(?:{codes})(?:/events/[A-Za-z0-9]+)?/odds", path) is not None
    if not quota_check and not current:
        raise ValueError("ENDPOINT_NOT_ALLOWED")
    if current and (not isinstance(params, dict) or set(params) != {"bookmakers", "markets", "oddsFormat", "dateFormat"}):
        raise ValueError("REQUEST_PARAMS_NOT_ALLOWED")
    if current and any(_is_alt(m.strip()) for m in str(params["markets"]).split(",")):
        raise ValueError("NO_ALTS: alternate markets are never requested (owner rule)")
    opener = urllib.request.build_opener(_NoRedirect())
    return http_get(path, params, key, opener=opener.open)


def board_path(path):
    path = Path(path)
    return path.with_name(path.stem + ".board.json")


def _write_new(path, body):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(body)


def _private_root(folder):
    root = private_archive_root(folder)
    for parent in (root, *root.parents):
        if (parent / ".git").exists():
            raise ValueError("RAW_ODDS_ARCHIVE_MUST_BE_OUTSIDE_PUBLIC_REPO")
    return root


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _timing(seen, book_seen, captured, start):
    """PREGAME only when observed and captured before tip and not stale at the capture/evaluation clock."""
    if captured >= start or seen >= start or (book_seen is not None and book_seen >= start):
        return "NOT_PREGAME"
    if seen > captured or (book_seen is not None and book_seen > captured):
        return "NOT_PREGAME"
    if captured - seen > timedelta(minutes=K.MAX_AGE_MIN):
        return "STALE"
    return "PREGAME"


def stamped_rows(events, sport, captured_utc, raw_sha):
    """One row per bookmaker outcome. Provider team names stay unchanged for the board crosswalk."""
    result, left_out = [], []

    def leave(ev, book, market, reason):
        left_out.append(dict(event_id=ev, book=book, market=market, reason=reason))

    for ev in events:
        try:
            if SPORTS.get(ev["sport_key"]) != sport:
                raise ValueError("SPORT_NOT_RECOGNIZED")
            start = _utc(ev["commence_time"])
            if start is None:
                raise ValueError("NO_START_TIME")
            if not all(isinstance(ev[k], str) and ev[k].strip() for k in ("id", "home_team", "away_team")):
                raise ValueError("EVENT_NOT_RECOGNIZED")
            _team(ev["away_team"], sport)
            _team(ev["home_team"], sport)
            books = ev["bookmakers"]
            if not isinstance(books, list):
                raise ValueError("BOOKS_NOT_RECOGNIZED")
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            leave(ev.get("id") if isinstance(ev, dict) else None, None, None,
                  str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
            continue
        for book in books:
            if not isinstance(book, dict) or not isinstance(book.get("key"), str) or not book["key"].strip():
                leave(ev["id"], None, None, "NO_BOOK")
                continue
            name = book["key"]
            markets = book.get("markets")
            if not isinstance(markets, list):
                leave(ev["id"], name, None, "MARKETS_NOT_RECOGNIZED")
                continue
            for m in markets:
                key = m.get("key") if isinstance(m, dict) else None
                try:
                    if not isinstance(key, str) or not isinstance(m.get("outcomes"), list):
                        raise ValueError("MARKET_NOT_RECOGNIZED")
                    _market(key)
                    if _is_alt(key):
                        raise ValueError("NO_ALTS: alternate lines are never admitted (owner rule)")
                    seen = _utc(m.get("last_update")) if isinstance(m.get("last_update"), str) else None
                    if seen is None:
                        raise ValueError("NO_TIME_SEEN")
                    book_seen = None
                    if book.get("last_update") is not None:
                        book_seen = _utc(book["last_update"]) if isinstance(book["last_update"], str) else None
                        if book_seen is None:
                            raise ValueError("BOOK_TIME_NOT_RECOGNIZED")
                    captured = _utc(captured_utc)
                    if captured is None:
                        raise ValueError("NO_CAPTURE_TIME")
                    if seen > captured or (book_seen is not None and book_seen > captured):
                        raise ValueError("OBSERVED_AFTER_CAPTURE")
                    made = []
                    for o in m["outcomes"]:
                        if not isinstance(o, dict) or not isinstance(o.get("name"), str) or not o["name"].strip():
                            raise ValueError("OUTCOME_NOT_RECOGNIZED")
                        price, point = o.get("price"), o.get("point")
                        if not _number(price) or abs(price) < 100:
                            raise ValueError("AMERICAN_PRICE_INVALID")
                        if point is not None and not _number(point):
                            raise ValueError("LINE_INVALID")
                        made.append(dict(
                            sport=sport, sport_key=ev["sport_key"], event_id=ev["id"],
                            home_team=ev["home_team"], away_team=ev["away_team"],
                            commence_utc=_stamp(start), market=key, book=name,
                            selection=o["name"], description=o.get("description"), point=point, price=price,
                            observed_utc=_stamp(seen), book_last_update=book.get("last_update"),
                            market_last_update=m["last_update"], captured_utc=captured_utc,
                            evaluated_utc=captured_utc,
                            timing=_timing(seen, book_seen, captured, start),
                            source=SOURCE, payload_sha256=raw_sha, mode="PAPER", units=0))
                    result.extend(made)
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    leave(ev["id"], name, key, str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
    return result, left_out


def fetch(sport, folder, game_id=None, get=None, *, owner_request=None):
    """One manual, quota-checked pull. Saves the original bytes and a stamped board. Returns (raw file, credits left)."""
    if owner_request != OWNER_RUN:
        raise PermissionError("OWNER_RUN_IT_REQUIRED: pull only when Isaac says \"run it\"")
    if sport not in SPORTS.values():
        raise ValueError("SPORT_NOT_ALLOWED")
    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        raise PermissionError("LOCAL_PULLS_ONLY: The Odds API key is a local secret")
    code = {v: k for k, v in SPORTS.items()}[sport]
    markets = ONE_GAME + (NFL_PROPS if sport == "NFL" else ()) if game_id else MAIN
    if any(_is_alt(m) for m in markets):
        raise ValueError("NO_ALTS: alternate markets are never requested (owner rule)")
    if game_id is not None and (not isinstance(game_id, str) or not game_id.isascii() or not game_id.isalnum()):
        raise ValueError("GAME_ID_INVALID")
    root = _private_root(folder)
    key = os.environ.get("ODDS_API_KEY", "")
    if not key.strip():
        raise ValueError("BLOCK_NO_KEY: ODDS_API_KEY is not set")
    get = guarded_http_get if get is None else get
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not os.access(root, os.W_OK | os.X_OK):
        raise PermissionError("ARCHIVE_NOT_WRITABLE")

    requested = _stamp()
    before = get("/sports/", None, key)[1]                    # this call is free
    check_budget(before, len(markets))
    endpoint = f"/sports/{code}/events/{game_id}/odds" if game_id else f"/sports/{code}/odds"
    params = dict(bookmakers=",".join(BOOKS), markets=",".join(markets), oddsFormat="american", dateFormat="iso")
    body, quota = get(endpoint, params, key)
    captured = _stamp()
    if key.encode("utf-8") in body:
        raise ValueError("SECRET_ECHO: response not saved")

    raw_sha = _sha(body)
    path = root / f"{sport}_{_utc(captured):%Y%m%dT%H%M%S%fZ}_{raw_sha[:16]}.json"
    n = 0
    while path.exists() or board_path(path).exists():
        n += 1
        path = root / f"{sport}_{_utc(captured):%Y%m%dT%H%M%S%fZ}_{raw_sha[:16]}_{n}.json"
    _write_new(path, body)

    last = quota.get("last")
    if last is None or last > len(markets):
        raise QuotaStop(f"CHARGED_MORE_THAN_PLANNED: {last} for {len(markets)}. The response is saved in {path}")
    if quota.get("remaining") is None or quota.get("used") is None:
        raise QuotaStop(f"QUOTA_HEADERS_MISSING after pull. The response is saved in {path}")
    if quota["remaining"] < RESERVE or quota["used"] > TARGET:
        raise QuotaStop(f"QUOTA_LIMIT_EXCEEDED after pull. The response is saved in {path}")

    doc = strict_json(body)
    if game_id:
        if not isinstance(doc, dict) or doc.get("id") != game_id:
            raise ValueError(f"RESPONSE_NOT_REQUESTED_GAME. The response is saved in {path}")
        events = [doc]
    else:
        if not isinstance(doc, list):
            raise ValueError(f"RESPONSE_NOT_A_BOARD. The response is saved in {path}")
        events = doc
    data, left_out = stamped_rows(events, sport, captured, raw_sha)
    board = dict(
        schema=SCHEMA, mode="PAPER", units=0, auto_wagers=False, private=True,
        ruling="Owner Odds API ruling, 2026-12-23", plan="free",
        source=SOURCE, sport=sport, price_of_record="draftkings",
        requested_utc=requested, captured_utc=captured, owner_request=OWNER_RUN,
        request=dict(method="GET", url=API + endpoint, params=params),
        quota_before=dict(before), quota_after=dict(quota), credits_used=last,
        raw_file=path.name, raw_bytes=len(body), raw_sha256=raw_sha,
        row_count=len(data), rows=data, left_out=left_out, rows_sha256=_sha(_canonical(data)))
    board["board_sha256"] = _sha(_canonical(board))
    encoded = json.dumps(board, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    if key.encode("utf-8") in encoded:
        raise ValueError("SECRET_ECHO: board not saved")
    _write_new(board_path(path), encoded)
    return path, quota["remaining"]


def verify_board(path):
    """Offline: verify a stamped board against its saved original response."""
    path = Path(path)
    doc = strict_json(path.read_bytes())
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError("NOT_A_STAMPED_BOARD")
    sealed = dict(doc)
    digest = sealed.pop("board_sha256", None)
    if digest != _sha(_canonical(sealed)):
        raise ValueError("BOARD_HASH_MISMATCH")
    name = doc.get("raw_file")
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise ValueError("RAW_FILE_INVALID")
    raw = (path.parent / name).read_bytes()
    if _sha(raw) != doc.get("raw_sha256") or len(raw) != doc.get("raw_bytes"):
        raise ValueError("RAW_HASH_MISMATCH")
    if (doc.get("mode"), doc.get("units"), doc.get("auto_wagers"), doc.get("source")) != ("PAPER", 0, False, SOURCE):
        raise ValueError("BOARD_MARKERS_INVALID")
    original = strict_json(raw)
    events = original if isinstance(original, list) else [original]
    data, left_out = stamped_rows(events, doc["sport"], doc["captured_utc"], doc["raw_sha256"])
    if data != doc.get("rows") or left_out != doc.get("left_out") or len(data) != doc.get("row_count") \
            or _sha(_canonical(data)) != doc.get("rows_sha256"):
        raise ValueError("BOARD_ROWS_MISMATCH")
    return doc


def _receipt(path):
    doc = verify_board(path)
    return dict(mode="PAPER", units=0, board=str(path), source=doc["source"], captured_utc=doc["captured_utc"],
                rows=doc["row_count"], left_out=len(doc["left_out"]), credits_used=doc["credits_used"],
                credits_remaining=doc["quota_after"]["remaining"], raw_sha256=doc["raw_sha256"],
                board_sha256=doc["board_sha256"])


def main(argv, get=None):
    argv = list(argv)
    owner_request = None
    if len(argv) >= 2 and argv[-2] == "--owner-says":
        owner_request = argv[-1]
        argv = argv[:-2]
    if argv[:1] == ["--fetch"] and len(argv) in (3, 4) and argv[1] in SPORTS.values():
        path, _ = fetch(*argv[1:], get=get, owner_request=owner_request)
        print(json.dumps(_receipt(board_path(path)), sort_keys=True))
        return 0
    if len(argv) != 1 or owner_request is not None or argv[0].startswith("-"):
        print(__doc__); return 2
    if argv[0].endswith(".board.json"):
        print(json.dumps(_receipt(argv[0]), sort_keys=True))
        return 0
    with open(argv[0], encoding="utf-8") as f:
        doc = json.load(f)
    dk, others, out = rows(doc if isinstance(doc, list) else [doc], os.path.basename(argv[0]))
    print(K.report(dk, others, datetime.now(timezone.utc)))
    print("\n".join(f"left out: {what}: {why}" for what, why in out))
    return 0


def cli():
    try:
        return main(sys.argv[1:])
    except urllib.error.HTTPError as exc:
        print(f"HTTP_ERROR {exc.code}", file=sys.stderr)
    except urllib.error.URLError:
        print("NETWORK_ERROR", file=sys.stderr)
    except (QuotaStop, ValueError, PermissionError, OSError) as exc:
        message = str(exc)
        key = os.environ.get("ODDS_API_KEY", "")
        if key:
            message = message.replace(key, "[redacted]")
        print(f"ODDS_FEED_STOP: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(cli())
