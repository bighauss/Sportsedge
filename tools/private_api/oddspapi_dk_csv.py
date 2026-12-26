"""OddsPapi DraftKings odds (opened vault envelopes) -> DK capture CSV for the existing intakes. PAPER / 0u.

Owner ruling 2026-12-26: the owner's or Muse's capture is the price of record; EndzoneAPI and OddsPapi
DraftKings lines fill what is missing. This writes the Muse CSV columns that
models/cfb/cfb_dk_csv_intake.py reads, so every intake guard applies unchanged: CFBD orientation and
kickoff, conflicting duplicates, --asof-utc.

  player, team, game ("Away @ Home"), market, line, over_price, under_price, capture_time_ct

Conventions (Muse, as the intake documents):
  * Spread / 1H Spread / Alt Spread: line = home spread, over_price = home, under_price = away.
  * Moneyline: over = home, under = away. Totals: over/under. Team Total: team column, over/under.
OddsPapi lists a game as "participant1 v participant2" with participant1 at home (checked on CIN@IND
2026-12-26: Colts are participant1, and handicap 9.5 outcome 1 is Colts +9.5 -112, the same DK
quote EndzoneAPI served). Its spread handicap is participant1's. Neutral-site bowls are re-oriented
by the intake from CFBD.

Only DraftKings and only the owner pricing scope (full game and 1H spread/total, moneyline, team
totals, alt spreads and totals). Fail closed: no DraftKings block, DK marked inactive or
suspended, an unknown market id, a fixture missing from the fixtures response, or two fixtures for
one game label are refused. An inactive or one-sided quote is left out. Two main-line quotes for one
market are a conflict: the market is refused, never guessed.

capture_time_ct is when the response was received (envelope response_utc), rounded UP to the minute
the intake reads, so a quote never looks earlier than it was observed. It is not DK's last change.
Envelopes from before per-call receipts (no response_utc) carry only the batch's request clock: they
are refused unless --allow-legacy-batch-clock, and then labelled BATCH_CLOCK_UNVERIFIED in provenance.
The output holds DK prices: write it to a private directory, never commit it. A sidecar
<out>.provenance.json records the source, request time and sha256 of every input envelope.

  python tools/private_api/oddspapi_dk_csv.py --markets M.json --fixtures F.json \\
      --odds O1.json [O2.json ...] --out PRIVATE/dk.csv
"""
import argparse, csv, datetime as dt, hashlib, io, json, os, sys
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
COLS = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]
SCOPE = {("spreads", "result"): "Spread", ("spreads", "p1+p2"): "1H Spread",
         ("totals", "result"): "Total", ("totals", "p1+p2"): "1H Total",
         ("moneyline", "result"): "Moneyline",
         ("teamtotals-team1", "result"): "Team Total", ("teamtotals-team2", "result"): "Team Total"}
ALT = {"Spread": "Alt Spread", "Total": "Alt Total"}


class ConvertError(Exception):
    pass


def body(env):
    if env.get("service") != "oddspapi" or env.get("http_status") != 200:
        raise ConvertError(f"NOT_AN_OK_ODDSPAPI_RESPONSE {env.get('tool')} {env.get('http_status')}")
    b = env["body"]
    return json.loads(b) if isinstance(b, str) else b


def _line(x):
    return f"{x:+g}" if x else "0"


def ct_minute_up(observed_utc):
    """CT "h:mm AM" for the intake, rounded up to the minute; refuses a round-up across CT midnight
    (the intake takes the date separately, so it would read a whole day early)."""
    local = observed_utc.astimezone(CT)
    up = local.replace(second=0, microsecond=0)
    if up < local:
        up += dt.timedelta(minutes=1)
    if up.date() != local.date():
        raise ConvertError("OBSERVATION_ROUNDS_ACROSS_CT_MIDNIGHT")
    return up.strftime("%I:%M %p").lstrip("0")   # the intake reads "8:15 AM"


