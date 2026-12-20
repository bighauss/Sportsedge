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
  * two different quotes for one market/team -> CONFLICTING_DUPLICATE (exit 2);
  * a row captured at or after CFBD kickoff -> the game is left out (CAPTURED_AFTER_KICKOFF).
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
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
IN_SCOPE = {"Spread", "Moneyline", "Total", "Team Total", "1H Spread", "1H Total"}
ALT_SCOPE = {"Alt Spread", "Alt Total"}
# DK display names that differ from CFBD school names (exact, extend only with evidence)
DK_TO_CFBD = {"Miami FL": "Miami", "Miami OH": "Miami (OH)", "Appalachian State": "App State"}


class IntakeError(Exception):
    pass


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def odds(s):
    s = (s or "").strip().replace("−", "-")
    if not s:
        return None
    if not re.fullmatch(r"[+-]?\d+", s):
        raise IntakeError("BAD_PRICE:" + s)
    return int(s)


def _alt_line(s):
    s = (s or "").strip().replace("\u2212", "-")
    try:
        x = float(s)
    except ValueError:
        raise IntakeError("BAD_ALT_LINE:" + s) from None
    if x != x or x in (float("inf"), float("-inf")) or x * 2 != int(x * 2):
        raise IntakeError("BAD_ALT_LINE:" + s)
    return x


def capture_utc(date, hhmm_ct):
    t = dt.datetime.strptime(hhmm_ct.strip(), "%I:%M %p").time()
    return dt.datetime.combine(dt.date.fromisoformat(date), t, CT).astimezone(dt.timezone.utc)


def convert(rows, games, capture_date, *, source_csv_sha256=None):
    """-> (intake lines, report [(game label, state)])."""
    pairs = {(norm(g["awayTeam"]), norm(g["homeTeam"])): g for g in games}
    by_game = {}
    for i, r in enumerate(rows, 1):
        by_game.setdefault(r["game"], []).append((i, r))
    lines, report = [], []
    for label, rs in by_game.items():
        parts = [p.strip() for p in label.split(" @ ")]
        if len(parts) != 2:
            report.append((label, "BAD_GAME_LABEL")); continue
        a, h = (DK_TO_CFBD.get(p, p) for p in parts)
        g, flip = pairs.get((norm(a), norm(h))), False
        if g is None and (norm(h), norm(a)) in pairs:
            g, flip = pairs[(norm(h), norm(a))], True
        if g is None:
            report.append((label, "NO_CFBD_GAME")); continue
        ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        q, observations = {}, {}
        for i, r in rs:
            if r["market"] not in IN_SCOPE and r["market"] not in ALT_SCOPE:
                continue
            captured = capture_utc(capture_date, r["capture_time_ct"])
            if captured >= ko:
                q = None; break
            team = DK_TO_CFBD.get(r["team"].strip(), r["team"].strip())
            v = (r["line"].strip(), odds(r["over_price"]), odds(r["under_price"]))
            # a ladder has many lines per market: key each rung by its line
            if r["market"] in ALT_SCOPE:
                k = (r["market"], _alt_line(r["line"])); v = (k[1],) + v[1:]
            else:
                k = (r["market"], norm(team))
            if k in q and q[k] != v:
                raise IntakeError(f"CONFLICTING_DUPLICATE {label} {r['market']} {team}")
            q[k] = v
            # CSV data-record ordinal (header excluded), not physical line number.
            # The parsed-row digest is distinct from the source file's byte hash.
            observations.setdefault(k, []).append({
                "source_row_index": i,
                "parsed_row_sha256": hashlib.sha256(json.dumps(
                    r, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                "source_clock_ct": r["capture_time_ct"],
                "captured_utc": captured.isoformat(),
            })
        if q is None:
            report.append((label, "CAPTURED_AFTER_KICKOFF")); continue
        L = {"awayTeam": g["awayTeam"], "homeTeam": g["homeTeam"], "cfbd_game_id": g["id"]}

        def two(market, keys, sign_line):
            v = q.get((market, ""))
            if not v or v[1] is None or v[2] is None:
                return
            line, home_p, away_p = float(v[0]) if v[0] else None, v[1], v[2]
            if flip:
                home_p, away_p = away_p, home_p
                if sign_line and line is not None:
                    line = -line
            vals = ([line] if keys[0] else []) + [home_p, away_p]
            L.update({k: x for k, x in zip([k for k in keys if k], vals)})

        two("Spread", ("spread", "spreadHomeOdds", "spreadAwayOdds"), True)
        two("1H Spread", ("h1Spread", "h1HomeOdds", "h1AwayOdds"), True)
        two("Moneyline", (None, "homeMoneyline", "awayMoneyline"), False)
        for market, keys in (("Total", ("overUnder", "overOdds", "underOdds")),
                             ("1H Total", ("h1Total", "h1Over", "h1Under"))):
            v = q.get((market, ""))
            if v and v[0] and v[1] is not None and v[2] is not None:
                L.update(dict(zip(keys, (float(v[0]), v[1], v[2]))))
        for side, team in (("home", g["homeTeam"]), ("away", g["awayTeam"])):
            v = q.get(("Team Total", norm(team)))
            if v and v[0] and v[1] is not None and v[2] is not None:
                L.update({f"{side}TT": float(v[0]), f"{side}TTOver": v[1], f"{side}TTUnder": v[2]})
        for market, key, main_market, main_keys, sign_line in (
                ("Alt Spread", "altSpreads", "Spread", ("spread", "spreadHomeOdds", "spreadAwayOdds"), True),
                ("Alt Total", "altTotals", "Total", ("overUnder", "overOdds", "underOdds"), False)):
            ladder, rung_lineage = [], []
            for (mk, ln), v in q.items():
                if mk != market or v[1] is None or v[2] is None:
                    continue
                a, b = v[1], v[2]
                if flip and sign_line:
                    ln, a, b = -ln, b, a
                ladder.append([ln, a, b])
                rung_lineage.append({"normalized_quote": [ln, a, b],
                                     "observations": observations[(mk, v[0])]})
            if ladder:
                L[key] = sorted(ladder)
                lineage = L.setdefault("altQuoteLineage", {
                    "source_csv_sha256": source_csv_sha256,
                    "orientation_flipped": flip,
                })
                anchor = [L.get(k) for k in main_keys]
                lineage[key] = {
                    "main": ({"normalized_quote": anchor,
                              "observations": observations[(main_market, "")]}
                             if all(v is not None for v in anchor) else None),
                    "rungs": sorted(rung_lineage, key=lambda x: x["normalized_quote"]),
                }
        lines.append(L)
        report.append((label, "FLIPPED_TO_CFBD" if flip else "OK"))
    return lines, report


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
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    raw = open(x.csv, "rb").read()
    try:
        games = json.load(open(x.cfbd_games)) if x.cfbd_games else fetch_games(x.season, x.season_type)
        lines, report = convert(list(csv.DictReader(raw.decode("utf-8-sig").splitlines())), games, x.capture_date,
                                source_csv_sha256=hashlib.sha256(raw).hexdigest())
    except IntakeError as e:
        print(f"INTAKE_REFUSED {e}", file=sys.stderr); return 2
    doc = {"captured": f"{x.capture_date} DraftKings capture {os.path.basename(x.csv)}",
           "source_csv_sha256": hashlib.sha256(raw).hexdigest(), "lines": lines}
    fd = os.open(x.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=1)
    for label, state in report:
        print(f"{state:24s} {label}")
    print(f"intake games: {len(lines)} -> {x.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
