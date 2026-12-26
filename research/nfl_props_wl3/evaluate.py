"""WL3 scorer (PREREG_WL3.md): DIAGNOSTIC mode on burned captures, FORWARD mode on eligible games,
HOLM mode for the two-test family (WL2, WL3).

python -m research.nfl_props_wl3.evaluate DIAGNOSTIC|FORWARD --nflverse DIR [--params params.json]
       [--rows nfl_prop_rows.json] [--csv cap.csv ...] [--dk-raw dk_raw_LOCAL.json ...]
       [--starters starters.json] [--outs outs.json] [--freeze-utc ISO] [--out rows_LOCAL.json]
python -m research.nfl_props_wl3.evaluate HOLM --wl2-rows wl2_LOCAL.json --wl3-rows wl3_LOCAL.json

Capture parsing, the one-capture rule, kickoff/freeze eligibility, no-vig and the summary are WL2's
(imported read-only). Prints aggregates only; per-row output holds prices and goes only to a *_LOCAL*
path outside the repository. PAPER / 0u; no edge claim.
"""
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.nfl_props_wl1.score import ll, name_match
from research.nfl_props_wl2 import evaluate as E2
from research.nfl_props_wl3 import fit as F
from research.nfl_props_wl3 import model as M
from research.nfl_usage_props.opportunity_pool import PoolError

W_BLEND, MIN_PROPS, SEED, BOOT, ALPHA = 0.25, 300, 20261226, 10000, 0.025  # ALPHA: one-sided family level
MARKETS = E2.MARKETS


def evaluate(props, rows, sched, params, *, season=2026, outs_mode="oracle", starters=None, outs=None,
             freeze_utc=None):
    """Score props. outs_mode: 'oracle' (DIAGNOSTIC: absent from box), 'given' (pregame file), 'none'."""
    D = M.Data(rows)
    counts, cache, best = Counter(), {}, {}
    for x in props:
        if x["market"] not in MARKETS:
            counts["not_in_scope"] += 1
            continue
        if x["book"] not in ("DK", "DraftKings") or x["over"] in (None, "") or x["under"] in (None, "") \
                or x["line"] in (None, ""):
            counts["not_two_sided"] += 1
            continue
        cands = []
        for t in E2.game_teams(x["game"], x["team"]):
            g = E2.find_game(sched, season, t, x["day"])
            if g:
                cands.append((t, *g))
        if not cands:
            counts["NO_GAME"] += 1
            continue
        week, s0 = cands[0][1], cands[0][2]
        ko = E2.kickoff(s0)
        if x["ts"] is not None and x["ts"] >= ko:
            counts["captured_after_kickoff"] += 1
            continue
        if freeze_utc is not None and x["ts"] is None:
            counts["no_capture_time"] += 1
            continue
        if freeze_utc is not None and ko <= freeze_utc:  # PREREG_WL3: kickoff after the freeze commit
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
                actual = {r["pid"]: r for r in D.by_team[season, team].get(week, [])}
                starter = (starters or {}).get(team) or s["starter"]
                if outs_mode == "oracle" and len(D.team_weeks(team, (season, week))) >= M.MIN_TEAM_GAMES:
                    o = F.roster(D, team, (season, week), actual)[1]
                elif outs_mode == "given":
                    o = set((outs or {}).get(team, ()))
                else:
                    o = set()
                try:
                    proj = M.project(D, team, (season, week), starter, outs=o, params=params,
                                     opp=s.get("opp"))[0] if starter else None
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
        mk3 = M.QB_RUSH if (pid == starter and mk == "Rushing Yards") else mk
        if mk3 not in v["means"]:
            counts["NOT_PROJECTED_" + ("NOT_STARTER" if mk in M.QB_MARKETS else "")] += 1
            continue
        if pid not in actual:
            counts["DNP_EXCLUDED"] += 1
            continue
        line = float(x["line"])
        a = F.STAT[mk3](actual[pid])
        if a == line:
            counts["PUSH_EXCLUDED"] += 1
            continue
        mu = v["means"][mk3]
        pm = M.p_over(mk3, mu, line, params)
        q = E2.novig(x["over"], x["under"])
        counts["included"] += 1
        out.append(dict(game=s["game"], market=mk, player=x["player"], line=line, over=str(x["over"]),
                        under=str(x["under"]), p_model=pm, mu=mu, p_market=q,
                        p_blend=W_BLEND * pm + (1 - W_BLEND) * q, y=1.0 if a > line else 0.0, src=x["src"],
                        set="PRIMARY" if mk in M.PRIMARY else "QB", qb_rush=mk3 == M.QB_RUSH))
    return counts, out


