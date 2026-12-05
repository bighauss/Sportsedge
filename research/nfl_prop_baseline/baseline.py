"""NFL player-prop MARKET BASELINE from two-sided DK captures. PAPER / 0u / NON_COUNTED. Research only.

Owner priority #57 c7439380846: NFL props have only been checked against trailing means; this is the market
yardstick any NFL prop model must beat on the same rows.

  grade  --capture CSV [--capture CSV ...] --espn-dir DIR --out JSON [--model JSON]
  For every captured two-sided player prop: no-vig P(over) by POWER_V1 (frozen v5 `devig_power`), the result from
  the ESPN game-summary box score, and exactly one status. With --model (a JSON list of
  {game, player, market, line, p_over}) the model is scored on the SAME graded rows, paired, with a
  game-clustered bootstrap CI on Brier(model) - Brier(market).

Rules (fixed here before any grading):
  * Two-sided only. One-sided or unpriced rows are NO_PRICE (counted, never imputed).
  * Over wins iff stat > line (half lines). Anytime TD: "over" = at least one rushing or receiving TD in the box
    (return/defensive TDs are not in these categories; stated, not imputed).
  * A player absent from every box category is UNRESOLVED_NOT_IN_BOX: never assumed 0 (ESPN omits active players
    with no stats, and inactive players void at DK). Counted and excluded.
  * Integer lines that land exactly are PUSH (excluded, counted).
"""
import argparse, hashlib, json, math, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import csv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied  # noqa: E402 (frozen, read-only)

SEED, REPS = 20261205, 2000
STAT = {"Passing Yards": ("passing", "YDS"), "Passing TDs": ("passing", "TD"),
        "Pass Attempts": ("passing", "ATT"), "Completions": ("passing", "C"),
        "Rushing Yards": ("rushing", "YDS"), "Receiving Yards": ("receiving", "YDS"), "Receptions": ("receiving", "REC"),
        "Rush + Rec Yards": None, "Anytime TD": None}


def pname(s):
    s = re.sub(r"[^a-z ]", "", (s or "").lower().replace("-", " ").replace(".", ""))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def box(summary_path):
    """ESPN summary -> {team_abbr, players: {pname: {(cat, label): float}}}."""
    d = json.loads(Path(summary_path).read_text())
    comp = d["header"]["competitions"][0]
    side = {c["homeAway"]: c["team"]["name"].lower() for c in comp["competitors"]}  # nickname, e.g. "jets"
    final = comp["status"]["type"].get("completed", False)
    players = defaultdict(dict)
    for t in d.get("boxscore", {}).get("players", []):
        for s in t["statistics"]:
            for a in s.get("athletes", []):
                k = pname(a["athlete"]["displayName"])
                for lab, v in zip(s["labels"], a["stats"]):
                    if lab == "C/ATT":
                        c, att = v.split("/")
                        players[k][(s["name"], "C")] = float(c); players[k][(s["name"], "ATT")] = float(att)
                    else:
                        try:
                            players[k][(s["name"], lab)] = float(v)
                        except ValueError:
                            pass
    return dict(home=side["home"], away=side["away"], final=final, players=players, sha256=sha(summary_path))


def stat_value(st, market):
    g = lambda c, l: st.get((c, l))
    if market == "Rush + Rec Yards":
        r, c = g("rushing", "YDS"), g("receiving", "YDS")
        return None if r is None and c is None else (r or 0.0) + (c or 0.0)
    if market == "Anytime TD":
        r, c = g("rushing", "TD"), g("receiving", "TD")
        return None if r is None and c is None else float((r or 0) + (c or 0) >= 1)
    cat, lab = STAT[market]
    v = g(cat, lab)
    if v is None and cat in ("rushing", "receiving"):
        return 0.0 if st else None  # player is in the box (other category) but recorded none here
    return v


def grade_rows(captures, espn_dir):
    games = {}
    for f in Path(espn_dir).glob("sum_*.json"):
        b = box(f)
        games[(b["away"], b["home"])] = b
    out = []
    for cap in captures:
        cs = sha(cap)
        for r in csv.DictReader(open(cap, encoding="utf-8-sig")):
            if not r.get("player", "").strip():
                continue
            rec = dict(capture=Path(cap).name, capture_sha256=cs, game=r["game"], player=r["player"], team=r["team"],
                       market=r["market"], line=r["line"], over=r["over_price"], under=r["under_price"])
            if r["market"] not in STAT:
                out.append(dict(rec, status="NO_MODEL_MARKET")); continue
            try:
                o, u = float(r["over_price"]), float(r["under_price"])
            except ValueError:
                out.append(dict(rec, status="NO_PRICE_NOT_TWO_SIDED")); continue
            pm, _ = devig_power(implied(o), implied(u))
            rec.update(p_market=round(pm, 5), overround=round(implied(o) + implied(u) - 1, 4))
            aw, hm = (x.split()[-1].lower() for x in r["game"].split(" @ "))  # "NY Jets @ MIA Dolphins"
            g = games.get((aw, hm))
            if g is None or not g["final"]:
                out.append(dict(rec, status="NO_FINAL")); continue
            rec["espn_sha256"] = g["sha256"]
            st = g["players"].get(pname(r["player"]))
            if not st:
                out.append(dict(rec, status="UNRESOLVED_NOT_IN_BOX")); continue
            v = stat_value(st, r["market"])
            if v is None:
                out.append(dict(rec, status="UNRESOLVED_STAT_MISSING")); continue
            if r["market"] == "Anytime TD":
                y = v
            else:
                line = float(r["line"])
                if v == line:
                    out.append(dict(rec, actual=v, status="PUSH")); continue
                y = 1.0 if v > line else 0.0
            out.append(dict(rec, actual=v, y=y, status="GRADED"))
    return out


