#!/usr/bin/env python3
"""D2 board pricer: prices DraftKings game/period/team rows with the D2 drive simulator.

EXPERIMENTAL, PAPER / 0u. D2 is an unvalidated challenger (see holdout_report.json);
its rows go on a separate experimental section, never the counted card.

Board CSV columns: home, away, market, period, side, line, price_a, price_b
  market: spread | moneyline | total | team_total
  spread/moneyline/team_total: side = home|away (the row's own side); price_a = that side,
  price_b = the opposite side (or the Under, for team_total). For a total, price_a = Over and
  price_b = Under. The prices are American odds; they are only used for the no-vig comparison
  and stay in the private output.
Rows with any other market come back as NO_MODEL; rows with a bad price come back as PRICE_INVALID.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive_sim as D  # noqa: E402

STATUS = "D2_EXPERIMENTAL_UNVALIDATED"
SUPPORTED = ("spread", "moneyline", "total", "team_total")
# Selection markets: board row carries `selection` (a key of D.price's result) and optional
# `params` "k=v;k=v" (numbers). price_a = DK price of that selection; price_b = its complement if
# DK offers one, else blank (one-sided: no-vig reference = implied / ONE_SIDED_VIG).
SELECTION = ("first_td_team", "winning_margin", "three_way", "odd_even", "highest_scoring_half", "highest_scoring_quarter",
             "overtime", "reach_x", "race_to", "halftime_fulltime", "both_halves", "exact_score",
             "first_score_team", "first_score_method")
STAT_OU = ("team_yards", "team_pass_yards", "team_rush_yards", "turnovers", "fg_made", "longest_fg",
           "punts", "first_downs", "team_touchdowns", "defensive_touchdowns")
ONE_SIDED_VIG = 1.045   # same basis as models/nfl/runit_ledger.py
TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}  # = nfl_usage_props


# A second quote on a multiway market is not necessarily the exact complement.
MULTIWAY = ("first_td_team", "three_way", "highest_scoring_half", "highest_scoring_quarter",
            "race_to", "halftime_fulltime", "first_score_team", "first_score_method")


def _params(text, market):
    """Strict market-specific parameters: no implicit period/side overrides."""
    out = {}
    for part in (text or "").split(";"):
        if not part.strip():
            continue
        k, sep, v = part.partition("=")
        k, v = k.strip(), v.strip()
        if not sep or not k or not v or k in out:
            raise ValueError("PARAMS_INVALID")
        if k == "mode":
            out[k] = v
        else:
            number = float(v)
            if not math.isfinite(number):
                raise ValueError("PARAMS_INVALID")
            out[k] = number
    keys = {
        "winning_margin": {"lo", "hi"},
        "race_to": {"points"},
        "reach_x": {"points", "mode"},
        "exact_score": {"home", "away"},
        "both_halves": ({"mode", "h1_line", "h2_line"} if out.get("mode") == "cover"
                        else {"mode"}),
    }.get(market, set())
    if set(out) != keys:
        raise ValueError("PARAMS_INVALID")
    if market == "winning_margin":
        if not (out["lo"].is_integer() and out["hi"].is_integer() and 1 <= out["lo"] <= out["hi"]):
            raise ValueError("PARAMS_INVALID")
    elif market in ("race_to", "reach_x"):
        if not out["points"].is_integer() or out["points"] <= 0:
            raise ValueError("PARAMS_INVALID")
        if market == "reach_x" and out["mode"] not in ("either", "both"):
            raise ValueError("PARAMS_INVALID")
    elif market == "exact_score":
        if any(not out[k].is_integer() or out[k] < 0 for k in ("home", "away")):
            raise ValueError("PARAMS_INVALID")
    elif market == "both_halves" and out["mode"] not in ("win", "cover"):
        raise ValueError("PARAMS_INVALID")
    return out


def _selection(sims, r):
    market = r["market"]
    per = r.get("period") or "FG"
    if market not in ("winning_margin", "three_way") and per != "FG":
        return None, f"NO_MODEL: {market} priced full game only"
    if market in ("winning_margin", "three_way", "both_halves") and r.get("side") not in ("home", "away"):
        return None, "SIDE_INVALID"
    try:
        kw = {"period": per, **_params(r.get("params"), market)}
    except (ValueError, TypeError, AttributeError):
        return None, "PARAMS_INVALID"
    if r.get("side") in ("home", "away"):
        kw["side"] = r["side"]
    out = D.price(sims, market, **kw)
    if "status" in out:
        return None, out["reason"]
    sel = r.get("selection", "")
    if market == "winning_margin":
        sel = "p" if sel in ("yes", "p") else sel
    if sel not in out:
        return None, f"SELECTION_INVALID: {sel!r} not in {sorted(out)}"
    return out[sel], None


def dec(a):
    a = float(a)
    if not math.isfinite(a) or not a.is_integer() or -100 < a < 100:
        raise ValueError(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def _probs(sims, r):
    m, per, side = r["market"], (r.get("period") or "FG"), r.get("side")
    if m != "total" and side not in ("home", "away"):
        return None, "SIDE_INVALID"
    kw = {"period": per, "side": "game" if m == "total" else side}
    if m != "moneyline":
        try:
            line = float(r["line"])
            if not math.isfinite(line):
                raise ValueError(line)
        except (KeyError, TypeError, ValueError):
            return None, "LINE_INVALID"
        kw["line"] = line
    out = D.price(sims, m, **kw)
    if "status" in out:
        return None, out["reason"]
    if m == "spread":
        return (out["cover"], out["lose"], out["push"]), None
    if m == "moneyline":
        # DK NFL moneylines: a tied game (with OT) is graded as a push.
        return (out["win"], out["lose"], out["tie"]), None
    return (out["over"], out["under"], out["push"]), None


def price_board(rows, sims_for):
    """sims_for(home, away) -> list of sim outcomes, or raises D.NoData. Returns (priced, skipped)."""
    priced, skipped, cache = [], [], {}
    for r in rows:
        if r["market"] in SELECTION or r["market"] in STAT_OU:
            _selection_row(r, sims_for, cache, priced, skipped)
            continue
        if r["market"] not in SUPPORTED:
            skipped.append({**_id(r), "reason": f"NO_MODEL: D2 board does not price {r['market']}"})
            continue
        try:
            da, db = dec(r["price_a"]), dec(r["price_b"])
        except (ValueError, TypeError, KeyError):
            skipped.append({**_id(r), "reason": "PRICE_INVALID"})
            continue
        key = (r["home"], r["away"])
        if key not in cache:
            try:
                cache[key] = sims_for(*key)
            except D.NoData as e:
                cache[key] = str(e)
        sims = cache[key]
        if isinstance(sims, str):
            skipped.append({**_id(r), "reason": sims})
            continue
        p, why = _probs(sims, r)
        if p is None:
            skipped.append({**_id(r), "reason": why})
            continue
        pa, pb, pp = p
        ia, ib = 1 / da, 1 / db
        priced.append({**_id(r), "status": STATUS, "p_a": round(pa, 4), "p_b": round(pb, 4),
                       "p_push": round(pp, 4), "market_a": round(ia / (ia + ib), 4),
                       "ev_a": round(pa * (da - 1) - pb, 4), "ev_b": round(pb * (db - 1) - pa, 4),
                       "price_a": r["price_a"], "price_b": r["price_b"]})
    return priced, skipped


def _selection_row(r, sims_for, cache, priced, skipped):
    try:
        da = dec(r["price_a"])
        db = dec(r["price_b"]) if str(r.get("price_b") or "").strip() else None
    except (ValueError, TypeError, KeyError):
        skipped.append({**_id(r), "reason": "PRICE_INVALID"})
        return
    key = (r["home"], r["away"])
    if key not in cache:
        try:
            cache[key] = sims_for(*key)
        except D.NoData as e:
            cache[key] = str(e)
    sims = cache[key]
    if isinstance(sims, str):
        skipped.append({**_id(r), "reason": sims})
        return
    if r["market"] in STAT_OU:   # team-stat over/under: selection over|under, side home|away|game
        try:
            line = float(r["line"])
            if not math.isfinite(line):
                raise ValueError(line)
        except (KeyError, TypeError, ValueError):
            skipped.append({**_id(r), "reason": "LINE_INVALID"})
            return
        per = r.get("period") or "FG"
        if per != "FG":
            skipped.append({**_id(r), "reason": f"NO_MODEL: {r['market']} priced full game only"})
            return
        if r.get("side") not in ("home", "away", "game"):
            skipped.append({**_id(r), "reason": "SIDE_INVALID"})
            return
        sel = r.get("selection")
        if sel not in ("over", "under"):
            skipped.append({**_id(r), "reason": "SELECTION_INVALID"})
            return
        if str(r.get("params") or "").strip():
            skipped.append({**_id(r), "reason": "PARAMS_INVALID"})
            return
        kw = {"period": per, "side": r["side"], "line": line}
        out = D.price(sims, r["market"], **kw)
        if "status" in out:
            skipped.append({**_id(r), "reason": out["reason"]})
            return
        p, q = out[sel], out["under" if sel == "over" else "over"]
    else:
        p, why = _selection(sims, r)
        if p is None:
            skipped.append({**_id(r), "reason": why})
            return
        if r["market"] in MULTIWAY and db is not None:
            skipped.append({**_id(r), "reason": "MULTIWAY_COMPLEMENT_UNVERIFIED"})
            return
        q = 1 - p
    if db is None:
        mkt = (1 / da) / ONE_SIDED_VIG
        ev_b = None
    else:
        mkt = (1 / da) / (1 / da + 1 / db)
        ev_b = round(q * (db - 1) - p, 4)
    priced.append({**_id(r), "selection": r.get("selection"), "params": r.get("params"), "status": STATUS,
                   "p_a": round(p, 4), "p_b": round(q, 4), "p_push": round(max(0.0, 1 - p - q), 4),
                   "market_a": round(mkt, 4), "ev_a": round(p * (da - 1) - q, 4), "ev_b": ev_b,
                   "price_a": r["price_a"], "price_b": r.get("price_b") or ""})


def _id(r):
    keys = ("home", "away", "market", "period", "side", "line")
    if "original_market" in r:
        keys += ("original_market",)
    if r.get("market") in SELECTION or r.get("market") in STAT_OU:
        keys += ("selection", "params")
    return {k: r.get(k) for k in keys}


def schedule_venues(wh, freeze_utc, season):
    """{(home, away): neutral} for each pairing's next game on or after the freeze date, from the last
    schedule capture before the freeze. The same teams can meet twice with the same home side (a
    neutral October game, then a true home playoff game), so an earlier game never sets the flag.
    CHALLENGER input only: neutral = nflverse location == "Neutral"."""
    sch = D.WH.as_of(wh, "schedules", freeze_utc)
    if sch is None:
        raise D.NoData("NO_DATA: schedules")
    rows = csv.DictReader(io.StringIO(sch[1].decode()))
    missing = {"season", "gameday", "home_team", "away_team", "location"} - set(rows.fieldnames or ())
    if missing:
        raise D.NoData("NO_DATA: schedules missing columns " + ",".join(sorted(missing)))
    # gameday is a US Eastern date; a UTC date would already be tomorrow during a night game's build-up
    today = datetime.fromisoformat(freeze_utc.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()
    out = {}
    for r in sorted(rows, key=lambda r: r["gameday"] or ""):
        if str(r["season"]) == str(season) and (r["gameday"] or "") >= today:
            if r["location"] not in ("Home", "Neutral"):
                continue        # unknown venue: the game stays off the map, so it prices as NO_DATA
            out.setdefault((r["home_team"], r["away_team"]), r["location"] == "Neutral")
    return out


def engine_sims(wh, freeze_utc, season, n, seed, params, venues=None):
    """Real path: fit the engine on every warehouse game finished before freeze, then simulate."""
    games = [g for g in D.load_games(wh, freeze_utc, range(2019, season + 1))
             if g.get("final") and g["date"] < freeze_utc[:10]]
    eng = D.Engine(params)
    for g in games:
        eng.add_game(g)

    def f(home, away):
        home, away = (TEAM_ALIAS.get(str(t).strip().upper(), str(t).strip().upper()) for t in (home, away))
        # fail closed: a code with no prior drives (typo, DK alias) would otherwise price at league average
        missing = [t for t in (home, away) if not any(t in eng.off[s] for s in eng.off)]
        if missing:
            raise D.NoData(f"NO_DATA: no prior drives for team {','.join(missing)}")
        # Production default (venues=None) keeps the original neutral=False. The challenger looks the
        # game up on the schedule and fails closed when it is not there.
        if venues is None:
            neutral = False
        elif (home, away) in venues:
            neutral = venues[(home, away)]
        else:
            raise D.NoData(f"NO_DATA: {away}@{home} not on the {season} schedule for venue lookup")
        ctx = eng.context(home, away, neutral, season)
        return D.simulate(ctx, n, D.game_seed(f"{season}_{away}@{home}", seed), D.ot_rule(season))
    return f


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wh", required=True)
    ap.add_argument("--board", required=True)
    ap.add_argument("--freeze-utc", required=True)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--sims", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--out", required=True)
    ap.add_argument("--neutral-from-schedule", action="store_true",
                    help="CHALLENGER: use the schedule's neutral-site flag instead of neutral=False")
    a = ap.parse_args(argv)
    params = json.loads((HERE / "params.json").read_text())["params"]
    rows = list(csv.DictReader(open(a.board)))
    priced, skipped = price_board(rows, engine_sims(a.wh, a.freeze_utc, a.season, a.sims, a.seed, params,
                                                     schedule_venues(a.wh, a.freeze_utc, a.season)
                                                     if a.neutral_from_schedule else None))
    doc = {"label": "PAPER_0U_D2_EXPERIMENTAL", "status": STATUS,
           "freeze_utc": a.freeze_utc, "rows": priced, "skipped": skipped}
    if a.neutral_from_schedule:
        doc["venue_challenger"] = "NEUTRAL_FROM_SCHEDULE_UNPROMOTED"
    Path(a.out).write_text(json.dumps(doc, indent=1))
    print(f"priced {len(priced)} skipped {len(skipped)} -> {a.out}")


if __name__ == "__main__":
    main()
