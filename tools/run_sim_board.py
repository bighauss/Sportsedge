"""RESEARCH LANE: price one board from a registered simulation engine and log it. PAPER / 0u.

  python tools/run_sim_board.py --sport CBB --engine demo --board board.csv --book DraftKings \
      --log PRIVATE/log.sqlite3 --out PRIVATE/run1

This is not RUN IT. It does not call or change an official runner, writes to no official card or
ledger, and the simulation's weight in any official number stays 0. No odds are fetched.

board -> price-free event -> engine draws -> price_board -> forecast log -> card.txt + receipt.json.
Only forecasts that stand in the log can appear on the card. card.txt holds prices: keep it private.
receipt.json has none.

Boards: CBB, MLB and PGA use the bridge's CBB columns plus optional book, player_id, opponents.
NFL uses the games CSV and --props. CFB uses the lines JSON. NFL boards carry no start times: give
--starts, a JSON file {"DEN@KC": "2026-09-13T17:00:00Z"}, and --captured-utc.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sportsedge.sim import engines, price_board as B, risk               # noqa: E402
from sportsedge.sim.draws import SPORTS, STATUS, JointDraws, NoModel     # noqa: E402
from sportsedge.validation import forecast_log as L                      # noqa: E402
from sportsedge.validation.paper_ledger import Blocked, private_file     # noqa: E402

LANE = "RESEARCH_SIM_BOARD"
CT = ZoneInfo("America/Chicago")
MAX_PLAYS = 25


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def load_board(sport, board, props=None, *, starts=None, captured_utc=""):
    """Board bytes -> normalised rows, each with the hash of the file it came from."""
    sha = _sha(board)
    text = board.decode("utf-8-sig")
    if sport == "CFB":
        rows = B.rows_from_cfb(json.loads(text))
    elif sport == "NFL":
        rows = B.rows_from_nfl(text, (props or b"").decode("utf-8-sig"), captured_utc=captured_utc)
    else:
        rows = B.rows_from_cbb(text)
    for r in rows:
        r["source_sha256"] = _sha(props) if props and r.get("player") else sha
        r["tip_utc"] = r.get("tip_utc") or (starts or {}).get(B.event_key(r), "")
        r["captured_utc"] = r.get("captured_utc") or captured_utc
    return rows


def events(rows, now):
    """Price-free events for the engine: {event key: event or a reason it cannot be simulated}."""
    out = {}
    for r in rows:
        e = out.setdefault(B.event_key(r), {"ids": set(), "players": {}})
        e["ids"].add((r.get("sport"), r.get("home") or "", r.get("away") or "", r.get("tip_utc") or ""))
        for p in [r.get("player"), *str(r.get("opponents") or "").split("|")]:
            if p:
                e["players"][p] = None
    for key, e in out.items():
        if len(e["ids"]) != 1:
            out[key] = "EVENT_ROWS_DISAGREE"
            continue
        sport, home, away, start = next(iter(e["ids"]))
        out[key] = {"sport": sport, "event_id": key, "home": home, "away": away, "start_utc": start,
                    "players": list(e["players"]), "now_utc": L._iso(now)}
    return out


def simulate(engine, evs, sport, *, n, seed, inputs=None):
    draws, why = {}, {}
    for key, e in evs.items():
        if isinstance(e, str):
            why[key] = e
            continue
        try:
            d = engine.simulate(dict(e), n=n, seed=seed, inputs=inputs)
            if not isinstance(d, JointDraws) or (d.sport, d.event_id) != (sport, key):
                raise NoModel("ENGINE_RETURNED_ANOTHER_EVENT")
            draws[key] = d
        except NoModel as x:
            why[key] = str(x)
        except Exception as x:                    # one broken event must not take the slate down
            why[key] = "ENGINE_ERROR:" + type(x).__name__
    return draws, why


def log_rows(rows, priced, draws, engine, book):
    """One forecast row per priced selection."""
    out = []
    for r, p in zip(rows, priced):
        if p["state"] != "PRICED":
            continue
        d = draws[p["event"]]
        for i, s in enumerate(p["sides"]):
            line = p["line"]
            if line is not None and i == 1 and p["market"] in B.SIDE_MARKETS:
                line = 0.0 if line == 0 else -line          # every row carries its own side's line
            other = p["sides"][1 - i]["price"] if len(p["sides"]) == 2 else None
            out.append({"row": p["row"], "sport": d.sport, "event_id": p["event"], "home": r.get("home"), "away": r.get("away"),
                        "start_utc": r.get("tip_utc"), "market": p["market"], "period": p["period"], "side": s["side"], "side_index": i,
                        "line": line, "player_id": r.get("player_id"), "player": r.get("player"), "opponents": r.get("opponents"),
                        "book": r.get("book") or book, "price": s["price"], "price_other": other, "captured_utc": r.get("captured_utc"),
                        "source_sha256": r["source_sha256"], "engine": engine.name, "synthetic": engine.synthetic,
                        "model_version": d.model_version, "model_asof_utc": d.asof_utc, "inputs_sha256": d.inputs_sha256,
                        "draws_sha256": p["draws_sha256"], "n_draws": d.n, "p_win": s["p_win"], "p_push": s["p_push"],
                        "p_model": s["p_win_no_push"], "p_novig": s["p_market"], "ev": s["ev_model"], "ev_mc_se": s["ev_mc_se"],
                        "p_mc_se": s["p_mc_se"], "input_gap": s["input_gap"], "board_market": r.get("market"),
                        "exposure_group": p["exposure_group"], "reason": p["reason"], "status": STATUS})
    return out


def reason_counts(priced):
    """Reasons without player ids or quoted numbers, so the receipt can be shown."""
    c = Counter()
    for p in priced:
        if p["state"] != "PRICED":
            r = str(p["reason"])
            if p["state"] == "NO_MODEL":
                r = "NO_MODEL:" + "|".join(r.split("|")[1:]) if "|" in r else r
            else:
                r = r.split(":")[0]
            c[p["state"] + " " + r.removeprefix("NO_MODEL:")] += 1
    return dict(sorted(c.items()))


def projection(d):
    """Average score by team and in total; golf has none, so its most likely winners are listed."""
    if d.sport != "PGA":
        h, a = float(d.col("HOME", "POINTS").mean()), float(d.col("AWAY", "POINTS").mean())
        return {"away": round(a, 1), "home": round(h, 1), "total": round(h + a, 1)}
    ids = [k[0] for k in d.keys() if k[1] == "FINISH" and k[2] == "FG"]
    win = sorted(((float((d.col(i, "FINISH") == 1).mean()), i) for i in ids), reverse=True)
    return {"winners": [{"player": i, "p": round(w, 3)} for w, i in win[:5]]}


def central(utc):
    t = datetime.fromisoformat(str(utc).replace("Z", "+00:00")).astimezone(CT)
    return f"{t:%a %b} {t.day}, {t.hour % 12 or 12}:{t:%M %p} CT"


def best_plays(docs):
    """Positive model EV, one per exposure group (the best), highest first; and how many were folded in."""
    best, seen = {}, set()
    good = [d for d in docs if d["ev"] > 0 and not (d["pick_id"] in seen or seen.add(d["pick_id"]))]
    for d in sorted(good, key=lambda d: (-d["ev"], d["pick_id"])):
        best.setdefault(d["exposure_group"], d)
    return list(best.values()), len(good) - len(best)


def _name(d):
    m, side, line = d["market"], d["side"], d["line"]
    when = "" if d["period"] == "FG" or m in ("NRFI", "YRFI") else d["period"] + " "
    team = {"HOME": d["home"], "AWAY": d["away"]}.get(side)
    if m == "ML":
        return f"{team} {when}to win"
    if m in B.SIDE_MARKETS:
        return f"{team} {when}{line:+g}" if line else f"{team} {when}pick'em"
    if m in ("TOTAL", "ALT_TOTAL"):
        return f"{when or 'Game '}total {side.lower()} {line:g}"
    if m in B.TOTAL_MARKETS:
        return f"{d['home'] if m.endswith('HOME') else d['away']} {when}team total {side.lower()} {line:g}"
    if m in ("NRFI", "YRFI"):
        return ("No run" if (m == "NRFI") == (side == "YES") else "A run") + " in the 1st inning"
    who = d["player"] or d["player_id"]
    if m == "matchup":
        a, b = who, (d["opponents"] or "").split("|")[0]
        return f"{a if side == 'PLAYER' else b} {when}over {b if side == 'PLAYER' else a}"
    stat = m.removesuffix("_at_least").replace("_", " ")
    if m.endswith("_at_least"):
        return f"{who} {when}{line:g}+ {stat}" + ("" if side == "YES" else ": no")
    if side in ("YES", "NO"):
        return f"{who} {when}{stat}" + ("" if side == "YES" else ": no")
    return f"{who} {when}{side.lower()} {line:g} {stat}"


def card(sport, engine, now, evs, draws, why, docs, counts, refused):
    title = f"{sport} simulation card (research lane, paper only, 0 units)"
    out = [title, f"Made {central(L._iso(now))}"]
    if engine.synthetic:
        out += ["TEST RUN WITH MADE-UP NUMBERS. NOT A FORECAST."]
    out += ["", "GAMES"]
    label = lambda e: f"{e['away']} @ {e['home']}" if e["home"] else e["event_id"]
    for key, e in sorted(evs.items(), key=lambda x: ("" if isinstance(x[1], str) else x[1]["start_utc"], x[0])):
        if isinstance(e, str) or not e["start_utc"]:
            out.append(f"{key}: " + ("rows disagree about teams or start, not used" if isinstance(e, str) else "no start time, not used"))
            continue
        out.append(f"{label(e)}, {central(e['start_utc'])}")
        if key not in draws:
            out.append("  No projection (NO_MODEL)")
        else:
            p = projection(draws[key])
            out.append("  Most likely winners: " + ", ".join(f"{w['player']} {w['p']:.0%}" for w in p["winners"]) if "winners" in p else
                       f"  Projection: {e['away']} {p['away']:.1f}, {e['home']} {p['home']:.1f}, total {p['total']:.1f}")
    plays, folded = best_plays(docs)
    out += ["", "PLAYS, best expected value first"]
    for i, d in enumerate(plays[:MAX_PLAYS], 1):
        chance = f"model {d['p_model']:.1%}" + (f", market {d['p_novig']:.1%}" if d["p_novig"] is not None else "")
        out.append(f"{i}. {_name(d)} ({d['price']:+d}, {d['book']})")
        out.append(f"   EV {d['ev']:+.1%}, {chance}")
        out.append(f"   {label(evs[d['event_id']])}, {central(d['start_utc'])}")
        note = [x for x, on in (("one-sided price, no market number to compare", d["p_novig"] is None),
                                ("far from the market, check the inputs first", d["input_gap"] and d["p_novig"] is not None),
                                ("inside simulation error", d["ev"] < 2 * d["ev_mc_se"])) if on]
        if note:
            out.append("   Note: " + "; ".join(note))
    if not plays:
        out.append("None: no logged selection has a positive expected value.")
    if len(plays) > MAX_PLAYS:
        out.append(f"{len(plays) - MAX_PLAYS} more plays are in the log.")
    if folded:
        out.append(f"{folded} other positive selections repeat a side, total or player already listed.")
    out += ["", f"Lines on the board: {sum(counts.values())}. Priced: {counts['PRICED']}. NO_MODEL: {counts['NO_MODEL']}. "
            f"NO_PRICE: {counts['NO_PRICE']}. Outside your price rules: {counts['WITHHELD']}."]
    if refused:
        out.append("Not logged, so not shown: " + ", ".join(f"{n} {k}" for k, n in sorted(refused.items())) + ".")
    return "\n".join(out) + "\n"


def run(rows, *, sport, engine, book, log, n=20_000, seed=7, inputs=None, now=None, settlers=None):
    """Price, log and describe one board. Returns {"card", "receipt", "log"}; writes only the log."""
    now = now or datetime.now(timezone.utc)
    engine = engines.load(engine, sport) if isinstance(engine, str) else engine
    if any(r.get("sport") != sport for r in rows):
        raise Blocked("BOARD_ROW_OF_ANOTHER_SPORT")
    L.book_name(book)
    rows = [dict(r) for r in rows]
    for r in rows:
        if r.get("player") and not r.get("player_id") and engine.resolve_player:
            r["player_id"] = engine.resolve_player(r) or ""
    evs = events(rows, now)
    draws, why = simulate(engine, evs, sport, n=n, seed=seed, inputs=inputs)
    settlers = {sport: engine.settler} if engine.settler else None
    out = B.price_board(draws, rows, settlers=settlers)
    counts, reasons = out["counts"], reason_counts(out["rows"])
    sources = sorted({r["source_sha256"] for r in rows})
    candidates = log_rows(rows, out["rows"], draws, engine, book)
    hypothetical = [risk.position(draws[d["event_id"]], rows[d["row"]], d["side"], settlers=settlers)
                    for d in best_plays([{**c, "pick_id": f"{c['row']}|{c['side']}"} for c in candidates])[0]]
    port = risk.portfolio(hypothetical, n=20_000)
    book_risk = {k: port.get(k) for k in ("positions", "expected_model", "sd", "sd_if_independent", "independent_bet_equivalent",
                                          "p_loss", "value_at_risk", "expected_shortfall", "worst_case", "cap_flags")}
    meta = {"lane": LANE, "sport": sport, "engine": engine.name, "synthetic": engine.synthetic,
            "source_sha256": sources[0] if len(sources) == 1 else _sha("".join(sources).encode()), "sources": sources,
            "denominator": len(rows), "counts": counts, "reasons": reasons}
    logged = L.log_board(log, candidates, {**meta, "risk_if_1u_each_play": book_risk}, now=now)
    refused = Counter(r["reason"] for r in logged["refused"])
    receipt = {"schema": "sportsedge-sim-board-receipt-v1", "status": STATUS, **meta, "made_utc": L._iso(now), "n_draws": n, "seed": seed,
               "official_model_weight": B.OFFICIAL_MODEL_WEIGHT, "official_counted": 0, "approved_stake_u": 0,
               "events": [{"event": k, "start_utc": None if isinstance(e, str) else e["start_utc"], "state": "SIMULATED" if k in draws else "NO_MODEL",
                           "reason": why.get(k), **({"projection": projection(draws[k]), "draws_sha256": draws[k].digest(), "inputs_sha256":
                           draws[k].inputs_sha256, "model_version": draws[k].model_version, "model_asof_utc": draws[k].asof_utc} if k in draws else {})}
                          for k, e in sorted(evs.items())],
               "log": {"rows": logged["rows"], "head_sha256": logged["head_sha256"], "forecasts_added": logged["forecasts_added"],
                       "forecasts_already_logged": logged["forecasts_already_logged"], "refused": dict(sorted(refused.items()))}}
    return {"card": card(sport, engine, now, evs, draws, why, logged["accepted"], counts, refused), "receipt": receipt, "log": logged}


def _write(folder, name, text):
    path = private_file(folder / name, name.upper(), required=False)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sport", required=True, choices=SPORTS)
    p.add_argument("--engine", required=True, choices=sorted(engines.ENGINES))
    p.add_argument("--board", required=True, type=Path)
    p.add_argument("--props", type=Path)
    p.add_argument("--starts", type=Path)
    p.add_argument("--captured-utc", default="")
    p.add_argument("--book", required=True, help="the sportsbook the board was read from")
    p.add_argument("--log", required=True, type=Path, help="private SQLite log outside the repo")
    p.add_argument("--out", required=True, type=Path, help="new private folder outside the repo")
    p.add_argument("--inputs", type=Path, help="passed to the engine unread")
    p.add_argument("--n", type=int, default=20_000)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args(argv)
    try:
        if not a.out.exists():
            private_file(a.out, "OUTPUT", required=False).mkdir(mode=0o700)
        private_file(a.out / "x", "OUTPUT", required=False)
        if any(a.out.iterdir()):
            raise Blocked("OUTPUT_FOLDER_NOT_EMPTY")
        rows = load_board(a.sport, a.board.read_bytes(), a.props.read_bytes() if a.props else None,
                          starts=json.loads(a.starts.read_text()) if a.starts else None, captured_utc=a.captured_utc)
        out = run(rows, sport=a.sport, engine=a.engine, book=a.book, log=a.log, n=a.n, seed=a.seed, inputs=a.inputs)
        _write(a.out, "card.txt", out["card"])
        _write(a.out, "receipt.json", json.dumps(out["receipt"], indent=1, allow_nan=False) + "\n")
    except (Blocked, L.Refused, ValueError, OSError) as e:
        print("BLOCKED:" + str(e)[:200])
        return 2
    print(json.dumps({"status": STATUS, "lane": LANE, "counts": out["receipt"]["counts"], "log": out["receipt"]["log"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
