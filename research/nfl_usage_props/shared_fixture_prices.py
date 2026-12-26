"""One-fixture D2 game + conserved player-count shadow prices. PAPER / 0u.

Caller must supply the SAME fixture's verified pregame draw set, prior rows,
U1 engine and exact-week roster/inactive bindings. This helper does not
authenticate those inputs. It never substitutes independent U1 marginals for
unsupported shared outcomes; no wager, promotion, or SGP approval is implied.
"""
from math import fsum, isfinite, floor
from random import Random
from statistics import mean

from research.nfl_drive_sim import d2_board as B
from research.nfl_drive_sim import drive_sim as D
from research.nfl_drive_sim import opportunity_trace as T
from .opportunity_pool import allocate, PoolError
from .shared_shadow import d2_team_means
from .usage_props import market_of

STATUS = "PAPER_0U_UNVALIDATED_SHARED_COUNT"


def _allocate_signed_yards(total, carries, rates):
    """Integer allocation with exact signed team total and explicit residual."""
    if type(total) not in (int,float) or not isfinite(total) or int(total) != total or any(type(v) is not int or v < 0 for v in carries.values()):
        raise PoolError("RUSH_YARD_INPUT_INVALID")
    total = int(total)
    weights = {p: n * rates.get(p, 1.0) for p,n in carries.items()}
    denom = fsum(weights.values())
    if not denom:
        if total:
            raise PoolError("RUSH_YARDS_WITHOUT_CARRIES")
        return dict.fromkeys(carries, 0)
    shares = {p: abs(total)*w/denom for p,w in weights.items()}
    result = {p: floor(v) for p,v in shares.items()}
    remainder = abs(total)-sum(result.values())
    for p in sorted(shares,key=lambda p: (-(shares[p]-result[p]), str(p)))[:remainder]:
        result[p] += 1
    return {p: v if total >= 0 else -v for p,v in result.items()}


def _team_counts(draws, *, side, team, history, u1, target, binding, decay, seed):
    totals = d2_team_means(draws, side=side)
    pool = allocate(history, team=team, target=target, totals=totals,
                    roster_roles=binding["roster_roles"], inactive_ids=binding["inactive_ids"],
                    decay=decay)
    rng = Random(D.game_seed(team, seed))
    ids = sorted(pool["players"])
    # Residual includes unbound participants; preserve it rather than forcing
    # named players to receive every opportunity.
    labels = ids + [None]
    weights = {k: [pool["players"][p][k] for p in ids] + [pool["residual"][k]]
               for k in ("car", "tgt")}
    rates = {}
    for pid in ids:
        if "tgt" not in pool["supported_fields"].get(pid, ()):
            continue
        base = u1.project(pid, team)
        if base and base[0]["tgt"] > 0:
            v = base[0]["rec"] / base[0]["tgt"]
            if isfinite(v) and 0 <= v <= 1:
                rates[pid] = v
    yard_rates = {}
    for pid in ids:
        base = u1.project(pid, team)
        if base and base[0]["car"] > 0:
            rate = base[0]["ryd"]/base[0]["car"]
            if isfinite(rate) and rate > 0:
                yard_rates[pid] = rate
    yard_draws = {p: [] for p in labels}
    yard_valid = all("rush_yds" in d for d in draws)
    counts = {p: {"car": [], "tgt": [], "rec": []} for p in labels}
    i = 0 if side == "home" else 1
    for draw in draws:
        values = {p: dict.fromkeys(("car", "tgt", "rec"), 0) for p in labels}
        for k, ws in weights.items():
            n = draw["opportunities"][k][i]
            if n:
                if fsum(ws) <= 0:
                    raise PoolError("NO_OPPORTUNITY_HISTORY")
                for p in rng.choices(labels, weights=ws, k=n):
                    values[p][k] += 1
            if sum(v[k] for v in values.values()) != n:
                raise PoolError("DRAW_CONSERVATION_FAILURE")
        if yard_valid:
            try:
                allocation = _allocate_signed_yards(draw["rush_yds"][i], {p:v["car"] for p,v in values.items()},
                                                    yard_rates)
                for p, n in allocation.items():
                    yard_draws[p].append(n)
            except PoolError:
                yard_valid = False
        for p, v in values.items():
            if p in rates:
                v["rec"] = sum(rng.random() < rates[p] for _ in range(v["tgt"]))
            for k in counts[p]:
                counts[p][k].append(v[k])
    if yard_valid:
        for p in labels:
            counts[p]["ryd"] = yard_draws[p]
    return {
        "yard_rates": yard_rates if yard_valid else {},
        "counts": counts, "support": pool["supported_fields"], "rates": rates,
        "roles": binding["roster_roles"], "inactive": set(binding["inactive_ids"]),
        "residual_means": {k: mean(counts[None][k]) for k in ("car","tgt")},
    }


