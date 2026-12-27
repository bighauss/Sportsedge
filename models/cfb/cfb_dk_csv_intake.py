"""DK capture CSV (meta-muse-ai format) -> CFB RUN IT line intake JSON. PAPER / 0u.

CSV columns: player, team, game ("Away @ Home"), market, line, over_price, under_price, capture_time_ct.
Conventions (Muse): Spread / 1H Spread line = home spread, over_price = home, under_price = away;
Moneyline over = home, under = away; Total / 1H Total over/under; Team Total: team column, over/under.

Only the owner pricing scope is converted (full-game and 1H spread/total, moneyline, team totals,
and, since the owner's Dec 17 2026 approval, alternate spreads and totals); props and every other
alternate market are skipped. Alt Spread / Alt Total rows follow their main market's convention
(Alt Spread line = home spread, over_price = home, under_price = away) and are kept per line as
altSpreads / altTotals ladders; a rung missing either price is one-sided and is left out. Orientation comes from CFBD: a DK game listed the other way round is
flipped with its prices swapped. Fail closed:
  * a game with no CFBD record is reported NO_CFBD_GAME and left out;
  * a game whose CFBD kickoff is not confirmed (startTimeTBD) is reported KICKOFF_TIME_TBD and left out;
  * two different quotes for one market/team -> CONFLICTING_DUPLICATE (exit 2);
  * a row captured at or after CFBD kickoff -> the game is left out (CAPTURED_AFTER_KICKOFF);
  * with --asof-utc, a row captured more than MAX_CAPTURE_AGE (36 h) before it -> the game is left out
    (CAPTURE_STALE): a --capture-date typo or an old file must not stand in for the current board;
  * a Total / 1H Total / Team Total line <= 0 -> NONPOSITIVE_TOTAL (exit 2); a nonpositive Alt Total rung
    drops that ladder;
  * a game whose nonzero Spread lays points on the Moneyline underdog -> its Spread and Alt Spread ladder
    are withheld (SPREAD_SIGN_DISAGREES_ML Spread); when at least SIGN_MIN_DISAGREE checked games
    disagree and they are more than half of the checked games, the whole file is refused
    (SPREAD_SIGN_CONVENTION_MISMATCH, exit 2), the rule of models/cbb/cbb_capture_sign_guard.py;
  * an unreadable capture clock -> BAD_CAPTURE_TIME (exit 2); "08:58 AM" and zero-padded 24-hour clocks are read;
  * a lone spread/total row whose no-vig price is more than MAX_OFF_EVEN from 50% is a ladder rung with a
    main-market label -> MAIN_LINE_LOOKS_LIKE_ALT_RUNG, not used as the main line;
  * one CFBD game under two DK labels, both with supported rows -> DUPLICATE_GAME_LABEL (exit 2); a label with
    no supported row is reported NO_SUPPORTED_MARKET and cannot poison another label;
  * lines must be plain decimal half points ("3", "3.0", "-3.50"; never "1e1" or "-3.5000000000000001");
    equal lines and equal implied prices (+100 / -100) are one quote; a Spread price without its line is
    NO_LINE; a Moneyline row with a nonzero line is withheld (MONEYLINE_LINE_NOT_EMPTY); the sign hold also
    withholds the 1H Spread; a game with nothing two-sided read is NO_PRICE, not OK;
  * the CSV header must hold every required column exactly once (BAD_HEADER, exit 2).
An Alt Spread row whose team column names a side is read for that side (line and over_price are that
team's); a team that is not in the game drops the ladder. Rows that cannot be read (a one-sided main
market, a main Spread/Total/Moneyline row with a team, a Team Total for a team not in the game, a
misspelt in-scope market name) are reported, not dropped silently.
Owner team exclusions are applied by cfb_run_it at pricing time, not here.

The output holds DK prices: write it to a private directory. Never commit it (the repo is public).

Usage:
  python models/cfb/cfb_dk_csv_intake.py CSV --capture-date YYYY-MM-DD --season 2026 \\
      [--season-type postseason|regular|both] [--cfbd-games games.json] --out PRIVATE/intake.json
CFBD games are fetched with CFBD_API_KEY (as cfb_run_it does) unless --cfbd-games is given.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
import unicodedata
from decimal import Decimal
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
IN_SCOPE = {"Spread", "Moneyline", "Total", "Team Total", "1H Spread", "1H Total"}
ALT_SCOPE = {"Alt Spread", "Alt Total"}
LABELS = {"1st Half Spread": "1H Spread", "1st Half Total": "1H Total",      # DK's long labels, same markets
          "Alternate Spread": "Alt Spread", "Alternate Total": "Alt Total"}
MAX_OFF_EVEN = 0.15     # data-integrity bound (as cfb_alt_lines.MAX_OFF_MAIN); DK mains sit within 0.05
# DK display names that differ from CFBD school names (exact, extend only with evidence)
DK_TO_CFBD = {"Miami FL": "Miami", "Miami OH": "Miami (OH)", "Appalachian State": "App State"}
MAX_CAPTURE_AGE = dt.timedelta(hours=36)   # vs --asof-utc; a bowl-day capture taken the evening before passes
SIGN_MIN_DISAGREE = 5
REQUIRED_COLUMNS = ("team", "game", "market", "line", "over_price", "under_price", "capture_time_ct")


class IntakeError(ValueError):
    pass


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


# market names one spelling away from the scope ("Spread ", "spread", "Point Spread"): reported, never read
NEAR_MISS = {norm(m) for m in IN_SCOPE | ALT_SCOPE} | {"pointspread", "gamespread", "gametotal", "totalpoints"}


def odds(s):
    s = (s or "").strip().replace("−", "-")
    if not s:
        return None
    if not re.fullmatch(r"[+-]?\d+", s):
        raise IntakeError("BAD_PRICE:" + s)
    if abs(int(s)) < 100:
        raise IntakeError("BAD_PRICE")
    return int(s)


def _alt_line(s):
    # plain decimal text only, exact half points: "3", "3.0", "-3.50"; never "1e1" or a float that rounds to .5
    s = (s or "").strip().replace("\u2212", "-")
    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", s) or (Decimal(s) * 2) % 1 != 0:
        raise IntakeError("BAD_ALT_LINE:" + s)
    return float(Decimal(s)) + 0.0


def _same_price(p, q):
    """American prices equal as implied probabilities: +100 and -100 are one even-money price."""
    return p == q or (p is not None and q is not None and _implied(p) == _implied(q))


def _same_quote(v, w):
    return v[0] == w[0] and _same_price(v[1], w[1]) and _same_price(v[2], w[2])


def _total_line(s):
    x = _alt_line(s)
    if x <= 0:
        raise IntakeError("NONPOSITIVE_TOTAL:" + str(s).strip())
    return x + 0.0


def capture_utc(date, hhmm_ct):
    s = re.sub(r"\s*CT$", "", str(hhmm_ct or "").strip())
    for fmt, shape in (("%I:%M %p", r".*[AaPp][Mm]"), ("%H:%M", r"\d\d:\d\d"), ("%H:%M:%S", r"\d\d:\d\d:\d\d")):
        if re.fullmatch(shape, s):
            try:
                t = dt.datetime.strptime(s, fmt).time()
                break
            except ValueError:
                pass
    else:       # "7:48" could be 7:48 PM: never guessed
        raise IntakeError(f"BAD_CAPTURE_TIME:{hhmm_ct}")
    local = dt.datetime.combine(dt.date.fromisoformat(date), t, CT)
    first, second = local.astimezone(dt.timezone.utc), local.replace(fold=1).astimezone(dt.timezone.utc)
    if first != second:   # the repeated fall-back hour: minute text cannot say which
        raise ValueError(f"AMBIGUOUS_CT_TIME {date} {hhmm_ct}")
    return first


def row_observed(date, r):
    """Observation instant of a CSV row. A provider row's exact observed_utc wins, but only when it agrees
    with the row's CT date and minute (rounded up), so a wrong --capture-date cannot backdate it."""
    exact = (r.get("observed_utc") or "").strip()
    if not exact:
        return capture_utc(date, r["capture_time_ct"])
    t = dt.datetime.strptime(exact, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    local = t.astimezone(CT)
    up = local.replace(second=0) + (dt.timedelta(minutes=1) if local.second else dt.timedelta(0))
    if local.date() != dt.date.fromisoformat(date) or \
            up.strftime("%I:%M %p").lstrip("0") != r["capture_time_ct"].strip().lstrip("0"):
        raise ValueError(f"OBSERVED_UTC_DISAGREES_WITH_CT {exact} {date} {r['capture_time_ct']}")
    return t


def _is_alt_market(market):
    return bool(set(re.split(r"[\s_-]+", market.strip().casefold())) & {"alt", "alternate", "alternates"})


def _off_even(a, b):
    """Distance of side a's no-vig probability from 50%."""
    pa, pb = _implied(a), _implied(b)
    return abs(pa / (pa + pb) - 0.5)


def convert(rows, games, capture_date, asof_utc=None, *, mainline_only=False):
    """-> (intake lines, report [(game label, state)]). mainline_only leaves every alternate market out first."""
    cutoff = None
    if asof_utc is not None:
        try:
            cutoff = dt.datetime.fromisoformat(asof_utc.replace("Z", "+00:00"))
            if cutoff.tzinfo is None:
                raise ValueError
        except ValueError:
            raise IntakeError("BAD_ASOF_UTC") from None
    pairs = {}
    for game in games:
        key = frozenset((norm(game["awayTeam"]), norm(game["homeTeam"])))
        pairs.setdefault(key, []).append(game)
    by_game = {}
    lines, report = [], []
    for r in rows:
        if mainline_only and _is_alt_market(r["market"]):
            report.append((r["game"], "OWNER_EXCLUDED_ALT " + r["market"])); continue
        by_game.setdefault(r["game"], []).append({**r, "market": LABELS.get(r["market"], r["market"])})
    seen_ids, sign_checked, sign_bad = {}, 0, 0
    for label, rs in by_game.items():
        parts = [p.strip() for p in label.split(" @ ")]
        if len(parts) != 2:
            report.append((label, "BAD_GAME_LABEL")); continue
        a, h = (DK_TO_CFBD.get(p, p) for p in parts)
        matches = pairs.get(frozenset((norm(a), norm(h))), [])
        if len(matches) != 1:
            report.append((label, "AMBIGUOUS_CFBD_GAME" if matches else "NO_CFBD_GAME"))
            continue
        g = matches[0]
        if not any(r["market"] in IN_SCOPE or r["market"] in ALT_SCOPE for r in rs):
            # no supported row: this label cannot conflict with another label's prices; keep it in the census
            report.append((label, "NO_SUPPORTED_MARKET"))
            report += [(label, f"MARKET_NOT_READ {m!r}") for m in dict.fromkeys(
                r["market"] for r in rs if norm(r["market"]) in NEAR_MISS)]
            continue
        if g["id"] in seen_ids:
            raise IntakeError(f"DUPLICATE_GAME_LABEL {seen_ids[g['id']]!r} and {label!r} are one CFBD game")
        seen_ids[g["id"]] = label
        flip = norm(a) != norm(g["awayTeam"])
        if "startTimeTBD" in g and g["startTimeTBD"] is not False:
            # placeholder startDate: no capture-vs-kickoff check is possible
            report.append((label, "KICKOFF_TIME_TBD")); continue
        ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        if ko.tzinfo is None:
            raise IntakeError("KICKOFF_TIMEZONE_REQUIRED")
        if cutoff and cutoff >= ko:
            report.append((label, "ASOF_AT_OR_AFTER_KICKOFF"))
            continue
        refusal = "CAPTURED_AFTER_KICKOFF"
        latest = None
        q, alt_bad, notes, ml_bad, skipped = {}, set(), [], False, {}
        for r in rs:
            if r["market"] not in IN_SCOPE and r["market"] not in ALT_SCOPE:
                if norm(r["market"]) in NEAR_MISS:
                    if f"MARKET_NOT_READ {r['market']!r}" not in notes:
                        notes.append(f"MARKET_NOT_READ {r['market']!r}")
                elif not (r.get("player") or "").strip() and (r["over_price"] or "").strip() and (r["under_price"] or "").strip():
                    skipped[r["market"]] = skipped.get(r["market"], 0) + 1
                continue
            try:
                observed = row_observed(capture_date, r)
            except (ValueError, AttributeError):
                if r["market"] in IN_SCOPE:
                    raise
                if r["market"] not in alt_bad:
                    report.append((label, f"ALT_LADDER_DROPPED {r['market']} BAD_CAPTURE_TIME"))
                alt_bad.add(r["market"]); continue
            if cutoff and observed > cutoff:
                refusal = "CAPTURED_AFTER_ASOF"
                q = None
                break
            if observed >= ko:
                q = None; break
            if cutoff and cutoff - observed > MAX_CAPTURE_AGE:
                refusal = "CAPTURE_STALE"
                q = None; break
            latest = max(latest, observed) if latest else observed
            team = DK_TO_CFBD.get(r["team"].strip(), r["team"].strip())
            if r["market"] in ALT_SCOPE:
                # A bad rung drops that ladder with a report entry; it never costs the main lines.
                # A ladder has many lines per market, so each rung is keyed by its line.
                try:
                    ln = _total_line(r["line"]) if r["market"] == "Alt Total" else _alt_line(r["line"])
                    o, u = odds(r["over_price"]), odds(r["under_price"])
                    if team and r["market"] == "Alt Spread":   # a rung written for the named side
                        if norm(team) not in (norm(a), norm(h)):
                            raise IntakeError(f"TEAM_NOT_IN_GAME:{team}")
                        if norm(team) == norm(a):
                            ln, o, u = -ln + 0.0, u, o
                    elif team:
                        raise IntakeError(f"TEAM_ROW:{team}")
                    k, v = (r["market"], ln), (ln, o, u)
                    if k in q and not _same_quote(q[k], v):
                        raise IntakeError(f"CONFLICTING_DUPLICATE:{ln:g}")
                    q[k] = v
                except IntakeError as e:
                    if r["market"] not in alt_bad:
                        report.append((label, f"ALT_LADDER_DROPPED {r['market']} {e}"))
                    alt_bad.add(r["market"])
                continue
            if team and r["market"] != "Team Total":
                notes.append(f"TEAM_ROW_NOT_READ {r['market']} {team}")
            raw_line = r["line"].strip()
            if r["market"] == "Moneyline":
                if raw_line and _alt_line(raw_line) != 0:
                    notes.append(f"MONEYLINE_LINE_NOT_EMPTY {raw_line}")
                    ml_bad = True
                ln = None
            elif not raw_line:
                ln = None
            elif r["market"] in ("Total", "1H Total", "Team Total"):
                ln = _total_line(raw_line)
            else:
                ln = _alt_line(raw_line)
            k, v = (r["market"], norm(team)), (ln, odds(r["over_price"]), odds(r["under_price"]))
            if k in q and not _same_quote(q[k], v):
                raise IntakeError(f"CONFLICTING_DUPLICATE {label} {r['market']} {team}")
            q[k] = v
        if q is None:
            report.append((label, refusal)); continue
        notes += [f"MARKET_NOT_CONVERTED {m} x{n}" for m, n in sorted(skipped.items())]
        for k, v in list(q.items()):
            if k[0] in IN_SCOPE and k[0] != "Moneyline" and None not in v and _off_even(*v[1:]) > MAX_OFF_EVEN:
                notes.append(f"MAIN_LINE_LOOKS_LIKE_ALT_RUNG {k[0]} {v[0]:g}"); del q[k]
        L = {"awayTeam": g["awayTeam"], "homeTeam": g["homeTeam"], "cfbd_game_id": g["id"]}

        if cutoff and latest:
            L["captured_at"] = latest.isoformat()

        def two(market, keys, sign_line):
            v = q.get((market, ""))
            if v and (v[1] is None or v[2] is None):
                notes.append(f"ONE_SIDED {market}")
            if not v or v[1] is None or v[2] is None:
                return
            if keys[0] and v[0] is None:   # a spread price without its line is no quote
                notes.append(f"NO_LINE {market}")
                return
            line, home_p, away_p = v[0], v[1], v[2]
            if flip:
                home_p, away_p = away_p, home_p
                if sign_line and line is not None:
                    line = -line
            vals = ([line] if keys[0] else []) + [home_p, away_p]
            L.update({k: x for k, x in zip([k for k in keys if k], vals)})

        two("Spread", ("spread", "spreadHomeOdds", "spreadAwayOdds"), True)
        two("1H Spread", ("h1Spread", "h1HomeOdds", "h1AwayOdds"), True)
        if not ml_bad:
            two("Moneyline", (None, "homeMoneyline", "awayMoneyline"), False)
        for market, keys in (("Total", ("overUnder", "overOdds", "underOdds")),
                             ("1H Total", ("h1Total", "h1Over", "h1Under"))):
            v = q.get((market, ""))
            if v and v[0] is not None and v[1] is not None and v[2] is not None:
                L.update(dict(zip(keys, v)))
            elif v:
                notes.append(f"{'NO_LINE' if v[0] is None else 'ONE_SIDED'} {market}")
        for side, team in (("home", g["homeTeam"]), ("away", g["awayTeam"])):
            v = q.get(("Team Total", norm(team)))
            if v and v[0] is not None and v[1] is not None and v[2] is not None:
                L.update({f"{side}TT": v[0], f"{side}TTOver": v[1], f"{side}TTUnder": v[2]})
            elif v:
                notes.append(f"{'NO_LINE' if v[0] is None else 'ONE_SIDED'} Team Total {team}")
        notes += sorted({f"TEAM_TOTAL_TEAM_NOT_IN_GAME {r['team'].strip()}" for r in rs if r["market"] == "Team Total"
                         and norm(DK_TO_CFBD.get(r["team"].strip(), r["team"].strip()))
                         not in (norm(g["homeTeam"]), norm(g["awayTeam"]))})
        for market, key, sign_line in (("Alt Spread", "altSpreads", True), ("Alt Total", "altTotals", False)):
            ladder = []
            for (mk, ln), v in q.items():
                if mk != market or mk in alt_bad or v[1] is None or v[2] is None:
                    continue
                a, b = v[1], v[2]
                if flip and sign_line:
                    ln, a, b = -ln, b, a
                ladder.append([ln, a, b])
            if ladder:
                L[key] = sorted(ladder)
        # Spread sign vs Moneyline favourite (CFBD orientation): the favourite must lay the points
        hm, am = L.get("homeMoneyline"), L.get("awayMoneyline")
        # (implied probabilities, so +100 / -100 is a pick'em, not a favourite); a disagreement is a hold on
        # every spread of the game (1H uses the same sign convention), not proof of either orientation
        if L.get("spread") and hm is not None and am is not None and _implied(hm) != _implied(am):
            sign_checked += 1
            if (L["spread"] < 0) != (_implied(hm) > _implied(am)):
                sign_bad += 1
                for k in ("spread", "spreadHomeOdds", "spreadAwayOdds", "altSpreads",
                          "h1Spread", "h1HomeOdds", "h1AwayOdds"):
                    L.pop(k, None)
                notes.append("SPREAD_SIGN_DISAGREES_ML Spread")
        if set(L) <= {"awayTeam", "homeTeam", "cfbd_game_id", "captured_at"}:
            # nothing two-sided was read: an empty fixture is NO_PRICE, never OK
            report.append((label, "NO_PRICE"))
            report += [(label, n) for n in notes]
            continue
        lines.append(L)
        report.append((label, "FLIPPED_TO_CFBD" if flip else "OK"))
        report += [(label, n) for n in notes]
    if sign_bad >= SIGN_MIN_DISAGREE and sign_bad > 0.5 * sign_checked:
        raise IntakeError(f"SPREAD_SIGN_CONVENTION_MISMATCH {sign_bad}/{sign_checked} games have the Moneyline "
                          "favourite on the plus side of the Spread (expected Spread line = home spread)")
    return lines, report


def _implied(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def fetch_games(season, season_type):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cfb_run_it as R
    key = os.environ.get("CFBD_API_KEY")
    if not key:
        raise IntakeError("CFBD_API_KEY_ABSENT")
    out = []
    for st in (("regular", "postseason") if season_type == "both" else (season_type,)):
        out += R.http_json(f"{R.CFBD}/games?year={season}&seasonType={st}&classification=fbs", key)
    return out


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("csv"); a.add_argument("--capture-date", required=True)
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--season-type", default="postseason", choices=("regular", "postseason", "both"))
    a.add_argument("--cfbd-games", help="CFBD /games JSON file (offline); default: fetch with CFBD_API_KEY")
    a.add_argument("--asof-utc", help="Prediction cutoff with UTC offset. Omit only for legacy intake.")
    a.add_argument("--mainline-only", action="store_true", help="leave alternate lines out (reported OWNER_EXCLUDED_ALT)")
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    raw = open(x.csv, "rb").read()
    try:
        header = next(csv.reader(raw.decode("utf-8-sig").splitlines()), [])
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing or len(set(header)) != len(header):
            raise IntakeError(f"BAD_HEADER missing={missing} duplicate={sorted({c for c in header if header.count(c) > 1})}")
        games = json.load(open(x.cfbd_games)) if x.cfbd_games else fetch_games(x.season, x.season_type)
        rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
        if any(None in row or None in row.values() for row in rows):     # a stray comma moves every later column
            raise IntakeError("BAD_ROW_WIDTH")
        lines, report = convert(rows, games, x.capture_date, x.asof_utc, mainline_only=x.mainline_only)
    except IntakeError as e:
        print(f"INTAKE_REFUSED {e}", file=sys.stderr); return 2
    except ValueError as e:   # AMBIGUOUS_CT_TIME / OBSERVED_UTC_DISAGREES_WITH_CT / bad capture time
        print(f"INTAKE_REFUSED {e}", file=sys.stderr); return 2
    doc = {"captured": f"{x.capture_date} DraftKings capture {os.path.basename(x.csv)}",
           "source_csv_sha256": hashlib.sha256(raw).hexdigest(), "lines": lines}
    if x.mainline_only:
        doc["market_scope"] = "MAINLINE_ONLY"
    if x.asof_utc:
        doc["asof_utc"] = x.asof_utc
    fd = os.open(x.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=1)
    for label, state in report:
        print(f"{state:24s} {label}")
    print(f"intake games: {len(lines)} -> {x.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
