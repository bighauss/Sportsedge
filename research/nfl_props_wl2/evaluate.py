"""WL2 scorer (PREREG_WL2.md): DIAGNOSTIC mode on burned captures, FORWARD mode on Week 16+.

python -m research.nfl_props_wl2.evaluate <mode> --nflverse DIR --params params.json
       [--rows nfl_prop_rows.json] [--csv cap.csv ...] [--dk-raw dk_raw_LOCAL.json ...]
       [--starters starters.json] [--outs outs.json] [--freeze-utc ISO] [--out rows_LOCAL.json]

Prints aggregates only. Per-row output (it holds prices) is written only to --out, which must be
a *_LOCAL* path outside the repository. PAPER / 0u; no edge claim.
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from research.nfl_props_wl1.score import name_match, summarize
from research.nfl_props_wl2 import fit as F
from research.nfl_props_wl2 import model as M
from research.nfl_usage_props.opportunity_pool import PoolError

W_BLEND = 0.25
MIN_PROPS = 300
CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
ODDS_API = {"player_receptions": "Receptions", "player_reception_yds": "Receiving Yards",
            "player_rush_yds": "Rushing Yards", "player_rush_reception_yds": "Rush + Rec Yards",
            "player_pass_yds": "Passing Yards", "player_pass_attempts": "Pass Attempts",
            "player_pass_completions": "Completions", "player_pass_tds": "Passing TDs"}
MARKETS = set(M.PRIMARY) | set(M.QB_MARKETS)


def implied(o):
    o = float(o)
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def novig(over, under):
    a, b = implied(over), implied(under)
    return a / (a + b)


def kickoff(s):
    return datetime.fromisoformat(f'{s["gameday"]}T{s["gametime"]}').replace(tzinfo=ET).astimezone(timezone.utc)


def find_game(sched, season, team, day):
    """The team's REG game with gameday in [day-1, day+3] (capture day is CT-local)."""
    hits = []
    for w in range(1, 19):
        s = sched.get((season, w, team))
        if s:
            g = datetime.fromisoformat(s["gameday"]).date()
            if day - timedelta(days=1) <= g <= day + timedelta(days=3):
                hits.append((g, w, s))
    return min(hits, key=lambda h: h[0])[1:] if hits else None


def from_csv(path):
    """Screenshot-built capture CSV (player,team,game,market,line,over_price,under_price,capture_time_ct)."""
    day = datetime.strptime(re.search(r"(20\d{6})", Path(path).name).group(1), "%Y%m%d").date()
    out = []
    with Path(path).open(encoding="utf8", newline="") as f:
        for i, x in enumerate(csv.DictReader(f)):
            t = x.get("capture_time_ct") or ""
            ts = (datetime.combine(day, datetime.strptime(t, "%I:%M %p").time()).replace(tzinfo=CT)
                  .astimezone(timezone.utc)) if t else None
            out.append(dict(src=Path(path).name, order=(str(day), ts.isoformat() if ts else "", i), day=day, ts=ts,
                            player=x["player"], team=x["team"], game=x["game"], market=x["market"],
                            line=x["line"], over=x["over_price"], under=x["under_price"],
                            book=x.get("book") or "DK"))
    return out


def from_rows_json(path):
    """WL1-era private nfl_prop_rows.json (capture name carries the day; no clock time)."""
    out = []
    for i, x in enumerate(json.loads(Path(path).read_text())):
        day = datetime.strptime(re.search(r"(20\d{6})", x["capture"]).group(1), "%Y%m%d").date()
        out.append(dict(src=x["capture"], order=(str(day), "", i), day=day, ts=None, player=x["player"],
                        team=x["team"], game=x["game"], market=x["market"], line=x["line"],
                        over=x["over"], under=x["under"], book="DK"))
    return out