def _same_fixture(row, fixture):
    return all(row.get(k) == fixture[k] for k in ("game_id", "home", "away"))


def _non_dk(row):
    return bool(row.get("book")) and str(row["book"]).strip().upper() not in ("DK", "DRAFTKINGS")


def _prop_price(row, team):
    market = market_of(row.get("market"))
    pid = row.get("player_gsis_id")
    if pid not in team["roles"]:
        return {"status":"ROSTER_ID_UNVERIFIED"}
    if pid in team["inactive"]:
        return {"status":"OFFICIALLY_INACTIVE"}
    if team["roles"][pid] == "QB":
        return {"status":"QB_HOLD"}
    if row.get("period", "FG") != "FG":
        return {"status":"NO_SHARED_PERIOD_MODEL"}
    k = {"rush_att":"car", "receptions":"rec", "rush_yds":"ryd"}.get(market)
    if k is None:
        return {"status":"NO_SHARED_MODEL"}
    if k == "ryd":
        if pid not in team["yard_rates"]:
            return {"status":"NO_SHARED_MODEL"}
        return {"status":"RUSH_YARDS_SETTLEMENT_UNVERIFIED",
                "proxy_mean":mean(team["counts"][pid][k]),
                "settlement_basis":"D2_run_only_proxy_not_official"}
    if ("car" if k in ("car","ryd") else "tgt") not in team["support"].get(pid, ()):
        return {"status":"NO_OPPORTUNITY_SUPPORT"}
    if k == "rec" and pid not in team["rates"]:
        return {"status":"NO_U1_EFFICIENCY_SUPPORT"}
    try:
        line = float(row["line"])
        if not isfinite(line) or line < 0 or isinstance(row["line"],bool):
            raise ValueError
    except (ValueError,TypeError,KeyError):
        return {"status":"LINE_INVALID"}
    try:
        over, under = B.dec(row["price_over"]), B.dec(row["price_under"])
    except (ValueError,TypeError,KeyError):
        return {"status":"NO_VALID_TWO_SIDED_QUOTE"}
    values = team["counts"][pid][k]
    n = len(values)
    pw = sum(v > line for v in values) / n
    pl = sum(v < line for v in values) / n
    pp = sum(v == line for v in values) / n
    return {"status":"PAPER_0U_UNVALIDATED_D2_RUN_YARDS_PROXY" if k == "ryd" else STATUS, "mean":mean(values), "p_over":pw, "p_under":pl, "p_push":pp,
            "ev_over":pw*(over-1)-pl, "ev_under":pl*(under-1)-pw,
            "fair_over_decimal":(pw+pl)/pw if pw else None,
            "fair_under_decimal":(pw+pl)/pl if pl else None,
            "settlement_basis":"D2_run_only_proxy_not_official" if k == "ryd" else "count"}


