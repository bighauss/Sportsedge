"""DraftKings capture on the free Odds API plan (owner-approved 2026-12-03). PAPER / 0u / NON_COUNTED.

Budget (credits / month): target 400, contingency 100 of the 500-credit free plan.
  * Hard stop: before every paid call, read x-requests-remaining / x-requests-used from a FREE /v4/sports call (or
    the previous response) and abort if remaining - cost < RESERVE or used + cost > TARGET. After every paid call,
    fail if x-requests-last exceeds the planned cost.
  * nfl_props: one event-odds call per NFL game whose kickoff is in [now+WINDOW_LO, now+WINDOW_HI); DK only;
    4 markets -> <= 4 credits per game (about 275/month).
  * cbb_lines: one featured-odds call (spreads, totals; DK only) -> 2 credits per call, twice a day (about 124/month).
Records: our own capture clock (UTC), DK last_update, commence time, paired over/under (or home/away) prices with a
PAIRED / UNPAIRED flag, and the sha256 of the raw payload. Rows whose commence time is not after the capture clock are
flagged NOT_PREGAME and never counted as closes. Raw payloads are third-party data: written only to a local directory
that the workflow encrypts before upload; never committed. The API key is read from the environment, sent only in
the x-api-key header, and never printed.
"""
import argparse, datetime as dt, hashlib, json, os, sys, urllib.error, urllib.parse, urllib.request

API = "https://api.the-odds-api.com/v4"
TARGET, RESERVE = 400, 100
WINDOW_LO_MIN, WINDOW_HI_MIN = 2, 17          # pairs with a */15 cron: each kickoff falls in one slot
NFL_PROP_MARKETS = ("player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions")
CBB_MARKETS = ("spreads", "totals")
SPORT = {"nfl_props": "americanfootball_nfl", "cbb_lines": "basketball_ncaab"}


class QuotaStop(Exception):
    pass


def _digits(h):
    """Strict: the whole header must be 1-9 ASCII digits (loose-digit class, cf. #658); anything else -> None -> stop."""
    v = str(h or "").strip()
    return int(v) if v and len(v) <= 9 and all(ch in "0123456789" for ch in v) else None


def http_get(path, params, key, opener=urllib.request.urlopen):
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    req = urllib.request.Request(f"{API}{path}{q}", headers={"x-api-key": key, "User-Agent": "sportsedge-paper-capture"})
    with opener(req, timeout=30) as r:
        body = r.read()
        hdr = {k.lower(): v for k, v in r.headers.items()}
    quota = dict(remaining=_digits(hdr.get("x-requests-remaining")), used=_digits(hdr.get("x-requests-used")),
                 last=_digits(hdr.get("x-requests-last")))
    return body, quota


def check_budget(quota, cost, target=TARGET, reserve=RESERVE):
    if quota["remaining"] is None or quota["used"] is None:
        raise QuotaStop("QUOTA_HEADERS_MISSING")
    if quota["remaining"] - cost < reserve:
        raise QuotaStop(f"RESERVE_STOP remaining={quota['remaining']} cost={cost} reserve={reserve}")
    if quota["used"] + cost > target:
        raise QuotaStop(f"TARGET_STOP used={quota['used']} cost={cost} target={target}")


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def flatten(event, captured, payload_sha):
    """One row per (bookmaker, market, outcome) with pairing within (market, point/description)."""
    rows = []
    commence = event.get("commence_time")
    pregame = bool(commence) and parse_ts(commence) > captured
    for bk in event.get("bookmakers", []):
        if bk.get("key") != "draftkings":
            continue
        for mk in bk.get("markets", []):
            groups = {}
            for o in mk.get("outcomes", []):
                g = (o.get("description"), abs(o["point"]) if mk["key"] == "spreads" and o.get("point") is not None else o.get("point"))
                groups.setdefault(g, []).append(o)
            for g, outs in groups.items():
                paired = len(outs) == 2
                for o in outs:
                    rows.append(dict(event_id=event.get("id"), sport=event.get("sport_key"), commence_utc=commence,
                                     home=event.get("home_team"), away=event.get("away_team"), book="draftkings",
                                     market=mk["key"], book_last_update=mk.get("last_update") or bk.get("last_update"),
                                     name=o.get("name"), description=o.get("description"), point=o.get("point"),
                                     price_american=o.get("price"), pairing="PAIRED" if paired else "UNPAIRED",
                                     timing="PREGAME" if pregame else "NOT_PREGAME", captured_utc=iso(captured),
                                     payload_sha256=payload_sha, source="the-odds-api v4 (DK only)", status="PAPER/0u/NON_COUNTED"))
    return rows