def from_dk_raw(path):
    """The Odds API event-odds JSON for bookmaker draftkings; capture time from the receipt beside it."""
    p = Path(path)
    rec = json.loads((p.parent / "dk_raw_receipt.json").read_text())
    ts = datetime.fromisoformat(rec["captured_utc"].replace("Z", "+00:00"))
    d = json.loads(p.read_text())
    out = []
    for b in d.get("bookmakers", []):
        if b["key"] != "draftkings":
            continue
        for m in b["markets"]:
            if m["key"] not in ODDS_API:
                continue
            by = defaultdict(dict)
            for o in m["outcomes"]:
                by[o.get("description"), o.get("point")][o["name"]] = o["price"]
            for (pl, line), s in by.items():
                out.append(dict(src=p.name, order=(ts.isoformat(), ts.isoformat(), 0), day=ts.astimezone(CT).date(),
                                ts=ts, player=pl, team="", game=f'{d["away_team"]} @ {d["home_team"]}',
                                market=ODDS_API[m["key"]], line=line, over=s.get("Over"), under=s.get("Under"),
                                book="DK"))
    return out


def game_teams(game, team):
    toks = [t.split()[0] for t in game.split("@")]
    return [t for t in dict.fromkeys([team] + toks) if t]


def evaluate(props, rows, sched, params, *, season=2026, variant="BASE", outs_mode="oracle",
             starters=None, outs=None, freeze_utc=None):
    """Score props. outs_mode: 'oracle' (DIAGNOSTIC: absent from box), 'given' (pregame file), 'none'."""
    by_team, by_season = M.index(rows)
    counts, cache, best = Counter(), {}, {}
    for x in props:
        if x["market"] not in MARKETS:
            counts["not_in_scope"] += 1
            continue
        if x["book"] not in ("DK", "DraftKings") or x["over"] in (None, "") or x["under"] in (None, "") or x["line"] in (None, ""):
            counts["not_two_sided"] += 1
            continue
        cands = []
        for t in game_teams(x["game"], x["team"]):
            g = find_game(sched, season, t, x["day"])
            if g:
                cands.append((t, *g))
        if not cands:
            counts["NO_GAME"] += 1
            continue
        week, s0 = cands[0][1], cands[0][2]
        ko = kickoff(s0)
        if x["ts"] is not None and x["ts"] >= ko:
            counts["captured_after_kickoff"] += 1
            continue
        if freeze_utc is not None and x["ts"] is None:
            counts["no_capture_time"] += 1
            continue
        if freeze_utc is not None and ko <= freeze_utc:  # PREREG_WL2: game kickoff after the freeze commit
            counts["before_freeze"] += 1
            continue
        key = (s0["game"], re.sub(r"[^a-z]", "", x["player"].lower()), x["market"])
        if key not in best or x["order"] > best[key][0]["order"]:
            best[key] = (x, cands, week)
        counts["captures_kept_or_superseded"] += 1
    out = []
    for key, (x, cands, week) in sorted(best.items()):
        hits = []
        for team, _, s in cands:
            ck = (team, week)
            if ck not in cache:
                actual = {r["pid"]: r for r in by_team[season, team].get(week, [])}
                starter = (starters or {}).get(team) or s["starter"]
                tv = M.team_volume(by_team, team, (season, week))
                if outs_mode == "oracle" and tv:
                    o = {r["pid"] for g in tv[0][-3:] for r in g if r["pid"] not in actual}
                elif outs_mode == "given":
                    o = set((outs or {}).get(team, ()))
                else:
                    o = set()
                gt = (s["margin"], s["total"]) if variant == "GT" and s["margin"] is not None else None
                try:
                    proj = M.project(by_team, by_season, team, (season, week), starter, outs=o, params=params,
                                     gt=gt)[0] if starter else None
                except PoolError as e:
                    proj = None
                    counts["POOL_" + str(e)] += 1
                cache[ck] = (proj, actual, starter, s)
            proj, actual, starter, s = cache[ck]
            for pid, v in (proj or {}).items():
                if name_match(x["player"], v["name"]):
                    hits.append((pid, v, actual, starter, s))
        if len(hits) != 1:
            counts["NO_MATCH" if not hits else "AMBIGUOUS"] += 1
            continue
        pid, v, actual, starter, s = hits[0]
        mk = x["market"]
        if mk not in v["means"]:
            counts["NOT_PROJECTED_" + ("NOT_STARTER" if mk in M.QB_MARKETS else "")] += 1
            continue
        if pid not in actual:
            counts["DNP_EXCLUDED"] += 1
            continue
        line = float(x["line"])
        a = F.STAT[mk](actual[pid])
        if a == line:
            counts["PUSH_EXCLUDED"] += 1
            continue
        mu = v["means"][mk]
        pm = M.p_over(mk, mu, line, params)
        q = novig(x["over"], x["under"])
        counts["included"] += 1
        out.append(dict(game=s["game"], market=mk, player=x["player"], line=line, over=str(x["over"]),
                        under=str(x["under"]), p_model=pm, mu=mu, p_market=q,
                        p_blend=W_BLEND * pm + (1 - W_BLEND) * q, y=1.0 if a > line else 0.0, src=x["src"],
                        set="PRIMARY" if mk in M.PRIMARY else "QB"))
    return counts, out