def _brier(rows, k):
    return sum((x[k] - x["y"]) ** 2 for x in rows) / len(rows)


def _ll(rows, k):
    return -sum(math.log(min(max(x[k] if x["y"] else 1 - x[k], 1e-6), 1)) for x in rows) / len(rows)


def _boot_diff(rows, a, b):
    by = defaultdict(list)
    for x in rows:
        by[x["game"]].append(x)
    keys = sorted(by); rng = random.Random(SEED); st = []
    for _ in range(REPS):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(_brier(pool, a) - _brier(pool, b))
    st.sort()
    return [round(st[int(0.025 * REPS)], 5), round(st[int(0.975 * REPS) - 1], 5)]


def report(rows, model=None):
    g = [x for x in rows if x["status"] == "GRADED"]
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", counts=dict(Counter(x["status"] for x in rows)),
               graded=len(g), games=len({x["game"] for x in g}))
    if not g:
        return res
    res["market"] = dict(brier=round(_brier(g, "p_market"), 5), logloss=round(_ll(g, "p_market"), 5),
                         mean_p_over=round(sum(x["p_market"] for x in g) / len(g), 4),
                         over_rate=round(sum(x["y"] for x in g) / len(g), 4),
                         coin_flip_brier=round(sum((0.5 - x["y"]) ** 2 for x in g) / len(g), 5),
                         mean_overround=round(sum(x["overround"] for x in g) / len(g), 4))
    bins = defaultdict(list)
    for x in g:
        bins[min(int(x["p_market"] * 10), 9)].append(x)
    res["market_calibration"] = {f"{b/10:.1f}-{(b+1)/10:.1f}": dict(n=len(v), mean_p=round(sum(x["p_market"] for x in v) / len(v), 3),
                                                                   hit=round(sum(x["y"] for x in v) / len(v), 3))
                                 for b, v in sorted(bins.items())}
    res["by_market"] = {m: dict(n=len(v), brier=round(_brier(v, "p_market"), 4), over_rate=round(sum(x["y"] for x in v) / len(v), 3))
                        for m, v in sorted(defaultdict(list, {m: [x for x in g if x["market"] == m] for m in {x["market"] for x in g}}).items())}
    if model is not None:
        mp = {(m["game"], pname(m["player"]), m["market"], str(m["line"])): m["p_over"] for m in model}
        paired = [dict(x, p_model=mp[(x["game"], pname(x["player"]), x["market"], str(x["line"]))]) for x in g
                  if (x["game"], pname(x["player"]), x["market"], str(x["line"])) in mp]
        res["model_vs_market"] = dict(n=len(paired), unmatched_graded=len(g) - len(paired))
        if paired:
            res["model_vs_market"].update(brier_model=round(_brier(paired, "p_model"), 5),
                                          brier_market=round(_brier(paired, "p_market"), 5),
                                          diff_ci95_game_clustered=_boot_diff(paired, "p_model", "p_market")
                                          if len({x["game"] for x in paired}) >= 5 else "WITHHELD_FEWER_THAN_5_GAMES")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--capture", action="append", required=True); ap.add_argument("--espn-dir", required=True)
    ap.add_argument("--model"); ap.add_argument("--out", required=True)
    ap.add_argument("--rows-out", help="optional row-level output (keep out of the public repo: capture prices)")
    a = ap.parse_args()
    rows = grade_rows(a.capture, a.espn_dir)
    res = report(rows, json.loads(Path(a.model).read_text()) if a.model else None)
    res["captures"] = {Path(c).name: sha(c) for c in a.capture}
    res["espn_summaries"] = {f.name: sha(f) for f in sorted(Path(a.espn_dir).glob("sum_*.json"))}
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    if a.rows_out:
        Path(a.rows_out).write_text(json.dumps(rows, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in ("counts", "graded", "games", "market") if k in res}, indent=1))
