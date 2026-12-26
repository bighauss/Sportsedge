"""NFL game-line replay rows: official R2 (models/nfl/runit_nfl.r2_base_projections, read-only) projected
as of each game's ET game day (finals strictly before that day only), priced as runit_nfl prices them
(key-number-weighted margin PMF for spread/ML, normal total with the fitted SD). PAPER / 0u.

asof: r2_base_projections cuts history by the asof's UTC date. A capture made after 00:00 UTC on an
evening game's own ET day would let that game's final into training in a historical replay, so the
replay passes asof = <ET game day>T12:00:00Z (07:00 ET): no game of that day is in training.
Weather: wind/temp only when the capture itself carries a pregame forecast; otherwise R2's neutral
default (nflverse weather is game-time observation = hindsight, never used).

Inputs: DK capture files (board JSON with games[] and _source.captured_utc; or line CSVs with
game,market,line,over_price,under_price and capture_utc or capture_time_ct). First price = away side
for Spread/Moneyline (line = away spread), over for Total. Rows hold DK prices -> *_LOCAL* only.
"""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "nfl"))
import runit_nfl as RN  # noqa: E402

from research.line_replay import core as C  # noqa: E402

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
NAME = {"LA Rams": "LA", "LA Chargers": "LAC", "NY Giants": "NYG", "NY Jets": "NYJ", "Washington": "WAS",
        "LAR": "LA", "WSH": "WAS", "JAC": "JAX"}


def team(s):
    s = s.strip()
    if s in NAME:
        return NAME[s]
    tok = s.split()[0].upper()
    return NAME.get(tok, tok)


def schedule(path, season=2026):
    out = {}
    for r in csv.DictReader(open(path)):
        if int(r["season"]) == season and r["game_type"] == "REG" and r["gametime"]:
            ko = datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ET).astimezone(timezone.utc)
            out[(r["away_team"], r["home_team"])] = dict(r, kickoff=ko)
    return out


def quotes_from_board(path):
    d = json.loads(Path(path).read_text())
    ts = d["_source"]["captured_utc"].replace("Z", "+00:00")
    out = []
    for g in d["games"]:
        if g.get("book") not in (None, "DK"):
            continue
        a, h = team(g["away"]), team(g["home"])
        base = dict(away=a, home=h, capture_utc=ts, src=Path(path).name, wind=g.get("wind"), temp=g.get("temp"))
        if g.get("spread") is not None and g.get("sp_a") is not None:
            out.append(dict(base, market="Spread", line=-float(g["spread"]), pa=g["sp_a"], pb=g["sp_h"]))
        if g.get("total") is not None and g.get("o") is not None:
            out.append(dict(base, market="Total", line=float(g["total"]), pa=g["o"], pb=g["u"]))
        if g.get("ml_a") is not None:
            out.append(dict(base, market="Moneyline", line=None, pa=g["ml_a"], pb=g["ml_h"]))
    return out


def quotes_from_csv(path):
    day = datetime.strptime(re.search(r"(20\d{6})", Path(path).name).group(1), "%Y%m%d").date()
    out = []
    for i, x in enumerate(csv.DictReader(open(path, encoding="utf8"))):
        if x.get("player") or x.get("market") not in ("Spread", "Total", "Moneyline") or (x.get("book") or "DK") not in ("DK", "DraftKings"):
            continue
        aw, hm = [s.strip() for s in x["game"].split("@")]
        ts = x.get("capture_utc") or None
        if not ts and x.get("capture_time_ct"):
            ts = datetime.combine(day, datetime.strptime(x["capture_time_ct"], "%I:%M %p").time()).replace(tzinfo=CT) \
                .astimezone(timezone.utc).isoformat()
        if ts and ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        if not x.get("over_price") or not x.get("under_price"):
            continue
        out.append(dict(away=team(aw), home=team(hm), capture_utc=ts, src=Path(path).name, order=i, market=x["market"],
                        line=float(x["line"]) if x.get("line") not in (None, "") else None,
                        pa=x["over_price"], pb=x["under_price"], wind=None, temp=None))
    return out


