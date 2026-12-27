"""EndzoneAPI DraftKings player props -> card input rows (owner ruling 2026-12-26: a real price input).

The owner's own capture (screenshots or Muse) wins wherever both have the same player and market;
EndzoneAPI fills the gaps. Every row keeps `source` and `captured_at`. Rows are refused unless they are
DraftKings, two-sided, finite, and captured strictly before the game's scheduled start (point-in-time).
Every two-sided pair (prop over/under, game spread/total/moneyline, owner board games too) must also pass
pair_sanity: |price| <= MAX_ABS_PRICE and overround within OVERROUND_RANGE (the CFB/CBB runner rule), so
a +150/+150 pair or a +50000 typo is refused. A board matchup listed both ways (A@B and B@A) is refused.

  python tools/private_api/endzone_dk_rows.py --endzone PROPS.json [--endzone ...] [--capture ROWS.json]
      --asof-utc 2026-12-26T20:30:00Z --out rows.json [--compare-out diff.json]
      [--endzone-odds ODDS.json ... --board-out board.json [--capture-board CAPTURE_BOARD.json]]

PROPS.json: the opened body of a get_player_props call ({"data": {"props": [...]}}).
ROWS.json: card rows already built from the owner's capture ({rows:[...]} or a list).
The output feeds research/experimental_card/card.py --props unchanged. PAPER/0u.
"""
import argparse, json, math, os, re, sys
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
    if isinstance(x, bool) or (isinstance(x, str) and not re.fullmatch(r"\s*[+-]?\d+\s*", x)):
        raise ValueError("bad price")   # "1.1e2", "110.0", "0x6e": an American price is written as an integer
    a = float(x)
    if not math.isfinite(a) or not a.is_integer() or -100 < a < 100:
        raise ValueError("bad price")
    return int(a)


# Same admission rule as models/cfb/cfb_run_it.quote_sanity / models/cbb/cbb_run_it.main_quote_sanity.
MAX_ABS_PRICE = 5000
OVERROUND_RANGE = (-0.005, 0.25)