def observation(e, allow_legacy):
    """(aware observed instant, basis) from an opened envelope."""
    utc = lambda k: dt.datetime.strptime(e[k], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    if e.get("response_utc"):
        req, resp = utc("request_utc"), utc("response_utc")
        if resp < req:
            raise ConvertError("RESPONSE_BEFORE_REQUEST")
        return resp, "RESPONSE_RECEIVED"
    if not allow_legacy:
        raise ConvertError("NO_RESPONSE_RECEIPT: envelope has only the batch request clock")
    return utc("request_utc"), "BATCH_CLOCK_UNVERIFIED"


def fixture_rows(odds, catalog, fixtures, observed_utc):
    """-> (csv rows, report). observed_utc: the pull's request time (aware datetime)."""
    fid = odds.get("fixtureId")
    fx = [f for f in fixtures if f.get("fixtureId") == fid]
    if len(fx) != 1:
        raise ConvertError(f"FIXTURE_NOT_UNIQUE {fid}")
    fx = fx[0]
    home, away = fx["participant1ShortName"], fx["participant2ShortName"]
    game = f"{away} @ {home}"
    dk = (odds.get("bookmakerOdds") or {}).get("draftkings")
    if not dk:
        return [], [(game, "NO_DRAFTKINGS")]
    if not dk.get("bookmakerIsActive") or dk.get("suspended"):
        return [], [(game, "DRAFTKINGS_INACTIVE_OR_SUSPENDED")]
    t = ct_minute_up(observed_utc)
    main, alts, report = {}, {}, []
    for mid, mk in dk.get("markets", {}).items():
        c = catalog.get(int(mid))
        if c is None:
            raise ConvertError(f"UNKNOWN_MARKET_ID {mid}")
        name = SCOPE.get((c["marketType"], c["period"]))
        if not name or c.get("playerProp") or not mk.get("marketActive", True):
            continue
        names = {str(o["outcomeId"]): o["outcomeName"] for o in c["outcomes"]}
        q, is_main = {}, set()
        for oid, o in mk.get("outcomes", {}).items():
            for p in o.get("players", {}).values():
                if p.get("playerName") or not p.get("active"):
                    continue
                q[names.get(oid)] = int(str(p["priceAmerican"]).replace("+", ""))
                is_main.add(bool(p.get("mainLine")))
        team = ""
        if name == "Team Total":
            team = home if c["marketType"].endswith("team1") else away
        if name in ("Spread", "1H Spread", "Moneyline"):
            pair = (q.get("1"), q.get("2"))
        else:
            pair = (q.get("Over"), q.get("Under"))
        if None in pair:
            continue  # one-sided or inactive: left out
        line = "" if name == "Moneyline" else _line(c["handicap"])
        row = {"player": "", "team": team, "game": game, "line": line,
               "over_price": str(pair[0]), "under_price": str(pair[1]), "capture_time_ct": t}
        if is_main == {True}:
            key = (name, team)
            if key not in main:
                main[key] = dict(row, market=name)
            elif main[key] is not None and main[key] != dict(row, market=name):
                report.append((game, f"CONFLICTING_MAIN {name} {team}".strip()))
                main[key] = None
        elif name in ALT and is_main == {False}:
            key = (name, line)
            if key not in alts:
                alts[key] = dict(row, market=ALT[name])
            elif alts[key] is not None and alts[key] != dict(row, market=ALT[name]):
                report.append((game, f"CONFLICTING_ALT {ALT[name]} {line}"))
                alts[key] = None
    rows = [r for r in main.values() if r] + [r for k, r in sorted(alts.items())
                                               if r and not any(m and m["market"] == k[0] and m["line"] == k[1]
                                                          for m in main.values())]
    report.append((game, f"OK {len(rows)} rows"))
    return rows, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--markets", required=True)
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--odds", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-legacy-batch-clock", action="store_true",
                    help="accept envelopes without response_utc; their rows are labelled BATCH_CLOCK_UNVERIFIED")
    a = ap.parse_args(argv)
    paths = [a.markets, a.fixtures, *a.odds]
    if len(set(map(os.path.realpath, paths))) != len(paths):
        raise ConvertError("DUPLICATE_INPUT_FILE")
    raw = {p: open(p, "rb").read() for p in paths}
    env = {p: json.loads(b) for p, b in raw.items()}
    catalog = {m["marketId"]: m for m in body(env[a.markets])}
    fixtures = body(env[a.fixtures])
    out_rows, report, labels, basis = [], [], {}, {}
    for p in a.odds:
        e = env[p]
        observed, basis[p] = observation(e, a.allow_legacy_batch_clock)
        rows, rep = fixture_rows(body(e), catalog, fixtures, observed)
        for r in rows:
            if labels.setdefault(r["game"], p) != p:
                raise ConvertError(f"GAME_IN_TWO_RESPONSES {r['game']}")
        out_rows += rows
        report += rep
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
    w.writeheader()
    w.writerows(out_rows)
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(buf.getvalue())
    prov = {"schema": "sportsedge-oddspapi-dk-csv-v1", "source": "oddspapi v4, bookmaker draftkings",
            "price_role": "gap fill after the owner/Muse capture (owner ruling 2026-12-26)",
            "inputs": {os.path.basename(p): {"sha256": hashlib.sha256(b).hexdigest(),
                                             "request_utc": env[p].get("request_utc"),
                                             "response_utc": env[p].get("response_utc"),
                                             "observed_basis": basis.get(p)} for p, b in raw.items()},
            "observation_verified": all(v == "RESPONSE_RECEIVED" for v in basis.values()),
            "csv_sha256": hashlib.sha256(buf.getvalue().encode()).hexdigest(), "report": report}
    fd = os.open(a.out + ".provenance.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(prov, f, indent=1)
    for g, s in report:
        print(f"{g}: {s}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConvertError as e:
        sys.exit(f"REFUSED: {e}")