def quotes_from_harvest(path):
    """Capture-harvest rows_LOCAL.jsonl: FG DK two-sided Spread/Total/Moneyline (side A first, as captured)."""
    out = []
    for i, line in enumerate(open(path, encoding="utf8")):
        x = json.loads(line)
        if not (x["sport"] == "NFL" and not x["is_player_prop"] and x["period"] == "FG" and x["two_sided"]
                and x["pair_check"] == "OK" and x["book"] == "DK" and x["market"] in ("Spread", "Total", "Moneyline")
                and x["capture_utc"] and x["capture_utc_basis"] != "file_mtime"):
            continue
        aw, hm = [t.strip() for t in x["game"].split("@")]
        ts = x["capture_utc"].replace("Z", "+00:00")
        out.append(dict(away=team(aw), home=team(hm), capture_utc=ts, src=x["source_file"], order=i, market=x["market"],
                        line=float(x["line"]) if x["line"] not in (None, "") else None, pa=x["price_a"], pb=x["price_b"],
                        wind=None, temp=None, ts_basis=x["capture_utc_basis"]))
    return out


def project(history_csv, requests):
    """{(away, home, asof_day): (away_pts, home_pts, away_qb_new, home_qb_new)}; R2 is fitted on finals
    strictly before asof_day (ET), asof_day = min(game day, capture's ET date)."""
    by_day = defaultdict(list)
    for (a, h, day), s in requests.items():
        by_day[day].append((a, h, s))
    out, notes = {}, []
    for day, gs in sorted(by_day.items()):
        slate = [dict(away=a, home=h, wind=s.get("_wind"), temp=s.get("_temp")) for a, h, s in gs]
        asof = f"{day}T12:00:00Z"
        base, n = RN.r2_base_projections(history_csv, slate, asof)
        filled, _ = RN.slate_inputs_from_history(history_csv, slate, asof)
        qb = {f"{x['away']}@{x['home']}": (int(x.get("away_qb_new") or 0), int(x.get("home_qb_new") or 0)) for x in filled}
        notes += n
        for k, v in base.items():
            a, h = k.split("@")
            out[(a, h, day)] = (v["away_pts"], v["home_pts"], *qb.get(k, (0, 0)))
    return out, notes


def prob(market, line, ap, hp):
    """P(away covers / away wins / over), push-conditional (push removed)."""
    w = {int(k): v for k, v in RN.R2_DIST["key_weights"].items()}
    if market == "Total":
        sd, T = RN.R2_DIST["sd_total_fit_2016_2020"], ap + hp
        nd = NormalDist()
        if line == int(line):
            hi, lo = nd.cdf((line + .5 - T) / sd), nd.cdf((line - .5 - T) / sd)
            return (1 - hi) / (1 - (hi - lo))
        return 1 - nd.cdf((line - T) / sd)
    pm = RN._keyweighted_pmf(hp - ap, RN.R2_DIST["sd_margin_fit_2016_2020"], w)
    if market == "Moneyline":
        win, lose = sum(v for k, v in pm.items() if k < 0), sum(v for k, v in pm.items() if k > 0)
    else:   # away covers if home margin < away line
        win, lose = sum(v for k, v in pm.items() if k < line - 1e-9), sum(v for k, v in pm.items() if k > line + 1e-9)
    return win / (win + lose)


def outcome(market, line, s):
    a, h = int(s["away_score"]), int(s["home_score"])
    if market == "Total":
        v = a + h - line
    elif market == "Moneyline":
        v = a - h
    else:
        v = (a - h) + line
    return None if v == 0 else 1.0 if v > 0 else 0.0


def orient(quotes, sched, counts):
    """Data QA: some screenshot CSVs list the HOME side first. Per source file, compare the first-side
    spread sign with the nflverse schedule's spread_line sign (away line = +spread_line; |line| >= 2.5).
    Majority 'home-first' -> swap sides for Spread/Moneyline in that file. Orientation only; the consensus
    line is never a model input or a price."""
    votes = defaultdict(lambda: [0, 0])
    for q in quotes:
        s = sched.get((q["away"], q["home"]))
        if q["market"] == "Spread" and s and s.get("spread_line") not in (None, "") and abs(float(s["spread_line"])) >= 2.5:
            votes[q["src"]][0 if (q["line"] > 0) == (float(s["spread_line"]) > 0) else 1] += 1
    flip = {src for src, (a, h) in votes.items() if h > a}
    counts["orientation_files_home_first_swapped"] = len(flip)
    counts["orientation_files_away_first"] = len(votes) - len(flip)
    counts["orientation_files_no_vote"] = len({q["src"] for q in quotes} - set(votes))
    out = []
    for q in quotes:
        if q["src"] in flip and q["market"] in ("Spread", "Moneyline"):
            q = dict(q, pa=q["pb"], pb=q["pa"], line=-q["line"] if q["line"] is not None else None)
        out.append(q)
    return out