def run(line, out_dir, key, now=None, dry_run=False, get=http_get):
    now = now or dt.datetime.now(dt.timezone.utc)
    os.makedirs(out_dir, exist_ok=True)
    log = dict(line=line, started_utc=iso(now), dry_run=dry_run, paid_calls=0, credits_planned=0, credits_charged=0, events=0, rows=0)
    _, quota = get("/sports/", None, key)          # free
    log["quota_start"] = dict(quota)
    sport = SPORT[line]
    calls = []
    if line == "nfl_props":
        lo, hi = now + dt.timedelta(minutes=WINDOW_LO_MIN), now + dt.timedelta(minutes=WINDOW_HI_MIN)
        body, q2 = get(f"/sports/{sport}/events", {"commenceTimeFrom": iso(lo), "commenceTimeTo": iso(hi)}, key)  # free
        evs = [e for e in json.loads(body) if lo <= parse_ts(e["commence_time"]) < hi]
        calls = [(f"/sports/{sport}/events/{e['id']}/odds", {"regions": "us", "bookmakers": "draftkings",
                  "markets": ",".join(NFL_PROP_MARKETS), "oddsFormat": "american", "dateFormat": "iso"}, len(NFL_PROP_MARKETS)) for e in evs]
    else:
        calls = [(f"/sports/{sport}/odds", {"regions": "us", "bookmakers": "draftkings", "markets": ",".join(CBB_MARKETS),
                  "oddsFormat": "american", "dateFormat": "iso"}, len(CBB_MARKETS))]
    rows = []
    for path, params, cost in calls:
        check_budget(quota, cost)
        log["credits_planned"] += cost
        if dry_run:
            continue
        captured = dt.datetime.now(dt.timezone.utc) if get is http_get else now
        body, quota = get(path, params, key)
        log["paid_calls"] += 1
        if quota["last"] is not None:
            log["credits_charged"] += quota["last"]
            if quota["last"] > cost:
                raise QuotaStop(f"CHARGE_EXCEEDED_PLAN last={quota['last']} planned={cost}")
        sha = hashlib.sha256(body).hexdigest()
        with open(os.path.join(out_dir, f"raw_{sha[:16]}.json"), "wb") as fh:
            fh.write(body)
        data = json.loads(body)
        events = data if isinstance(data, list) else [data]
        log["events"] += len(events)
        for e in events:
            rows += flatten(e, captured, sha)
    log["rows"] = len(rows)
    log["rows_paired"] = sum(1 for r in rows if r["pairing"] == "PAIRED")
    log["rows_not_pregame"] = sum(1 for r in rows if r["timing"] != "PREGAME")
    log["quota_end"] = dict(quota)
    with open(os.path.join(out_dir, "rows.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    with open(os.path.join(out_dir, "capture_log.json"), "w") as fh:
        json.dump(log, fh, indent=1, sort_keys=True)
    return log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--line", choices=sorted(SPORT), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    key = os.environ.get("ODDS_API_KEY", "")
    if not key:
        print("BLOCK_NO_KEY"); return 2
    try:
        log = run(a.line, a.out, key, dry_run=a.dry_run)
    except QuotaStop as e:
        print(f"QUOTA_STOP {e}"); return 3
    except urllib.error.HTTPError as e:
        print(f"HTTP_ERROR {e.code}"); return 4
    # aggregate-only stdout (no key, no raw odds)
    print(json.dumps({k: log[k] for k in ("line", "dry_run", "paid_calls", "credits_planned", "credits_charged", "events", "rows",
                                         "rows_paired", "rows_not_pregame", "quota_start", "quota_end")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