def price_fixture(*, draws, fixture, game_rows, prop_rows, history, u1,
                  target, bindings, decay, seed):
    """Price supported full-game player counts and existing D2 markets once.

    Fixture and rows need exact game_id/home/away; DK game rows use D2's board
    schema and props use stable ID, team, period, market, line and paired prices.
    Missing team bindings hold that team's props without inventing a forecast.
    Output is private if supplied rows contain quotes.
    """
    if (not draws or not all(fixture.get(k) for k in ("game_id","home","away"))
            or fixture["home"] == fixture["away"]):
        raise PoolError("FIXTURE_UNVERIFIED")
    history = list(history)
    teams = {}
    errors = {}
    player_projections = []
    game_projections = []
    for side, key in (("home", fixture["home"]), ("away", fixture["away"])):
        idx = 0 if side == "home" else 1
        totals = d2_team_means(draws, side=side)
        game_projections.append({"team":key, "mean_points":mean(sum(d["pts"][idx]) for d in draws),
                                 "mean_1h":mean(sum(d["pts"][idx][:2]) for d in draws),
                                 "mean_2h":mean(sum(d["pts"][idx][2:]) for d in draws),
                                 "mean_q1":mean(d["pts"][idx][0] for d in draws),
                                 "mean_q2":mean(d["pts"][idx][1] for d in draws),
                                 "mean_q3":mean(d["pts"][idx][2] for d in draws),
                                 "mean_q4_regulation":mean(d["pts"][idx][3] for d in draws),
                                 "mean_ot":mean(d["pts"][idx][4] for d in draws),
                                 "mean_opportunities":totals})
        if key not in bindings:
            errors[key] = "ROSTER_OR_INACTIVE_BINDING_MISSING"
            continue
        try:
            t = _team_counts(draws, side=side, team=key, history=history, u1=u1, target=target,
                             binding=bindings[key], decay=decay, seed=D.game_seed(fixture["game_id"], seed))
        except PoolError as e:
            errors[key] = str(e)
            continue
        teams[key] = t
        for pid in sorted(t["support"]):
            if t["roles"][pid] == "QB":
                continue
            vals = t["counts"][pid]
            player_projections.append({"team":key,"player_gsis_id":pid,
                "mean_carries":mean(vals["car"]) if "car" in t["support"][pid] else None,
                "mean_targets":mean(vals["tgt"]) if "tgt" in t["support"][pid] else None,
                "mean_receptions":mean(vals["rec"]) if pid in t["rates"] else None,
                "mean_rush_yards":mean(vals["ryd"]) if pid in t["yard_rates"] else None})
    game_out, prop_out = [], []
    for i, row in enumerate(game_rows):
        if not _same_fixture(row, fixture):
            game_out.append({"row_index":i,"status":"FIXTURE_MISMATCH","input":dict(row)})
            continue
        if _non_dk(row):
            result = {"status":"BOOK_NOT_DK"}
        else:
            try:
                priced, skipped = B.price_board([row], lambda *_: draws)
                result = priced[0] if priced else {"status":skipped[0]["reason"]}
            except (KeyError, ValueError, TypeError):
                result = {"status":"BOARD_ROW_INVALID"}
        game_out.append({"row_index":i,"input":dict(row),**result})
    for i, row in enumerate(prop_rows):
        if not _same_fixture(row, fixture) or row.get("team") not in (fixture["home"],fixture["away"]):
            result = {"status":"FIXTURE_MISMATCH"}
        elif _non_dk(row):
            result = {"status":"BOOK_NOT_DK"}
        elif row["team"] in errors:
            result = {"status":errors[row["team"]]}
        else:
            result = _prop_price(row,teams[row["team"]])
        prop_out.append({"row_index":i,"input":dict(row),**result})
    return {"status":STATUS,"stake_u":0,"enrolled":0,"fixture":dict(fixture),
            "draw_count":len(draws),"game_projections":game_projections,"player_projections":player_projections,
            "team_errors":errors, "residual_means":{k:t["residual_means"] for k,t in teams.items()},
            "repriced_game_rows":game_out,"player_rows":prop_out,
            "source_authenticated":False,"joint_pricing_validated":False}



def price_traced_fixture(*, ctx, n, rule, fixture, seed, **kwargs):
    """Existing D2 trace -> exactly one draw set -> game + player count prices."""
    if (ctx.get("home"), ctx.get("away")) != (fixture.get("home"), fixture.get("away")):
        raise PoolError("FIXTURE_MISMATCH")
    if type(n) is not int or not 1 <= n <= 50000:
        raise PoolError("DRAW_COUNT_INVALID")
    draws = T.simulate(ctx, n, D.game_seed(fixture["game_id"], seed), rule)
    return price_fixture(draws=draws, fixture=fixture, seed=seed, **kwargs)


