"""EndzoneAPI DraftKings player props -> card input rows (owner ruling 2026-12-26: a real price input).

The owner's own capture (screenshots or Muse) wins wherever both have the same player and market;
EndzoneAPI fills the gaps. Every row keeps `source` and `captured_at`. Rows are refused unless they are
DraftKings, two-sided, finite, and captured strictly before the game's scheduled start (point-in-time).

  python tools/private_api/endzone_dk_rows.py --endzone PROPS.json [--endzone ...] [--capture ROWS.json]
      --asof-utc 2026-12-26T20:30:00Z --out rows.json [--compare-out diff.json]
      [--endzone-odds ODDS.json ... --board-out board.json [--capture-board CAPTURE_BOARD.json]]

PROPS.json: the opened body of a get_player_props call ({"data": {"props": [...]}}).
ROWS.json: card rows already built from the owner's capture ({rows:[...]} or a list).
The output feeds research/experimental_card/card.py --props unchanged. PAPER/0u.
"""
import argparse, json, math, sys
from datetime import datetime
from pathlib import Path

MARKET = {"player_reception_yds": "reception_yds", "player_receptions": "receptions",
          "player_rush_yds": "rush_yds", "player_rush_attempts": "rush_attempts",
          "player_pass_yds": "pass_yds", "player_pass_tds": "pass_tds",
          "player_pass_completions": "pass_completions", "player_pass_attempts": "pass_attempts",
          "player_pass_interceptions": "pass_interceptions", "player_anytime_td": "anytime_td"}


def _t(s):
    d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("timestamp without timezone")
    return d


def _price(x):
    a = float(x)
    if not math.isfinite(a) or -100 < a < 100:
        raise ValueError("bad price")
    return int(a) if a == int(a) else a


def endzone_rows(props, asof_utc):
    """Returns (rows, refused). asof_utc: run time; a row must be captured at or before it and before start."""
    asof = _t(asof_utc)
    rows, refused = [], []
    for p in props:
        who = p.get("player_name")
        try:
            if p.get("bookmaker") != "draftkings":
                raise ValueError("not DraftKings")
            mk = MARKET.get(p.get("market"))
            if mk is None:
                raise ValueError("market not mapped")
            cap, start = _t(p["captured_at"]), _t(p["scheduled_start"])
            if not cap < start:
                raise ValueError("captured at or after scheduled start")
            if cap > asof:
                raise ValueError("captured after the run's as-of time")
            line = float(p["line"])
            if not math.isfinite(line):
                raise ValueError("bad line")
            o, u = _price(p["over_odds"]), _price(p["under_odds"])
        except (KeyError, TypeError, ValueError) as e:
            refused.append({"player": who, "market": p.get("market"), "reason": str(e)}); continue
        rows.append({"player": who, "gsis_id": p.get("gsis_id"), "game_id": p.get("game_id"), "market": mk,
                     "line": line, "over": o, "under": u, "source": "endzoneapi_draftkings",
                     "captured_at": p["captured_at"], "scheduled_start": p["scheduled_start"]})
    # one row per player and market: the latest capture before start
    best = {}
    for r in rows:
        k = (r["player"], r["market"])
        if k not in best or _t(r["captured_at"]) > _t(best[k]["captured_at"]):
            best[k] = r
    return sorted(best.values(), key=lambda r: (r["market"], r["player"])), refused


def merge(capture, endzone):
    """Owner capture first; EndzoneAPI fills (player, market) pairs the capture lacks."""
    have = {(r.get("player"), r.get("market")) for r in capture}
    out = [dict(r, source=r.get("source", "owner_capture")) for r in capture]
    out += [r for r in endzone if (r["player"], r["market"]) not in have]
    return out


def compare(capture, endzone):
    """Line and price differences where both sources have the same player and market."""
    ez = {(r["player"], r["market"]): r for r in endzone}
    diffs, matched = [], 0
    for r in capture:
        e = ez.get((r.get("player"), r.get("market")))
        if not e:
            continue
        matched += 1
        d = {k: (r.get(k), e[k]) for k in ("line", "over", "under") if r.get(k) is not None and
             float(r.get(k)) != float(e[k])}
        if d:
            diffs.append({"player": r.get("player"), "market": r.get("market"), "capture_vs_endzone": d,
                          "endzone_captured_at": e["captured_at"]})
    return {"matched": matched, "differ": len(diffs), "diffs": diffs}