def _imp(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def pair_sanity(a, b):
    """Raise ValueError when a two-sided pair of valid American prices cannot be a real quote."""
    if abs(a) > MAX_ABS_PRICE or abs(b) > MAX_ABS_PRICE:
        raise ValueError("IMPLAUSIBLE_PRICE_MAGNITUDE")
    over = _imp(a) + _imp(b) - 1
    if not OVERROUND_RANGE[0] <= over <= OVERROUND_RANGE[1]:
        raise ValueError(f"NOVIG_SUM_OUT_OF_RANGE: overround {over:.3f}")


# Owner rule: NO ALTS EVER. An alternate line that loses its marker would be read as the main line.
ALT_RE = re.compile(r"(?<![a-z])alt(?:ernate|\.)?(?=[^a-z]|$|spread|total|line|tt|ml)", re.I)   # as every_market
ALT_TEXT_KEYS = ("market", "market_type", "market_name", "type", "line_type", "spread_type", "name", "label")
ALT_FLAG_KEYS = ("alt", "is_alt", "alternate", "is_alternate", "alternate_line", "is_alternate_line")


def refuse_alt(*objs):
    for o in objs:
        if not isinstance(o, dict):
            continue
        if any(isinstance(o.get(k), str) and ALT_RE.search(o[k]) for k in ALT_TEXT_KEYS) or \
                any(o.get(k) not in (None, False, 0, "", "false", "False") for k in ALT_FLAG_KEYS):
            raise ValueError("NO ALTS: alternate line marker (owner rule, alternate lines are never admitted)")


def spread_sign_check(spread, ml_home, ml_away):
    """The favourite lays the points (home spread is the home line); implied probabilities, so +100/-100 is even."""
    ph, pa = _imp(ml_home), _imp(ml_away)
    if spread != 0 and ph != pa and (spread < 0) != (ph > pa):
        raise ValueError("SPREAD_SIGN_DISAGREES_ML: spread favourite is the moneyline underdog")


def _team(t):
    return t.strip().casefold() if isinstance(t, str) else t


def _line(x):
    value = float(x)
    if isinstance(x, bool) or not math.isfinite(value) or not (value * 2).is_integer():
        raise ValueError("line must be on the half-point grid")
    return value


TIME_FIELDS = ("captured_at", "scheduled_start", "kickoff")


def _semantic(r):
    """Row with its time fields as instants, so equal times written with different offsets compare equal."""
    return {k: (_t(v) if k in TIME_FIELDS and v else v) for k, v in r.items()}


def _latest(rows, identity, refused):
    groups = {}
    for row in rows:
        groups.setdefault(identity(row), []).append(row)
    result = []
    for key, group in groups.items():
        newest = max(_t(r["captured_at"]) for r in group)
        candidates = [r for r in group if _t(r["captured_at"]) == newest]
        if any(_semantic(r) != _semantic(candidates[0]) for r in candidates[1:]):
            refused.append({"identity": key, "reason": "conflicting latest quotes",
                            "count": len(candidates)})
            continue
        result.append(candidates[0])
    return result


def endzone_rows(props, asof_utc):
    """Returns (rows, refused). asof_utc: run time; a row must be captured at or before it and before start."""
    asof = _t(asof_utc)
    rows, refused = [], []
    for p in props:
        who = p.get("player_name") if isinstance(p, dict) else None
        try:
            if not isinstance(p, dict):
                raise ValueError("prop is not an object")
            gid = p.get("game_id")
            if p.get("gsis_id") is not None and not isinstance(p.get("gsis_id"), str):
                raise ValueError("bad player id")
            if not isinstance(who, str) or not who.strip() or not isinstance(gid, str) or not gid.strip():
                raise ValueError("missing identity")
            if p.get("bookmaker") != "draftkings":
                raise ValueError("not DraftKings")
            if p.get("is_pregame") is False:
                raise ValueError("provider marks the quote not pregame")
            mk = MARKET.get(p.get("market"))
            if mk is None:
                raise ValueError("market not mapped")
            cap, start = _t(p["captured_at"]), _t(p["scheduled_start"])
            if asof >= start or not cap < start:
                raise ValueError("captured at or after scheduled start")
            if cap > asof:
                raise ValueError("captured after the run's as-of time")
            line = _line(p["line"])
            if not math.isfinite(line) or line <= 0:   # every mapped prop is an over/under on a count or yardage
                raise ValueError("bad line")
            o, u = _price(p["over_odds"]), _price(p["under_odds"])
            pair_sanity(o, u)
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            refused.append({"player": who, "market": p.get("market") if isinstance(p, dict) else None,
                            "reason": str(e)}); continue
        rows.append({"player": who, "gsis_id": p.get("gsis_id"), "game_id": p.get("game_id"), "market": mk,
                     "line": line, "over": o, "under": u, "source": "endzoneapi_draftkings",
                     "captured_at": p["captured_at"], "scheduled_start": p["scheduled_start"]})
    # one game id must carry one scheduled start in every prop and vintage (equal instants in any offset agree)
    starts = {}
    for r in rows:
        starts.setdefault(r["game_id"], set()).add(_t(r["scheduled_start"]))
    bad_games = {g for g, v in starts.items() if len(v) > 1}
    refused += [{"player": r["player"], "market": r["market"], "reason": "conflicting scheduled start for the game"}
                for r in rows if r["game_id"] in bad_games]
    rows = [r for r in rows if r["game_id"] not in bad_games]
    # a provider player id must name one player, and one name must not cover two ids, across the whole game
    by_name, by_id = {}, {}
    for r in rows:
        k = (r["game_id"],)
        if r.get("gsis_id"):
            by_name.setdefault(k + (r["player"].strip().casefold(),), set()).add(r["gsis_id"])
            by_id.setdefault(k + (r["gsis_id"],), set()).add(r["player"].strip().casefold())
    bad = {k for k, v in by_name.items() if len(v) > 1}
    bad_ids = {k for k, v in by_id.items() if len(v) > 1}
    held = [r for r in rows if (r["game_id"], r["player"].strip().casefold()) in bad
            or (r["game_id"], r.get("gsis_id")) in bad_ids]
    refused += [{"player": r["player"], "market": r["market"], "reason": "ambiguous player identity (name vs id)"}
                for r in held]
    rows = [r for r in rows if r not in held]
    # one row per player and market: the latest capture before start
    selected = _latest(rows, lambda r: (r["game_id"], r["player"].strip().casefold(),
                                         r["market"]), refused)
    return sorted(selected, key=lambda r: (r["market"], r["player"], str(r["game_id"]))), refused


def same_offer(a, b):
    return (a["player"].strip().casefold() == b["player"].strip().casefold()
            and a["market"] == b["market"]
            and (not a.get("game_id") or a["game_id"] == b.get("game_id")))


def merge(capture, endzone):
    out = [dict(r, source=r.get("source", "owner_capture")) for r in capture]
    for r in capture:
        matches = [b for b in endzone if same_offer(r, b)]
        for b in matches:
            if r.get("gsis_id") and b.get("gsis_id") and r["gsis_id"] != b["gsis_id"]:
                raise ValueError("conflicting player IDs")
            if r.get("scheduled_start") and _t(r["scheduled_start"]) != _t(b["scheduled_start"]):
                raise ValueError("conflicting prop event clocks")
        if len(matches) > 1:
            raise ValueError("ambiguous owner prop requires game_id")
    return out + [b for b in endzone if not any(same_offer(r, b) for r in capture)]


def compare(capture, endzone):
    matched, diffs = 0, []
    for r in capture:
        e = next((b for b in endzone if same_offer(r, b)), None)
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
        key = "?"
        try:   # payload shape is checked per event, so one malformed event cannot abort the batch
            if not isinstance(d, dict):
                raise ValueError("payload is not an object")
            g = d.get("data", d)
            if not isinstance(g, dict):
                raise ValueError("event is not an object")
            key = f"{g.get('away_team')}@{g.get('home_team')}"
            books = g.get("books")
            if not isinstance(books, list) or not all(isinstance(x, dict) for x in books):
                raise ValueError("books is not a list of objects")
            dk = [x for x in books if x.get("bookmaker") == "draftkings"]
            snap = dk[0].get("latest") if dk else None
            if snap is not None and not isinstance(snap, dict):
                raise ValueError("snapshot is not an object")
            if len(dk) > 1:
                raise ValueError("duplicate DraftKings books")
            if not snap:
                raise ValueError("no DraftKings snapshot")
            if snap.get("is_pregame") is False:
                raise ValueError("provider marks the snapshot not pregame")
            refuse_alt(g, dk[0], snap)
            teams = (g.get("away_team"), g.get("home_team"))
            if not all(isinstance(t, str) and t.strip() for t in teams) or \
                    teams[0].strip().casefold() == teams[1].strip().casefold():
                raise ValueError("missing or self-matched team identity")
            if not isinstance(g.get("game_id"), str) or not g["game_id"].strip():
                raise ValueError("missing game id")
            cap, start = _t(snap["captured_at"]), _t(g["kickoff"])
            if asof >= start or not cap < start:
                raise ValueError("captured at or after kickoff")
            if cap > asof:
                raise ValueError("captured after the run's as-of time")
            if _line(snap["spread_home"]) != -_line(snap["spread_away"]):
                raise ValueError("spread sides disagree")
            row = {"book": "DK", "away": g["away_team"], "home": g["home_team"],
                   "spread": float(snap["spread_home"]), "sp_a": _price(snap["spread_away_odds"]),
                   "sp_h": _price(snap["spread_home_odds"]), "total": _line(snap["total"]),
                   "o": _price(snap["total_over_odds"]), "u": _price(snap["total_under_odds"]),
                   "ml_a": _price(snap["ml_away"]), "ml_h": _price(snap["ml_home"]),
                   "source": "endzoneapi_draftkings", "captured_at": snap["captured_at"], "kickoff": g["kickoff"],
                   "game_id": g.get("game_id")}
            if not all(math.isfinite(row[k]) for k in ("spread", "total")) or row["total"] <= 0:
                raise ValueError("bad line")
            for _, a, b in PAIRS:
                pair_sanity(row[a], row[b])
            spread_sign_check(row["spread"], row["ml_h"], row["ml_a"])
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            refused.append({"game": key, "reason": str(e)}); continue
        rows.append(row)
    # one provider game id must name one event in every vintage; otherwise refuse all of its rows
    ident = {}
    for r in rows:
        if r["game_id"]:
            ident.setdefault(r["game_id"], set()).add((r["away"], r["home"], _t(r["kickoff"])))
    bad = {gid for gid, s in ident.items() if len(s) > 1}
    refused += [{"game": gid, "reason": "conflicting event identity across vintages"} for gid in sorted(bad)]
    rows = [r for r in rows if r["game_id"] not in bad]
    return _latest(rows, lambda r: r["game_id"] or (r["away"], r["home"], r["kickoff"]),
                   refused), refused


def merge_games(capture, endzone):
    """Owner capture first; EndzoneAPI fills games (away, home) the capture lacks."""
    have = {(g.get("away"), g.get("home")) for g in capture}
    return [dict(g, source=g.get("source", "owner_capture")) for g in capture] + \
        [g for g in endzone if (g["away"], g["home"]) not in have]


CODES = {"pass_yds": "8.03.30", "reception_yds": "8.03.35", "rush_yds": "8.03.40",
         "receptions": "8.03.46", "pass_tds": "8.03.53"}
GROUPS = (("spread", "sp_a", "sp_h"), ("total", "o", "u"), ("ml_a", "ml_h"))
PAIRS = tuple((g[0], g[-2], g[-1]) for g in GROUPS)


def validate_owner(r, asof, start):
    if r.get("book", "DK") != "DK" or r.get("bookmaker", "draftkings") != "draftkings":
        raise ValueError("non-DK owner input")
    if not r.get("captured_at") or not r.get(start):
        raise ValueError(f"owner row missing captured_at or {start}: {r.get('player') or (r.get('away'), r.get('home'))}")
    if not _t(r["captured_at"]) <= asof < _t(r[start]):
        raise ValueError("owner snapshot outside pregame window")


def stamp_owner(capture, endzone, captured_utc, key, match):
    """Owner captures carry one capture time per file, not per row: stamp it (--captured-utc) and take the
    start time and game id from the matching EndzoneAPI row. Unmatched rows need their own start time."""
    out = []
    for r in capture:
        r = dict(r)
        if not r.get("captured_at") and captured_utc:
            r["captured_at"] = captured_utc
        matches = [b for b in endzone if match(r, b)]
        if len(matches) > 1:
            raise ValueError("ambiguous owner event, supply an explicit game_id")
        m = matches[0] if matches else None
        if m:
            r.setdefault(key, m[key])
            if m.get("game_id"):
                r.setdefault("game_id", m["game_id"])
        out.append(r)
    return out


def build_board(cb, games, rows, asof):
    result = dict(cb, props=[dict(x) for x in cb.get("props", [])], abbr=dict(cb.get("abbr", {})),
                  games=[], skipped_props=[], game_diffs=[])
    for x in result["props"]:
        validate_owner(x, asof, "scheduled_start")
        if x.get("book") != "DK":
            raise ValueError("missing board book")
        refuse_alt(x)
        if x.get("under") is not None:
            pair_sanity(_price(x["odds"]), _price(x["under"]))
        _price(x["odds"])
    by_id = {}
    seen, seen_teams = set(), set()
    for g in merge_games(cb.get("games", []), games):
        pair = (g["away"], g["home"])
        key = (_team(pair[0]), _team(pair[1]))   # "IND " / "ind" name one team: no case/space bypass
        refuse_alt(g)
        if frozenset(key) in seen_teams and key not in seen:
            raise ValueError(f"matchup listed in both orientations: {pair[1]}@{pair[0]} and {pair[0]}@{pair[1]}")
        if key in seen or key[0] == key[1]:
            raise ValueError("ambiguous matchup")
        seen.add(key); seen_teams.add(frozenset(key))
        validate_owner(g, asof, "kickoff")
        matches = [b for b in games if (b["away"], b["home"]) == pair]
        if len(matches) > 1:
            raise ValueError("multiple events for matchup")
        b = matches[0] if matches else {}
        if b and (_t(g["kickoff"]) != _t(b["kickoff"]) or
                  (g.get("game_id") and g["game_id"] != b["game_id"])):
            raise ValueError("game identity mismatch")
        g = dict(g, book="DK", market_sources={})
        for group in GROUPS:
            src = g if any(g.get(k) is not None for k in group) else b
            if not src:
                continue
            for k in group:
                if src.get(k) is None:
                    raise ValueError("incomplete market, cannot mix sides")
                value = _line(src[k]) if k in ("spread", "total") else _price(src[k])
                if not math.isfinite(value):
                    raise ValueError("bad game line")
                if b and value != b[k]:
                    result["game_diffs"].append([pair, k, value, b[k]])
                g[k] = value
            pair_sanity(g[group[-2]], g[group[-1]])
            g["market_sources"][group[0]] = [src["source"], src["captured_at"]]
        gid = g.get("game_id") or b.get("game_id")
        if gid:
            if gid in by_id:
                raise ValueError("duplicate game id")
            g["game_id"] = gid
            by_id[gid] = g
        result["games"].append(g)
        for team in pair:
            if result["abbr"].setdefault(team, team) != team:
                raise ValueError("team alias conflict")
    events = {(g["away"], g["home"]): g for g in result["games"]}
    for prop in result["props"]:
        teams = prop.get("game")
        if not isinstance(teams, (tuple, list)) or len(teams) != 2:
            raise ValueError("missing owner prop matchup")
        matchup = tuple(result["abbr"].get(t, t) for t in teams)
        event = events.get(matchup)
        if not event or _t(event["kickoff"]) != _t(prop["scheduled_start"]):
            raise ValueError("owner prop matchup or kickoff mismatch")
        if prop.get("game_id") and prop["game_id"] != event.get("game_id"):
            raise ValueError("owner prop game ID mismatch")
        if prop.get("under") is not None:
            _price(prop["under"])
        prop["game"] = list(matchup)
    for r in rows:
        game = by_id.get(r.get("game_id"))
        code = CODES.get(r["market"])
        line = float(r["line"])
        reason = None
        if not game or _t(game["kickoff"]) != _t(r["scheduled_start"]):
            reason = "unmatched event"
        elif not code or not 0 < line < 1000 or line % 1 != .5:
            reason = "no equivalent milestone"
        else:
            teams = [game["away"], game["home"]]
            k = int(line) + 1
            if any(x["game"] == teams and x["file"] == code and x["line"] == k
                   and x["player"].strip().casefold() == r["player"].strip().casefold() for x in result["props"]):
                reason = "existing board offer"
            else:
                result["props"].append(dict(r, book="DK", game=teams, file=code,
                                            original_line=line, line=k, odds=r["over"]))
        if reason:
            result["skipped_props"].append([r["player"], r["market"], reason])
    return result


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
    ap.add_argument("--captured-utc", help="owner capture time (screenshot clock or Muse stamp), UTC Z; stamps owner rows without captured_at")
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare-out")
    a = ap.parse_args(argv)
    props = []
    for f in a.endzone:
        d = json.loads(Path(f).read_text())
        props += (d.get("data", d)).get("props", [])
    ez, refused = endzone_rows(props, a.asof_utc)
    cap = stamp_owner(_load_rows(a.capture) if a.capture else [], ez, a.captured_utc, "scheduled_start", same_offer)
    asof = _t(a.asof_utc)
    for i, r in enumerate(cap):
        if any(same_offer(r, b) or same_offer(b, r) for b in cap[:i]):
            raise ValueError("duplicate owner offer")
        validate_owner(r, asof, "scheduled_start")
        if not r["player"].strip() or not math.isfinite(_line(r["line"])):
            raise ValueError("invalid owner prop")
        refuse_alt(r)
        r["over"], r["under"] = _price(r["over"]), _price(r["under"])
        pair_sanity(r["over"], r["under"])
    rows = merge(cap, ez)
    outputs = [(a.out, {"rows": rows, "refused": refused, "asof_utc": a.asof_utc})]
    summary = {"rows": len(rows), "from_capture": len(cap), "from_endzone": len(rows) - len(cap), "refused": len(refused)}
    if a.compare_out:
        c = compare(cap, ez)
        outputs.append((a.compare_out, c))
        summary.update(matched=c["matched"], differ=c["differ"])
    if a.board_out or (a.compare_out and (a.capture_board or a.endzone_odds)):
        gm, grefused = endzone_game_rows([json.loads(Path(f).read_text()) for f in a.endzone_odds], a.asof_utc)
        cb = json.loads(Path(a.capture_board).read_text()) if a.capture_board else {}
        pair = lambda g, b: (g.get("away"), g.get("home")) == (b["away"], b["home"])
        cb = dict(cb, games=stamp_owner(cb.get("games", []), gm, a.captured_utc, "kickoff", pair),
                  props=[dict(x, captured_at=x.get("captured_at") or a.captured_utc) for x in cb.get("props", [])])
        board = build_board(cb, gm, rows, asof)
        if "asof_utc" in cb and _t(cb["asof_utc"]) != asof:
            raise ValueError("capture board cutoff differs from requested run")
        starts = {g["away"]+"@"+g["home"]: g["kickoff"] for g in board["games"]}
        extra = []
        for original in cb.get("extra", []):
            item = dict(original)
            kickoff = starts.get(item.get("game"))
            if not kickoff or item.get("book") != "DK":
                raise ValueError("unknown extra market game or book")
            item.setdefault("kickoff", kickoff)
            item.setdefault("captured_at", a.captured_utc)
            validate_owner(item, asof, "kickoff")
            if _t(item["kickoff"]) != _t(kickoff):
                raise ValueError("extra market kickoff mismatch")
            extra.append(item)
        board["extra"] = extra
        board["asof_utc"] = a.asof_utc
        board["endzone_refused_games"] = grefused
        summary.update(board_props=len(board["props"]), skipped=len(board["skipped_props"]))
        if a.compare_out:
            c["game_diffs"] = board["game_diffs"]
            c["refused_games"] = grefused
            summary["game_fields_differ"] = len(board["game_diffs"])
        if a.board_out:
            outputs.append((a.board_out, board))
        summary.update(games=len(board["games"]), games_refused=len(grefused))
    files = [(Path(name).resolve(), json.dumps(obj, indent=1, allow_nan=False)) for name, obj in outputs]
    if len(set(path for path, _ in files)) != len(files) or any(path.exists() for path, _ in files):
        raise ValueError("use distinct new private output paths")
    for path, body in files:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
            stream.write(body + "\n")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