def price_archived_fixture(*, wh, freeze_utc, game_id, verified_positions,
                           game_rows=(), prop_rows=(), capture_rows=None, capture_utc=None,
                           n=20000, seed=20261213):
    """Opt-in private single-season rehearsal, not the counted card.

    verified_positions must come from the separate official fixture verifier;
    this function cannot authenticate that caller-supplied assertion.
    """
    import hashlib
    import json
    from pathlib import Path
    from . import opportunity_roster as R, usage_props as U

    ctx, receipt, eligible = T.prepare_fixture(wh, freeze_utc=freeze_utc, game_id=game_id)
    roster, roster_receipt = R.for_fixture(wh, game_id=game_id, freeze_utc=freeze_utc)
    if roster_receipt["schedule_sha256"] != receipt["schedule_sha256"]:
        raise PoolError("SCHEDULE_RECEIPT_MISMATCH")
    capture_intake = None
    if capture_rows is not None:
        if game_rows or prop_rows:
            raise PoolError("MIXED_BOARD_INPUTS")
        if (capture_utc is None or D.WH._utc(capture_utc) > D.WH._utc(freeze_utc)
                or D.WH._utc(capture_utc) >= D.WH._utc(receipt["fixture_kickoff"])):
            raise PoolError("BOARD_CAPTURE_TIME_INVALID")
        from .shared_board_intake import normalize_capture
        capture_intake = normalize_capture(capture_rows,fixture=receipt["fixture"],roster=roster)
        game_rows, prop_rows = capture_intake["games"],capture_intake["props"]
    binding_error = None
    try:
        bindings = R.bind_inactives(roster, verified_positions)
    except PoolError as exc:
        bindings, binding_error = {}, str(exc)
    season, week = receipt["season"], receipt["week"]
    table = f"stats_player_week_{season}"
    got = D.WH.as_of(wh, table, freeze_utc)
    if got is None or got[0]["url"] != D.WH.catalog([season])[table]:
        raise PoolError("PLAYER_STATS_SOURCE_MISSING")
    history = []
    seen = set()
    for row in U.parse_stats(got[1]):
        if row["season"] != season or row["stype"] != "REG" or row["week"] >= week:
            continue
        game = eligible.get(row["game_id"])
        if (game is None or row["team"] not in (game["home_team"],game["away_team"])
                or str(game.get("week")) != str(row["week"])):
            raise PoolError("PLAYER_STATS_FIXTURE_UNVERIFIED")
        identity = (row["game_id"],row["pid"])
        if identity in seen:
            raise PoolError("DUPLICATE_PLAYER_GAME")
        seen.add(identity)
        history.append(row)
    history = U.attach(history)
    params_raw = Path(__file__).with_name("params.json").read_bytes()
    params = json.loads(params_raw)
    u1 = U.Engine(params)
    for rows in U.by_week(history):
        u1.update(rows)
    out = price_traced_fixture(ctx=ctx,n=n,rule=D.ot_rule(season),fixture=receipt["fixture"],
        seed=seed,game_rows=game_rows,prop_rows=prop_rows,history=history,u1=u1,target=(season,week),
        bindings=bindings,decay=params["lam_player"])
    out["receipt"] = {**receipt, "roster_sha256":roster_receipt["roster_sha256"],
                      "player_stats_sha256":got[0]["sha256"],
                      "u1_params_sha256":hashlib.sha256(params_raw).hexdigest(),
                      "binding_error":binding_error,"history_scope":"single_season_prior_week",
                      "historical_pit_certified":False}
    if capture_intake is not None:
        out["capture_intake"] = {"capture_utc":capture_utc,"attempted":capture_intake["attempted"],
                                 "held":capture_intake["held"],
                                 "normalized_games":len(game_rows),"normalized_props":len(prop_rows)}
    return out
