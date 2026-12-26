#!/usr/bin/env python3
"""Grade frozen CFB RUN IT card rows (PAPER / 0u) and evaluate them against the same-time market.

Appends one GAME_GRADED entry per frozen row (losses and pushes kept) to the existing
hash-chained cfb_ledger, keyed by (card_sha256, row_index). Frozen rows are never edited.
Results come only from CFBD finals matched by the exact CFBD game ID; props only from CFBD
per-game player stats matched by the exact CFBD playerId. Anything that cannot be graded from
those sources is recorded UNGRADED with a reason, never guessed.
"""
from __future__ import annotations
import argparse, json, math, os, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from models.cfb import cfb_ledger as ledger            # noqa: E402

STAT = {"rush_yds": ("rushing", "YDS"), "pass_yds": ("passing", "YDS"),
        "rec_yds": ("receiving", "YDS"), "receptions": ("receiving", "REC")}

NON_FINAL_STATUSES = frozenset({"postponed", "cancelled", "canceled", "suspended", "abandoned"})


def _valid_score(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v >= 0


def _valid_line(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def dec(am):
    if isinstance(am, bool) or am is None:
        raise ValueError("ODDS_INVALID")
    try:
        am = float(am)
    except (TypeError, ValueError):
        raise ValueError("ODDS_INVALID") from None
    if not math.isfinite(am) or abs(am) < 100:
        raise ValueError("ODDS_INVALID")
    return 1 + (am / 100 if am > 0 else 100 / -am)

def _american_profit(am):
    """Profit on a 1u win, or None when the price is not American odds."""
    if isinstance(am, bool) or not isinstance(am, (int, float)) or not math.isfinite(am):
        return None
    if am >= 100:
        return am / 100
    if am <= -100:
        return 100 / -am
    return None

def player_stats(players_payload):
    """CFBD /games/players -> {(game_id, playerId): {"rushing.YDS": v, ...}}."""
    out = {}
    for g in players_payload or []:
        gid = str(g.get("id"))
        for t in g.get("teams", []):
            for cat in t.get("categories", []):
                for typ in cat.get("types", []):
                    for a in typ.get("athletes", []):
                        try: v = float(a.get("stat"))
                        except (TypeError, ValueError): continue
                        out.setdefault((gid, str(a.get("id"))), {})[f"{cat.get('name')}.{typ.get('name')}"] = v
    return out

_SIDE = re.compile(r"(?:^|\s)(Over|Under)\s+-?\d+(?:\.\d+)?\s*$")

def _ou(pick, value, line):
    """(result, reason). Side is the trailing 'Over|Under <line>' token only."""
    mt = _SIDE.search(pick or "")
    if not mt: return None, "PICK_SIDE_UNPARSED"
    if value == line: return "P", None
    return ("W" if (value > line) == (mt.group(1) == "Over") else "L"), None

def _half_scores(g):
    hl, al = g.get("homeLineScores"), g.get("awayLineScores")
    if not isinstance(hl, list) or not isinstance(al, list) or len(hl) < 2 or len(al) < 2:
        return None
    if not all(_valid_score(x) for x in hl[:2]) or not all(_valid_score(x) for x in al[:2]):
        return None
    return sum(hl[:2]), sum(al[:2])


def result(row, g, pstats):
    """W / L / P, or (None, reason)."""
    status = str(g.get("status") or "").strip().lower()
    if status in NON_FINAL_STATUSES:
        return None, "GAME_POSTPONED_OR_CANCELLED"
    H, A = g["homeTeam"], g["awayTeam"]; hp, ap = g.get("homePoints"), g.get("awayPoints")
    if hp is None or ap is None or not g.get("completed"): return None, "NO_FINAL"
    if not (_valid_score(hp) and _valid_score(ap)): return None, "SCORE_INVALID"
    if hp == ap: return None, "TIED_FINAL_IMPOSSIBLE"
    m, pick = row.get("market") or "", row.get("pick") or ""
    if m == "ML":
        if pick not in (H, A): return None, "PICK_TEAM_UNMATCHED"
        if hp == ap: return "P", None
        return ("W" if (pick == H) == (hp > ap) else "L"), None
    if m in ("Spread", "1H Spread", "Alt Spread"):
        if m == "1H Spread":
            hs = _half_scores(g)
            if hs is None: return None, "NO_HALF_SCORES"
            hp, ap = hs
        if " " not in pick: return None, "PICK_UNPARSED"
        team, raw_line = pick.rsplit(" ", 1)
        line = _valid_line(raw_line)
        if line is None: return None, "LINE_INVALID"
        mg = (hp - ap) if team == H else (ap - hp) if team == A else None
        if mg is None: return None, "PICK_TEAM_UNMATCHED"
        return ("P" if mg + line == 0 else "W" if mg + line > 0 else "L"), None
    if m in ("Total", "Alt Total"):
        line = _valid_line(row.get("line"))
        if line is None: return None, "LINE_INVALID"
        return _ou(pick, hp + ap, line)
    if m == "1H Total":
        hs = _half_scores(g)
        if hs is None: return None, "NO_HALF_SCORES"
        line = _valid_line(row.get("line"))
        if line is None: return None, "LINE_INVALID"
        return _ou(pick, hs[0] + hs[1], line)
    if m.endswith(" TT"):
        team = m[:-3]
        pts = hp if team == H else ap if team == A else None
        if pts is None: return None, "TT_TEAM_UNMATCHED"
        line = _valid_line(row.get("line"))
        if line is None: return None, "LINE_INVALID"
        return _ou(pick, pts, line)
    if m.startswith("Prop "):
        mk = m[5:]; pid = row.get("player_id")
        if not pid: return None, "PROP_NO_PROVIDER_ID"
        st = pstats.get((str(g["id"]), str(pid)))
        if st is None: return None, "PROP_PLAYER_NO_GAME_STATS"
        cat, typ = STAT.get(mk, (None, None))
        v = st.get(f"{cat}.{typ}")
        if v is None: return None, "PROP_STAT_MISSING"
        line = _valid_line(row.get("line"))
        if line is None: return None, "LINE_INVALID"
        return _ou(pick, v, line)
    return None, "MARKET_UNSUPPORTED"

SEASON_TYPES = ("regular", "postseason")


def finals_query(season, week, season_type):
    """CFBD /games query for one grading run. Bowls are seasonType=postseason (CFBD week 1)."""
    if season_type not in SEASON_TYPES:
        raise ValueError("SEASON_TYPE_INVALID")
    return {"year": str(int(season)), "week": str(int(week)), "seasonType": season_type}


def grade(ledger_path, finals, players_payload, receipts, now=None, second_source=None):
    entries = ledger.verify(ledger_path)
    done = {(e.get("card_sha256"), e.get("row_index")) for e in entries
            if e.get("type") == "GAME_GRADED" and e.get("source") == "cfb_run_it"}
    by_id = defaultdict(list)
    for g in finals: by_id[str(g.get("id"))].append(g)
    pstats = player_stats(players_payload)
    census = Counter()
    for e in entries:
        if e.get("type") != "CARD_FROZEN" or e.get("source") != "cfb_run_it": continue
        for i, r in enumerate(e["rows"]):
            if (e["card_sha256"], i) in done: census["already_graded"] += 1; continue
            gs = by_id.get(str(r.get("cfbd_game_id")), [])
            if len(gs) != 1: census["pending_or_ambiguous_final"] += 1; continue
            teams = (gs[0].get("homeTeam"), gs[0].get("awayTeam"))
            if any(not isinstance(team, str) or not team.strip() for team in teams):
                census["pending_final_identity"] += 1
                continue
            res, why = result(r, gs[0], pstats)
            if res is None and why == "NO_FINAL": census["pending_no_final"] += 1; continue
            if res in ("W", "L", "P") and second_source is None:
                census["held:SECOND_SOURCE_NOT_SUPPLIED"] += 1
                continue
            if second_source is not None:   # docs/MODEL_STANDARD.md item 5: held, never graded on one source
                verdict = "SECOND_SOURCE_NO_START_TIME"
                if gs[0].get("startDate") and isinstance(gs[0].get("homePoints"), (int, float)):
                    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
                    import second_source as SS
                    from datetime import datetime
                    tip = datetime.fromisoformat(str(gs[0]["startDate"]).replace("Z", "+00:00"))
                    verdict, _ = SS.confirm(int(gs[0]["homePoints"]), int(gs[0]["awayPoints"]), tip, second_source)
                if verdict != "SECOND_SOURCE_AGREES":
                    census["held:" + verdict] += 1; continue
                census["second_source_confirmed"] += 1
            if res in ("W", "L", "P") and _american_profit(r.get("odds")) is None:
                census["held:INVALID_ODDS"] += 1
                continue
            units = None
            if res in ("W", "L", "P"):
                try:
                    d_odds = dec(r.get("odds"))
                except ValueError:
                    res, why, units = None, "ODDS_INVALID", None
                else:
                    if res == "W": units = d_odds - 1
                    elif res == "L": units = -1.0
                    elif res == "P": units = 0.0
            ledger.append(ledger_path, {
                "type": "GAME_GRADED", "source": "cfb_run_it", "card_sha256": e["card_sha256"], "row_index": i,
                "game_id": str(r["cfbd_game_id"]), "market": r["market"], "pick": r["pick"], "line": r.get("line"),
                "odds": r["odds"], "p_model": r["p_model"], "p_market": r["p_market"], "p_blend": r["p_blend"],
                "result": res, "ungraded_reason": why, "paper_units_1u": units,
                "final": {"home": gs[0]["homeTeam"], "away": gs[0]["awayTeam"],
                          "home_points": gs[0].get("homePoints"), "away_points": gs[0].get("awayPoints")},
                "source_receipts": receipts,
                **{k: r[k] for k in ("market_home_ml_p", "mid_favourite_ml_band") if k in r}}, now=now)
            census["graded" if res else "ungraded:" + why] += 1
    return dict(census)

def _ll(p, y):
    p = min(1 - 1e-9, max(1e-9, p)); return -math.log(p if y else 1 - p)

def evaluate(ledger_path):
    g = [e for e in ledger.verify(ledger_path) if e.get("type") == "GAME_GRADED" and e.get("source") == "cfb_run_it"]
    dec_ = [e for e in g if e["result"] in ("W", "L")]
    def block(rows):
        if not rows: return {"n": 0}
        y = [1 if e["result"] == "W" else 0 for e in rows]
        return {"n": len(rows), "wins": sum(y), "hit_rate": mean(y),
                "paper_units": round(sum(e["paper_units_1u"] for e in rows), 3),
                "roi": round(sum(e["paper_units_1u"] for e in rows) / len(rows), 4),
                "brier": {k: round(mean((e[k] - yy) ** 2 for e, yy in zip(rows, y)), 4) for k in ("p_model", "p_blend", "p_market")},
                "log_loss": {k: round(mean(_ll(e[k], yy) for e, yy in zip(rows, y)), 4) for k in ("p_model", "p_blend", "p_market")}}
    fam = defaultdict(list)
    for e in dec_: fam["Prop" if e["market"].startswith("Prop") else e["market"]].append(e)
    return {"label": "PAPER_0U_GRADED_RESULTS", "graded_rows": len(g), "pushes": sum(e["result"] == "P" for e in g),
            "ungraded": dict(Counter(e["ungraded_reason"] for e in g if e["result"] is None)),
            "all_decided": block(dec_), "by_market": {k: block(v) for k, v in sorted(fam.items())},
            "forward_mid_favourite_ml": block([e for e in dec_ if e["market"] == "ML" and e.get("mid_favourite_ml_band") is True]),
            "note": "Brier/log loss compare the frozen probabilities with the same-time market probability on the "
                    "plays the card selected; lower is better. Selection bias: only +EV-flagged rows are graded."}

def _espn(paths):
    if not paths:
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
    import second_source as SS
    return SS.espn_events([Path(p).read_bytes() for p in paths])


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--ledger", required=True); a.add_argument("--finals"); a.add_argument("--players")
    a.add_argument("--receipts"); a.add_argument("--report", required=True)
    a.add_argument("--espn-scoreboard", action="append", default=[],
                   help="original ESPN CFB scoreboard bytes: finals grade only when ESPN confirms")
    x = a.parse_args(argv)
    try:
        census = {}
        if x.finals:
            census = grade(x.ledger, json.loads(Path(x.finals).read_bytes()),
                           json.loads(Path(x.players).read_bytes()) if x.players else [],
                           json.loads(Path(x.receipts).read_text()) if x.receipts else [],
                           second_source=_espn(x.espn_scoreboard))
        rep = {"census": census, **evaluate(x.ledger)}
    except (ledger.LedgerRefused, ValueError, KeyError) as e:
        print(f"BLOCKED {type(e).__name__}: {e}", file=sys.stderr); return 2
    Path(x.report).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps(rep, indent=1, sort_keys=True)); return 0

if __name__ == "__main__":
    raise SystemExit(main())