def build(quotes, history_csv):
    """Orient, keep the last pregame snapshot per (game, market) (first = open), project as of that
    snapshot, grade. Returns graded rows and counts."""
    sched = schedule(history_csv)
    counts = defaultdict(int)
    quotes = orient(quotes, sched, counts)
    raw = []
    for i, q in enumerate(quotes):
        s = sched.get((q["away"], q["home"]))
        if not s:
            counts["NO_GAME"] += 1
            continue
        raw.append({"key": f"{s['game_id']}|{q['market']}", "gid": s["game_id"], "date": s["gameday"],
                    "kickoff_utc": s["kickoff"].isoformat(), "capture_utc": q["capture_utc"],
                    "timing": "TIMED_PREGAME", "order": i, "p_dk": C.novig2(q["pa"], q["pb"]), "line": q["line"],
                    "_q": q, "_s": s})
    sel, c2 = C.pregame_last(raw)
    counts.update(c2)
    req = {}
    for r in sel:
        s, q = r["_s"], r["_q"]
        cap_day = datetime.fromisoformat(r["capture_utc"]).astimezone(ET).date().isoformat()
        r["asof_day"] = min(s["gameday"], cap_day)
        if q.get("wind") is not None:
            s = dict(s, _wind=q["wind"], _temp=q.get("temp"))
        req[(s["away_team"], s["home_team"], r["asof_day"])] = s
    proj, notes = project(history_csv, req)
    rows = []
    for r in sel:
        q, s = r.pop("_q"), r.pop("_s")
        k = (s["away_team"], s["home_team"], r["asof_day"])
        if s["away_score"] == "" or k not in proj:
            counts["NOT_FINAL_OR_NOT_PROJECTED"] += 1
            continue
        y = outcome(q["market"], q["line"], s)
        if y is None:
            counts["PUSH_EXCLUDED"] += 1
            continue
        ap, hp, away_new, home_new = proj[k]
        p_dk, p_m = r["p_dk"], prob(q["market"], q["line"], ap, hp)
        mk = q["market"]
        home_fav = mk != "Total" and ((q["line"] or 0) > 0 if mk == "Spread" else C.am_to_p(q["pb"]) > C.am_to_p(q["pa"]))
        rest_d = int(s["home_rest"] or 7) - int(s["away_rest"] or 7)
        al = abs(q["line"] or 0) if mk == "Spread" else (abs(C.logit(p_dk)) if mk == "Moneyline" else q["line"])
        r.update({
            "sport": "NFL_GAME", "market": mk, "src": q["src"], "ts_basis": q.get("ts_basis"), "p_model": p_m, "y": y,
            "proj_away": ap, "proj_home": hp,
            "x": {"home_fav": 1.0 * home_fav, "abs_line": float(al), "qb_new_diff": float(home_new - away_new),
                  "rest_diff": float(rest_d), "dome": 1.0 * (s["roof"] in ("dome", "closed")),
                  "is_total": 1.0 * (mk == "Total"), "is_spread": 1.0 * (mk == "Spread")},
            "seg": {"market": mk, "week": f"W{s['week']}",
                    "home_role": "total" if mk == "Total" else ("home_fav" if home_fav else "home_dog"),
                    "line_size": _size(mk, q["line"], p_dk), "qb_change": "any_new_qb" if (home_new or away_new) else "none",
                    "roof": s["roof"], "rest": "home_more" if rest_d >= 3 else "away_more" if rest_d <= -3 else "even",
                    "model_vs_dk": "model_higher" if p_m > p_dk else "model_lower", "timing": "TIMED"}})
        rows.append(r)
    return rows, dict(counts), notes


def _size(mk, line, p):
    if mk == "Spread":
        a = abs(line)
        return "sp_le3" if a <= 3 else "sp_3_7" if a <= 7 else "sp_gt7"
    if mk == "Total":
        return "tot_lt42" if line < 42 else "tot_42_47" if line < 47.5 else "tot_ge47.5"
    return "ml_close" if abs(p - 0.5) < 0.15 else "ml_wide"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", required=True); ap.add_argument("--boards", nargs="*", default=[])
    ap.add_argument("--csv", nargs="*", default=[]); ap.add_argument("--harvest", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if "_LOCAL" not in Path(a.out).name:
        sys.exit("--out must be a *_LOCAL* file (it holds prices)")
    quotes = [q for f in a.boards for q in quotes_from_board(f)] + [q for f in a.csv for q in quotes_from_csv(f)] + \
        [q for f in a.harvest for q in quotes_from_harvest(f)]
    rows, counts, notes = build(quotes, a.history)
    Path(a.out).write_text(json.dumps({"counts": counts, "rows": rows, "notes": notes[:50]}))
    print(json.dumps({"counts": counts, "rows": len(rows)}, indent=1))


if __name__ == "__main__":
    main()
