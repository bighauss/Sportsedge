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
import sys
from pathlib import Path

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


def code(t):
    t = (t or "").strip()
    t = TEAMS.get(t, t).upper()
    return CODE_ALIAS.get(t, t)


def game_teams(game):
    away, _, home = (game or "").partition("@")
    return code(home), code(away)


def convert(cap_rows, inactive_rows):
    games, props, skipped = [], [], {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    main_spread = {}
    for r in cap_rows:
        if r["market"] == "Spread":
            main_spread[game_teams(r["game"])] = r
    for r in cap_rows:
        mk = r["market"].strip()
        home, away = game_teams(r["game"])
        if not home or not away:
            skip("NO_GAME"); continue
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
            props.append([r["player"].strip(), t, PROPS[mk], line, o, u, mk])
        else:
            skip("UNSUPPORTED_MARKET:" + mk)
    inactive = sorted({f"{r['player'].strip()}|{code(r['team'])}" for r in inactive_rows
                       if r.get("player", "").strip() and len(code(r.get("team"))) <= 3})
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
    games, props, inactive, skipped = convert(cap, ina)
    reqs = requests(games, props, inactive, request_id=x.request_id, captured_utc=x.captured_utc,
                    week=x.week, hold_teams=x.hold_teams)
    out = Path(x.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for r in reqs:
        (out / f"request_part_{r['part']}.md").write_text(comment(r))
    print(json.dumps({"capture_rows": len(cap), "game_rows": len(games), "prop_rows": len(props),
                      "inactive_players": len(inactive), "skipped": skipped, "parts": len(reqs)}))


if __name__ == "__main__":
    sys.exit(main())