def report(out, label):
    res = {}
    for name in ("PRIMARY", "QB"):
        sub = [r for r in out if r["set"] == name]
        if not sub:
            res[name] = dict(n_rows=0)
            continue
        s = summarize(sub)
        if name == "PRIMARY":
            s["primary"]["verdict"] = ("PASS" if s["primary"]["ci95"][1] < 0 and len(sub) >= MIN_PROPS
                                       else "INCONCLUSIVE_N_BELOW_300" if len(sub) < MIN_PROPS else "FAIL")
        mean = lambda k: sum(r[k] for r in sub) / len(sub)
        s["calibration"] = dict(mean_p_model=round(mean("p_model"), 4), mean_p_market=round(mean("p_market"), 4),
                                freq_over=round(mean("y"), 4),
                                mean_mu_over_line=round(sum(r["mu"] / r["line"] for r in sub) / len(sub), 4))
        res[name] = s
    return dict(label=label, **res)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("DIAGNOSTIC", "FORWARD"))
    ap.add_argument("--nflverse", required=True); ap.add_argument("--params", required=True)
    ap.add_argument("--rows", nargs="*", default=[]); ap.add_argument("--csv", nargs="*", default=[])
    ap.add_argument("--dk-raw", nargs="*", default=[]); ap.add_argument("--starters"); ap.add_argument("--outs")
    ap.add_argument("--freeze-utc"); ap.add_argument("--variant", default="BASE", choices=("BASE", "GT"))
    ap.add_argument("--outs-mode", default=None, choices=("oracle", "given", "none"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.out and "_LOCAL" not in Path(a.out).name:
        sys.exit("--out must be a *_LOCAL* file (it holds prices)")
    if a.mode == "FORWARD" and not a.freeze_utc:
        sys.exit("FORWARD needs --freeze-utc")
    outs_mode = a.outs_mode or ("oracle" if a.mode == "DIAGNOSTIC" else "given" if a.outs else "none")
    if a.mode == "FORWARD" and outs_mode == "oracle":
        sys.exit("oracle outs use the game's box score: DIAGNOSTIC only")
    props = [p for f in a.rows for p in from_rows_json(f)] + [p for f in a.csv for p in from_csv(f)] + \
            [p for f in a.dk_raw for p in from_dk_raw(f)]
    nv = Path(a.nflverse)
    rows = M.load([nv / "stats_player_week_2026.csv"])
    sched = F.schedule(nv / "games.csv")
    params = json.loads(Path(a.params).read_text())
    load = lambda p: json.loads(Path(p).read_text()) if p else None
    fz = datetime.fromisoformat(a.freeze_utc.replace("Z", "+00:00")) if a.freeze_utc else None
    counts, out = evaluate(props, rows, sched, params, variant=a.variant, outs_mode=outs_mode,
                           starters=load(a.starters), outs=load(a.outs), freeze_utc=fz)
    label = ("DIAGNOSTIC_BURNED_ROWS_NOT_EVIDENCE" if a.mode == "DIAGNOSTIC" else "WL2_FORWARD") + \
            f"_{a.variant}_outs-{outs_mode}_PAPER_0U"
    res = dict(report(out, label), counts=dict(counts))
    if a.out:
        Path(a.out).write_text(json.dumps(dict(res, rows=out), indent=1))
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    main()