def p_one_sided(rows):
    """Bootstrap one-sided p: share of game resamples with mean(ll blend - ll DK) >= 0 (seeded as WL1/WL2)."""
    games = sorted({r["game"] for r in rows})
    gi = {g: i for i, g in enumerate(games)}
    d, n = np.zeros(len(games)), np.zeros(len(games))
    for r in rows:
        d[gi[r["game"]]] += ll(r["p_blend"], r["y"]) - ll(r["p_market"], r["y"]); n[gi[r["game"]]] += 1
    idx = np.random.default_rng(SEED).integers(0, len(games), (BOOT, len(games)))
    return float((d[idx].sum(1) / n[idx].sum(1) >= 0).mean())


def holm(results):
    """results: {name: (p, n, ci_hi)}. Holm step-down at one-sided ALPHA over the family; a test also
    needs its own n >= 300 and upper CI < 0 (the WL2/WL3 PASS rule)."""
    order = sorted(results, key=lambda k: results[k][0])
    out, alive = {}, True
    for i, name in enumerate(order):
        p, n, hi = results[name]
        thr = ALPHA / (len(order) - i)
        ok = alive and p < thr and n >= MIN_PROPS and hi < 0
        alive = alive and p < thr
        out[name] = dict(p_one_sided=p, holm_threshold=thr, n=n, ci95_hi=hi,
                         verdict="PASS_HOLM" if ok else "INCONCLUSIVE_N_BELOW_300" if n < MIN_PROPS else "FAIL_HOLM")
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("DIAGNOSTIC", "FORWARD", "HOLM"))
    ap.add_argument("--nflverse"); ap.add_argument("--params", default=str(Path(__file__).with_name("params.json")))
    ap.add_argument("--rows", nargs="*", default=[]); ap.add_argument("--csv", nargs="*", default=[])
    ap.add_argument("--dk-raw", nargs="*", default=[]); ap.add_argument("--starters"); ap.add_argument("--outs")
    ap.add_argument("--freeze-utc"); ap.add_argument("--outs-mode", default=None, choices=("oracle", "given", "none"))
    ap.add_argument("--wl2-rows"); ap.add_argument("--wl3-rows"); ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.mode == "HOLM":
        res = {}
        for name, path in (("WL2", a.wl2_rows), ("WL3", a.wl3_rows)):
            rows = [r for r in json.loads(Path(path).read_text())["rows"] if r["set"] == "PRIMARY"]
            s = E2.summarize(rows) if rows else None
            res[name] = (p_one_sided(rows), len(rows), s["primary"]["ci95"][1]) if rows else (1.0, 0, 0.0)
        out = dict(label="WL2_WL3_HOLM_FAMILY_PAPER_0U", alpha_one_sided=ALPHA, tests=holm(res))
        print(json.dumps(out, indent=1))
        return out
    if a.out and "_LOCAL" not in Path(a.out).name:
        sys.exit("--out must be a *_LOCAL* file (it holds prices)")
    if a.mode == "FORWARD" and not a.freeze_utc:
        sys.exit("FORWARD needs --freeze-utc")
    outs_mode = a.outs_mode or ("oracle" if a.mode == "DIAGNOSTIC" else "given" if a.outs else "none")
    if a.mode == "FORWARD" and outs_mode == "oracle":
        sys.exit("oracle outs use the game's box score: DIAGNOSTIC only")
    props = [p for f in a.rows for p in E2.from_rows_json(f)] + [p for f in a.csv for p in E2.from_csv(f)] + \
            [p for f in a.dk_raw for p in E2.from_dk_raw(f)]
    nv = Path(a.nflverse)
    rows = M.load([nv / "stats_player_week_2026.csv"])
    sched = F.schedule(nv / "games.csv")
    params = json.loads(Path(a.params).read_text())
    load = lambda p: json.loads(Path(p).read_text()) if p else None
    fz = datetime.fromisoformat(a.freeze_utc.replace("Z", "+00:00")) if a.freeze_utc else None
    counts, out = evaluate(props, rows, sched, params, outs_mode=outs_mode, starters=load(a.starters),
                           outs=load(a.outs), freeze_utc=fz)
    label = ("DIAGNOSTIC_BURNED_ROWS_NOT_EVIDENCE" if a.mode == "DIAGNOSTIC" else "WL3_FORWARD") + \
            f"_outs-{outs_mode}_PAPER_0U"
    res = dict(E2.report(out, label), counts=dict(counts))
    if a.out:
        Path(a.out).write_text(json.dumps(dict(res, rows=out), indent=1))
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    main()
