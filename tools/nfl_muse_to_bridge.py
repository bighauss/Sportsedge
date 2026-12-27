"""Muse NFL capture CSV (+ official inactives CSV) -> RUN IT bridge request blocks. PAPER / 0u.

Every captured market maps to a priced family, or is listed as skipped with a reason (never dropped):
  Spread / Alt Spread  -> D2 spread    (capture line and first price = HOME team; checked against the main spread)
  Total / Alt Total    -> D2 total     (over_price = Over)
  Moneyline            -> D2 moneyline (first price = home)
  Team Total / Alt TT  -> D2 team_total (team column = the side)
  team D/ST Anytime TD -> D2 defensive_touchdowns (one-sided, at least one non-offensive TD)
  player markets       -> U1 props     (names mapped to U1 aliases; blank under = one-sided)
Officially inactive players go into the request's inactive_players, which the bridge excludes.

python tools/nfl_muse_to_bridge.py --capture cap.csv --inactives inact.csv --captured-utc 2026-12-13T16:24:00Z \
    --week 14 --hold-teams NO,MIA --request-id nfl-2026-12-13-noon --out-dir DIR
Writes DIR/request_part_N.md (each one comment for issue #583) and prints counts only (no prices).
Outputs hold DK prices: keep them private.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = "sportsedge-run-it-v1"
PART_LIMIT = 50_000
TEAMS = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF",
    "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE",
    "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC",
    "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA",
    "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF",
    "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}
CODE_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
PROPS = {"Passing Yards": "pass yds", "Passing TDs": "pass tds", "Pass Attempts": "pass attempts",
         "Completions": "pass completions", "Receiving Yards": "rec yds", "Receptions": "receptions",
         "Rushing Yards": "rush yds", "Rush + Rec Yards": "rush+rec yds", "Anytime TD": "anytime td",
         "Interceptions": "interceptions", "Rushing Attempts": "rush attempts",
         "Rushing TDs": "rush tds", "Rushing Touchdowns": "rush tds",
         "Receiving TDs": "rec tds", "Receiving Touchdowns": "rec tds",
         "Pass + Rush Yards": "pass+rush yds", "Passing + Rushing Yards": "pass+rush yds"}
G_HDR = ["home", "away", "market", "period", "side", "line", "price_a", "price_b", "selection", "original_market"]
P_HDR = ["player", "team", "market", "line", "price_over", "price_under", "original_market"]


CODES = set(TEAMS.values())
_SPELL = {}     # upper-cased spelling -> code: "BUFFALO BILLS", "BILLS", and the captures' "BUF BILLS"
for _name, _c in TEAMS.items():
    for _t in (_name, _name.split()[-1]):
        _SPELL[_t.upper()] = _c
CITY = {"LA": ("LA", "LAC"), "LAR": ("LA",), "NY": ("NYG", "NYJ"), "WSH": ("WAS",), "JAC": ("JAX",)}


def code(t):
    """Team code for any spelling the captures use: code, full name, nickname, or 'CODE Nickname'.
    A city prefix must agree with the nickname ('BUF Jets' stays unresolved)."""
    t = " ".join((t or "").split()).upper()
    t = CODE_ALIAS.get(t, t)
    if t in CODES:
        return t
    if t in _SPELL:
        return _SPELL[t]
    head, _, nick = t.partition(" ")
    c = _SPELL.get(nick)
    return c if c and c in CITY.get(head, (head,)) else t


def _implied(o):
    try:
        v = float(str(o).replace("\u2212", "-").replace("+", ""))
    except ValueError:
        return None
    return None if abs(v) < 100 else (100 / (v + 100) if v > 0 else -v / (100 - v))


def _first_side_p(r):
    a, b = _implied(r.get("over_price")), _implied(r.get("under_price"))
    return None if a is None or b is None else a / (a + b)


def _line(r):
    try:
        return float(r.get("line") or "")
    except ValueError:
        return None


def swapped_quotes(cap_rows):
    """{row index: hold reason} for quotes whose two sides contradict the rest of the board.

    Transcription can swap the two prices of a row. Two checks need no outside data:
      * a main spread of 2.5+ and its moneyline name different favourites: which one is wrong is
        unknown, so both are held (same period);
      * an alternate ladder (3+ rungs) whose Over gets likelier as the line rises, or whose spread
        side gets less likely with more points: the whole ladder is held."""
    main, ladders, out = {}, {}, {}
    for i, r in enumerate(cap_rows):
        mk, g = r["market"].strip(), game_teams(r["game"])
        half = mk.startswith("1H ")
        base = mk[3:] if half else mk
        if base in ("Spread", "Moneyline", "ML"):
            main.setdefault((g, half), {}).setdefault("Spread" if base == "Spread" else "ML", []).append(i)
        elif base in ("Alt Spread", "Alt Total", "Alt Team Total"):
            ladders.setdefault((g, half, base, code(r.get("team"))), []).append(i)
    for m in main.values():
        for i in m.get("Spread", []):
            x = _line(cap_rows[i])
            for j in m.get("ML", []):
                p = _first_side_p(cap_rows[j])
                if x is not None and p is not None and abs(x) >= 2.5 and p != 0.5 and (p > 0.5) != (x < 0):
                    out[i] = out[j] = "SPREAD_MONEYLINE_CONFLICT"
    for (_, _, base, _), idx in ladders.items():
        pts = [(x, p) for x, p in ((_line(cap_rows[i]), _first_side_p(cap_rows[i])) for i in idx)
               if x is not None and p is not None]
        if len({x for x, _ in pts}) < 3:
            continue
        mx, mp = sum(x for x, _ in pts) / len(pts), sum(p for _, p in pts) / len(pts)
        cov = sum((x - mx) * (p - mp) for x, p in pts)
        if cov * (1 if base == "Alt Spread" else -1) < 0:
            out.update(dict.fromkeys(idx, "LADDER_SIDES_REVERSED"))
    return out


def game_teams(game):
    away, _, home = (game or "").partition("@")
    return code(home), code(away)


def _clean(r):
    """Cells as stripped text (a short CSV row reads as None) with a typographic minus made a real one."""
    return {k: re.sub("[\u2212\u2013]", "-", v or "").strip() if k in ("line", "over_price", "under_price")
            else v or "" for k, v in r.items() if k is not None}


CT = ZoneInfo("America/Chicago")
MAX_SPREAD = timedelta(minutes=30)     # how much older than --captured-utc the oldest row may be


def _row_time(r, captured):
    """A row's own observation instant, or None. CT text carries no date: a clock well ahead of the capture
    is the previous evening's."""
    if (r.get("observed_utc") or "").strip():
        return datetime.strptime(r["observed_utc"].strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    text = re.sub(r"\s*CT$", "", (r.get("capture_time_ct") or "").strip())
    for fmt in ("%I:%M %p", "%H:%M"):
        try:
            t = datetime.strptime(text, fmt).time()
        except ValueError:
            continue
        at = datetime.combine(captured.astimezone(CT).date(), t, CT)
        return at - timedelta(days=1) if at > captured + timedelta(hours=3) else at
    return None


def check_clock(cap_rows, captured_utc):
    """The bridge's 6-hour freshness gate reads --captured-utc only, so it must not be newer than the rows."""
    captured = datetime.strptime(captured_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    times = [t for t in (_row_time(r, captured) for r in cap_rows) if t is not None]
    if times and captured - min(times) > MAX_SPREAD:
        raise ValueError("CAPTURED_UTC_LATER_THAN_OLDEST_ROW " +
                         min(times).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def hold_list(text):
    """Canonical hold list. An unknown name is refused: a hold that matches no team withholds nothing."""
    out = [code(t) for t in (text or "").split(",") if t.strip()]
    for c in out:
        if c not in CODES:
            raise ValueError(f"HOLD_TEAM_UNKNOWN {c}")
    return ",".join(out)


def convert(cap_rows, inactive_rows):
    cap_rows = [_clean(r) for r in cap_rows]
    games, props, skipped = [], [], {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    main_spread = {}
    for r in cap_rows:
        if r["market"] == "Spread":
            main_spread[game_teams(r["game"])] = r
    held = swapped_quotes(cap_rows)
    for i, r in enumerate(cap_rows):
        mk = r["market"].strip()
        home, away = game_teams(r["game"])
        if not home or not away:
            skip("NO_GAME"); continue
        if home not in CODES or away not in CODES:
            skip("TEAM_UNKNOWN"); continue
        if i in held:
            skip(held[i]); continue
        if mk == "1H Moneyline":        # the captures' label for the 1H ML market
            mk = "1H ML"
        o, u, line = r.get("over_price", "").strip(), r.get("under_price", "").strip(), r.get("line", "").strip()
        if mk in ("Spread", "Alt Spread"):
            ms = main_spread.get((home, away))
            # orientation check: the main spread's first price must be the home side (home line = capture line)
            if ms is None:
                skip("SPREAD_NO_MAIN_LINE"); continue
            games.append([home, away, "spread", "FG", "home", line.lstrip("+"), o, u, "", mk])
        elif mk in ("Total", "Alt Total"):
            games.append([home, away, "total", "FG", "home", line, o, u, "", mk])
        elif mk == "Moneyline":
            games.append([home, away, "moneyline", "FG", "home", "", o, u, "", mk])
        elif mk in ("1H Spread", "1H Total", "1H ML"):
            # Muse uses the same home-first / over-first quote orientation as
            # the full-game equivalents. Never substitute a full-game period.
            kind = {"1H Spread": "spread", "1H Total": "total", "1H ML": "moneyline"}[mk]
            games.append([home, away, kind, "1H", "home",
                          "" if kind == "moneyline" else line.lstrip("+"), o, u, "", mk])
        elif mk in ("Team Total", "Alt Team Total"):
            t = code(r.get("team"))
            if t not in (home, away):
                skip("TEAM_TOTAL_TEAM"); continue
            games.append([home, away, "team_total", "FG", "home" if t == home else "away", line, o, u, "", mk])
        elif mk == "Anytime TD" and (r.get("player") or "").strip().endswith(" D/ST"):
            # D2 counts non-offensive TDs for the scoring team, not player TDs.
            t = code(r["player"].strip().removesuffix(" D/ST"))
            declared = code(r.get("team"))
            if t not in (home, away) or (declared and declared != t):
                skip("DST_IDENTITY"); continue
            # Anytime is the binary 1+ event; do not reinterpret other rungs
            # or silently discard a complementary quote the renderer cannot show.
            if line not in ("", "0.5", "1", "1.0") or not o or u:
                skip("DST_QUOTE"); continue
            games.append([home, away, "defensive_touchdowns", "FG",
                          "home" if t == home else "away", "0.5", o, "", "over", mk])
        elif mk in ("2+ TDs", "2+ Touchdowns"):
            t = code(r.get("team"))
            player = (r.get("player") or "").strip()
            if not player or player.endswith(" D/ST") or t not in (home, away):
                skip("TD2_IDENTITY"); continue
            # Binary 2+ scorer quote: equivalent capture thresholds are 2 or
            # over 1.5. Normalize to integer rung for the one-sided renderer.
            if line not in ("", "1.5", "2", "2.0") or not o or u:
                skip("TD2_QUOTE"); continue
            props.append([player, t, "2+ tds", "2", o, "", mk])
        elif mk in PROPS:
            t = code(r.get("team"))
            if not r.get("player", "").strip() or t not in (home, away):
                skip("PROP_IDENTITY"); continue
            if mk == "Anytime TD":
                # Anytime is the 1+ event whichever way the capture writes its line.
                if line not in ("", "0.5", "1", "1.0", "1+"):
                    skip("ANYTIME_TD_LINE"); continue
                line = "0.5"
            elif o and not u and re.fullmatch(r"\d+(\.0)?\+?", line):
                # A yes-only whole number is a DK "5+" milestone, not over 5: never priced as the wrong bet.
                skip("ONE_SIDED_WHOLE_LINE"); continue
            props.append([r["player"].strip(), t, PROPS[mk], line, o, u, mk])
        else:
            skip("UNSUPPORTED_MARKET:" + mk)
    inactive = set()
    for r in inactive_rows:
        if (r.get("player") or "").strip():
            if code(r.get("team")) not in CODES:   # dropping him would leave an inactive player's props priced
                raise ValueError(f"INACTIVE_TEAM_UNKNOWN {r['player'].strip()} {r.get('team')}")
            inactive.add(f"{r['player'].strip()}|{code(r['team'])}")
    inactive = sorted(inactive)
    return games, props, inactive, skipped


def _csv(hdr, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(hdr)
    w.writerows(rows)
    return buf.getvalue()


def requests(games, props, inactive, *, request_id, captured_utc, week, hold_teams, limit=PART_LIMIT):
    """Split into bridge parts. Part 1 carries games (required), inactives and hold list."""
    chunks, cur, size = [], {"games": [], "props": []}, 0
    for kind, rows in (("games", games), ("props", props)):
        for row in rows:
            n = len(",".join(row)) + 1
            if size + n > limit and (cur["games"] or cur["props"]):
                chunks.append(cur)
                cur, size = {"games": [], "props": []}, 0
            cur[kind].append(row)
            size += n
    chunks.append(cur)
    out = []
    for i, c in enumerate(chunks, 1):
        req = {"schema": SCHEMA, "request_id": request_id, "sport": "NFL", "capture_source": "muse",
               "captured_utc": captured_utc, "week": week, "hold_teams": hold_teams,
               "part": i, "parts": len(chunks)}
        if c["games"] or i == 1:
            req["games_csv"] = _csv(G_HDR, c["games"])
        if c["props"]:
            req["props_csv"] = _csv(P_HDR, c["props"])
        if i == 1 and inactive:
            req["inactive_players"] = inactive
        out.append(req)
    return out


def comment(req):
    return f"RUN IT NFL\n```sportsedge-run-it\n{json.dumps(req)}\n```\n"


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--capture", required=True)
    a.add_argument("--inactives")
    a.add_argument("--captured-utc", required=True)
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--hold-teams", default="")
    a.add_argument("--request-id", required=True)
    a.add_argument("--out-dir", required=True)
    x = a.parse_args(argv)
    cap = list(csv.DictReader(open(x.capture, encoding="utf-8-sig")))
    ina = list(csv.DictReader(open(x.inactives, encoding="utf-8-sig"))) if x.inactives else []
    try:
        check_clock(cap, x.captured_utc)
        hold = hold_list(x.hold_teams)
        games, props, inactive, skipped = convert(cap, ina)
    except ValueError as e:
        return f"REFUSED: {e}"
    reqs = requests(games, props, inactive, request_id=x.request_id, captured_utc=x.captured_utc,
                    week=x.week, hold_teams=hold)
    out = Path(x.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for r in reqs:
        fd = os.open(out / f"request_part_{r['part']}.md", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(comment(r))
    print(json.dumps({"capture_rows": len(cap), "game_rows": len(games), "prop_rows": len(props),
                      "inactive_players": len(inactive), "skipped": skipped, "parts": len(reqs)}))


if __name__ == "__main__":
    sys.exit(main())
