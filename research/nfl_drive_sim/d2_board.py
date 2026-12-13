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
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive_sim as D  # noqa: E402

STATUS = "D2_EXPERIMENTAL_UNVALIDATED"
SUPPORTED = ("spread", "moneyline", "total", "team_total")
# Selection markets: board row carries `selection` (a key of D.price's result) and optional
# `params` "k=v;k=v" (numbers). price_a = DK price of that selection; price_b = its complement if
# DK offers one, else blank (one-sided: no-vig reference = implied / ONE_SIDED_VIG).
SELECTION = ("winning_margin", "three_way", "odd_even", "highest_scoring_half", "highest_scoring_quarter",
             "overtime", "reach_x", "race_to", "halftime_fulltime", "both_halves", "exact_score",
             "first_score_team", "first_score_method")
STAT_OU = ("team_yards", "team_pass_yards", "team_rush_yards", "turnovers", "fg_made", "longest_fg",
           "punts", "first_downs")
ONE_SIDED_VIG = 1.045   # same basis as models/nfl/runit_ledger.py
TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}  # = nfl_usage_props


def _params(text):
    out = {}
    for part in filter(None, (text or "").split(";")):
        k, _, v = part.partition("=")
        try:
            out[k.strip()] = float(v) if k.strip() not in ("mode",) else v.strip()
        except ValueError:
            out[k.strip()] = v.strip()
    return out


def _selection(sims, r):
    kw = {"period": r.get("period") or "FG", **_params(r.get("params"))}
    if r.get("side") in ("home", "away"):
        kw["side"] = r["side"]
    if r["market"] == "winning_margin" and "side" not in kw:
        kw["side"] = "home"
    out = D.price(sims, r["market"], **kw)
    if "status" in out:
        return None, out["reason"]
    sel = r.get("selection", "")
    if r["market"] == "winning_margin":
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
        kw = {"period": "FG", "side": r.get("side") or "game", "line": line}
        out = D.price(sims, r["market"], **kw)
        if "status" in out:
            skipped.append({**_id(r), "reason": out["reason"]})
            return
        sel = r.get("selection") or "over"
        p, q = out.get(sel), out.get("under" if sel == "over" else "over")
        if p is None:
            skipped.append({**_id(r), "reason": "SELECTION_INVALID"})
            return
        q = 1 - p - out["push"]
    else:
        p, why = _selection(sims, r)
        if p is None:
            skipped.append({**_id(r), "reason": why})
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
    return {k: r.get(k) for k in ("home", "away", "market", "period", "side", "line")}


def engine_sims(wh, freeze_utc, season, n, seed, params):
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
        ctx = eng.context(home, away, False, season)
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
    a = ap.parse_args(argv)
    params = json.loads((HERE / "params.json").read_text())["params"]
    rows = list(csv.DictReader(open(a.board)))
    priced, skipped = price_board(rows, engine_sims(a.wh, a.freeze_utc, a.season, a.sims, a.seed, params))
    Path(a.out).write_text(json.dumps({"label": "PAPER_0U_D2_EXPERIMENTAL", "status": STATUS,
                                       "freeze_utc": a.freeze_utc, "rows": priced,
                                       "skipped": skipped}, indent=1))
    print(f"priced {len(priced)} skipped {len(skipped)} -> {a.out}")


if __name__ == "__main__":
    main()