def endzone_game_rows(odds_payloads, asof_utc):
    """get_odds bodies -> NFL runner board game rows (book DK; spread is the home line). Returns (rows, refused).
    Full-game spread/total/moneyline only: EndzoneAPI serves no 1H lines, so the runner leaves 1H as NO_PRICE."""
    asof = _t(asof_utc)
    rows, refused = [], []
    for d in odds_payloads:
        g = d.get("data", d)
        key = f"{g.get('away_team')}@{g.get('home_team')}"
        dk = [b for b in g.get("books", []) if b.get("bookmaker") == "draftkings"]
        snap = (dk[0].get("latest") or dk[0].get("closing")) if dk else None
        try:
            if not snap:
                raise ValueError("no DraftKings snapshot")
            cap, start = _t(snap["captured_at"]), _t(g["kickoff"])
            if not cap < start:
                raise ValueError("captured at or after kickoff")
            if cap > asof:
                raise ValueError("captured after the run's as-of time")
            if float(snap["spread_home"]) != -float(snap["spread_away"]):
                raise ValueError("spread sides disagree")
            row = {"book": "DK", "away": g["away_team"], "home": g["home_team"],
                   "spread": float(snap["spread_home"]), "sp_a": _price(snap["spread_away_odds"]),
                   "sp_h": _price(snap["spread_home_odds"]), "total": float(snap["total"]),
                   "o": _price(snap["total_over_odds"]), "u": _price(snap["total_under_odds"]),
                   "ml_a": _price(snap["ml_away"]), "ml_h": _price(snap["ml_home"]),
                   "source": "endzoneapi_draftkings", "captured_at": snap["captured_at"], "kickoff": g["kickoff"],
                   "game_id": g.get("game_id")}
            if not all(math.isfinite(row[k]) for k in ("spread", "total")):
                raise ValueError("bad line")
        except (KeyError, TypeError, ValueError) as e:
            refused.append({"game": key, "reason": str(e)}); continue
        rows.append(row)
    return rows, refused


def merge_games(capture, endzone):
    """Owner capture first; EndzoneAPI fills games (away, home) the capture lacks."""
    have = {(g.get("away"), g.get("home")) for g in capture}
    return [dict(g, source=g.get("source", "owner_capture")) for g in capture] + \
        [g for g in endzone if (g["away"], g["home"]) not in have]


def _load_rows(path):
    d = json.loads(Path(path).read_text())
    return d["rows"] if isinstance(d, dict) else d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--endzone", action="append", default=[], help="get_player_props body (repeatable)")
    ap.add_argument("--endzone-odds", action="append", default=[], help="get_odds body (repeatable)")
    ap.add_argument("--capture-board", help="owner capture board JSON {games:[...], props:[...]} for the NFL runner")
    ap.add_argument("--board-out", help="write an NFL runner board {games, props} (DK game rows + DK props)")
    ap.add_argument("--capture")
    ap.add_argument("--asof-utc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare-out")
    a = ap.parse_args(argv)
    props = []
    for f in a.endzone:
        d = json.loads(Path(f).read_text())
        props += (d.get("data", d)).get("props", [])
    ez, refused = endzone_rows(props, a.asof_utc)
    cap = _load_rows(a.capture) if a.capture else []
    rows = merge(cap, ez)
    Path(a.out).write_text(json.dumps({"rows": rows, "refused": refused, "asof_utc": a.asof_utc}, indent=1) + "\n")
    summary = {"rows": len(rows), "from_capture": len(cap), "from_endzone": len(rows) - len(cap), "refused": len(refused)}
    if a.compare_out:
        c = compare(cap, ez)
        Path(a.compare_out).write_text(json.dumps(c, indent=1) + "\n")
        summary.update(matched=c["matched"], differ=c["differ"])
    if a.board_out:
        gm, grefused = endzone_game_rows([json.loads(Path(f).read_text()) for f in a.endzone_odds], a.asof_utc)
        cb = json.loads(Path(a.capture_board).read_text()) if a.capture_board else {}
        board = dict(cb, games=merge_games(cb.get("games", []), gm), endzone_refused_games=grefused)
        Path(a.board_out).write_text(json.dumps(board, indent=1) + "\n")
        summary.update(games=len(board["games"]), games_refused=len(grefused))
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
