"""CBB DK capture CSV: full-game Spread sign-convention guard. Input validation only. PAPER / 0u.

Capture columns: player, team, game ("Away @ Home"), market, line, over_price, under_price, capture_time_ct.
Repo convention for game rows with a blank team: Spread line = HOME spread, over_price = home price,
under_price = away price (Moneyline likewise). A row whose team names a side is read for that side.

A capture signed the other way, read as home lines, manufactures a fake ATS result. Two checks, no
ratings or outside model:

spread_sign_report() uses only the file itself: in every game with a nonzero full-game Spread and a
two-priced Moneyline whose prices differ, the Moneyline favourite must be the side laying points.

A file whose Spread AND Moneyline are both from the away side (the defect seen on one private close
capture: internally consistent, flipped against the same slate's morning capture) passes that check.
cross_capture_sign_report() catches it against an earlier DK capture of the same slate:
games listed in the same "Away @ Home" order whose home-spread sign differs, counting only games with
|line| >= CROSS_MIN_ABS_LINE in both files (a genuine move across zero needs a near pick'em line).

Rule (both checks): refuse the file with SPREAD_SIGN_CONVENTION_MISMATCH when at least MIN_DISAGREE checked games
disagree AND they are more than MAX_DISAGREE_SHARE of the checked games. Fewer disagreements (near
pick'em lines, a stale row) are reported game by game and never silently flipped. Games whose Spread
rows, or Moneyline rows, contradict each other in sign are left unchecked. Team names match the game's
sides case-insensitively; non-finite lines/prices are skipped.

require_spread_sign_convention() also refuses (CODE_UNCHECKED) a file with full-game Spread rows for at
least MIN_DISAGREE games of which none could be checked (no Moneyline, "A@B" without spaces, other
market casing): such a file could have been refused had it been readable. Fewer Spread games could never
be refused, so they pass as before. allow_unchecked=True skips this refusal.
"""
import math
from collections import defaultdict

CODE = "SPREAD_SIGN_CONVENTION_MISMATCH"
CODE_UNCHECKED = "SPREAD_SIGN_UNCHECKED"
MIN_DISAGREE = 5
MAX_DISAGREE_SHARE = 0.5
CROSS_MIN_ABS_LINE = 2.5


class SpreadSignConventionMismatch(ValueError):
    """The capture's Spread lines are not home-spread signed: refuse the whole file."""


def _implied(o):
    o = float(str(o).strip())
    if not math.isfinite(o) or -100 < o < 100:
        raise ValueError("not American odds")
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def _game_rows(rows):
    for r in rows:
        game, market = (r.get("game") or "").strip(), (r.get("market") or "").strip()
        if (r.get("player") or "").strip() or " @ " not in game or market not in ("Spread", "Moneyline"):
            continue
        away, home = (x.strip().casefold() for x in game.split(" @ ", 1))
        team = (r.get("team") or "").strip().casefold() or home
        if team in (home, away):
            yield r, game, market, team == home


def _line(r):
    line = float(r["line"])
    if not math.isfinite(line):
        raise ValueError("non-finite line")
    return line


def _verdict(checked, bad):
    refuse = len(bad) >= MIN_DISAGREE and len(bad) > MAX_DISAGREE_SHARE * checked
    return {"status": CODE if refuse else "OK", "checked": checked, "disagree": len(bad),
            "disagree_games": sorted(bad)}


def _home_lines(rows):
    out = defaultdict(set)
    for r, game, market, is_home in _game_rows(rows):
        try:
            if market == "Spread":
                out[game].add(_line(r) * (1 if is_home else -1))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def spread_sign_report(rows):
    """Return {status, checked, disagree, disagree_games}; status is "OK" or CODE (rule above)."""
    spread_home_neg, ml_home_fav = defaultdict(set), defaultdict(set)
    for r, game, market, team_is_home in _game_rows(rows):
        try:
            if market == "Spread":
                line = _line(r)
                if line == 0:
                    continue
                spread_home_neg[game].add((line < 0) == team_is_home)
            else:
                a, b = _implied(r["over_price"]), _implied(r["under_price"])
                if a == b:
                    continue
                ml_home_fav[game].add((a > b) == team_is_home)
        except (KeyError, TypeError, ValueError):
            continue
    checked, bad = 0, []
    for game, s in spread_home_neg.items():
        m = ml_home_fav.get(game)
        if len(s) != 1 or not m or len(m) != 1:
            continue
        checked += 1
        if s != m:
            bad.append(game)
    return _verdict(checked, bad)


def cross_capture_sign_report(rows, reference_rows):
    """Home-spread sign of `rows` vs an earlier DK capture of the same slate (same rule, same codes)."""
    cur, ref = _home_lines(rows), _home_lines(reference_rows)
    checked, bad = 0, []
    for game, s in cur.items():
        t = ref.get(game)
        if len(s) != 1 or not t or len(t) != 1:
            continue
        a, b = next(iter(s)), next(iter(t))
        if min(abs(a), abs(b)) < CROSS_MIN_ABS_LINE:
            continue
        checked += 1
        if (a < 0) != (b < 0):
            bad.append(game)
    return _verdict(checked, bad)


def _spread_games(rows):
    """Distinct games with a full-game Spread row, however the game/market text is written."""
    return {" ".join((r.get("game") or "").split()).casefold() for r in rows
            if not (r.get("player") or "").strip() and (r.get("market") or "").strip().casefold() == "spread"}


def require_spread_sign_convention(rows, source="", reference_rows=None, allow_unchecked=False):
    """Raise SpreadSignConventionMismatch when either check refuses the file, or (CODE_UNCHECKED) when
    >= MIN_DISAGREE games have Spread rows but none was checked and allow_unchecked is False; else return the report(s)."""
    rep = spread_sign_report(rows)
    n_spread = len(_spread_games(rows))
    if not allow_unchecked and rep["checked"] == 0 and n_spread >= MIN_DISAGREE:
        raise SpreadSignConventionMismatch(
            f"{CODE_UNCHECKED}: {source} {n_spread} games have Spread rows but "
            "none has a readable Spread + two-priced Moneyline to check the sign convention")
    if rep["status"] != "OK":
        raise SpreadSignConventionMismatch(
            f"{CODE}: {source} {rep['disagree']}/{rep['checked']} games have the Moneyline favourite "
            "on the plus side of the Spread (expected Spread line = home spread)")
    if reference_rows is not None:
        rep["cross"] = cross = cross_capture_sign_report(rows, reference_rows)
        if cross["status"] != "OK":
            raise SpreadSignConventionMismatch(
                f"{CODE}: {source} {cross['disagree']}/{cross['checked']} games have the opposite home-spread "
                "sign to the earlier capture of the same slate")
    return rep
