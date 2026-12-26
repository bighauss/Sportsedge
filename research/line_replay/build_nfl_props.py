"""NFL props replay rows: frozen WL3 (model + params imported read-only, outs mode 'none' = no hindsight
inactives) on captured DK two-sided props. PAPER / 0u. Output holds DK prices -> *_LOCAL* only.

python -m research.line_replay.build_nfl_props --nflverse DIR --rows nfl_prop_rows.json --csv caps/*.csv \
    --out nfl_props_rows_LOCAL.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

from research.nfl_props_wl2 import evaluate as E2
from research.nfl_props_wl3 import evaluate as E3
from research.nfl_props_wl3 import fit as F
from research.nfl_props_wl3 import model as M

WL3_PARAMS = Path(__file__).resolve().parent.parent / "nfl_props_wl3" / "params.json"
YARDS = {"Receiving Yards", "Rushing Yards", "Passing Yards", "Rush + Rec Yds"}


def _pkey(game, player, market):
    return (game, re.sub(r"[^a-z]", "", player.lower()), market)


def from_harvest(path):
    """Capture-harvest rows_LOCAL.jsonl (one row per two-sided DK quote; price_a = Over for O/U props)."""
    from datetime import datetime, timezone
    out = []
    for i, line in enumerate(open(path, encoding="utf8")):
        x = json.loads(line)
        if not (x["sport"] == "NFL" and x["is_player_prop"] and x["period"] == "FG" and x["two_sided"]
                and x["pair_check"] == "OK" and x["book"] == "DK" and x["market"] in E3.MARKETS and x["capture_utc"] and x["capture_utc_basis"] != "file_mtime"):
            continue
        ts = datetime.fromisoformat(x["capture_utc"].replace("Z", "+00:00")).astimezone(timezone.utc)
        out.append(dict(src=x["source_file"], order=(ts.isoformat(), ts.isoformat(), i), day=ts.astimezone(E2.CT).date(),
                        ts=ts, player=x["player"], team=x["team"], game=x["game"], market=x["market"],
                        line=x["line"], over=x["price_a"], under=x["price_b"], book="DK",
                        ts_basis=x["capture_utc_basis"]))
    return out


def build(props, nv, outs_mode="none"):
    rows = M.load([Path(nv) / "stats_player_week_2026.csv"])
    sched = F.schedule(Path(nv) / "games.csv")
    params = json.loads(WL3_PARAMS.read_text())
    c_last, last = E3.evaluate(props, rows, sched, params, outs_mode=outs_mode)
    flipped = [dict(p, order=_neg(p["order"])) for p in props]
    _, first = E3.evaluate(flipped, rows, sched, params, outs_mode=outs_mode)
    first = {_pkey(r["game"], r["player"], r["market"]): r for r in first}
    by_src = {}
    for p in props:
        by_src.setdefault((p["src"], re.sub(r"[^a-z]", "", p["player"].lower()), p["market"], str(p["line"])), p)
    kick = {}
    for (season, wk, team), s in sched.items():
        if season == 2026 and s.get("gametime"):
            kick[s["game"]] = E2.kickoff(s)
    out = []
    for r in last:
        p = by_src.get((r["src"], re.sub(r"[^a-z]", "", r["player"].lower()), r["market"], _line_str(r["line"], by_src, r)))
        ko = kick.get(r["game"])
        ts = p["ts"] if p else None
        f = first.get(_pkey(r["game"], r["player"], r["market"]))
        week = int(r["game"].split("_")[1])
        mk = "QB Rushing Yards" if r["qb_rush"] else r["market"]
        out.append({
            "sport": "NFL_PROPS", "market": mk, "gid": r["game"], "date": ko.date().isoformat(),
            "kickoff_utc": ko.isoformat(), "capture_utc": ts.isoformat() if ts else None,
            "timing": "TIMED_PREGAME" if ts else "UNTIMED_ARCHIVE", "src": r["src"],
            "key": "|".join(_pkey(r["game"], r["player"], r["market"])), "line": r["line"],
            "over": r["over"], "under": r["under"], "p_dk": r["p_market"], "p_model": r["p_model"],
            "mu": r["mu"], "y": r["y"],
            "open_p_dk": f["p_market"] if f else None, "open_line": f["line"] if f else None,
            "open_src": f["src"] if f else None,
            "x": {"over_fav": r["p_market"] - 0.5, "line_minus_mu_rel": (r["line"] - r["mu"]) / max(1.0, r["line"]),
                  "yards": 1.0 if r["market"] in YARDS else 0.0, "qb_rush": 1.0 if r["qb_rush"] else 0.0},
            "seg": {"market": mk, "week": f"W{week}", "dk_side": "over_fav" if r["p_market"] > 0.5 else "under_fav",
                    "model_vs_dk": "model_lower" if r["p_model"] < r["p_market"] else "model_higher",
                    "gap_size": _gap(r["p_model"] - r["p_market"]), "timing": "TIMED" if ts else "UNTIMED"},
        })
    return dict(c_last), out


def _neg(order):
    """Invert a WL2 capture order so the one-capture rule keeps the FIRST capture (open snapshot)."""
    return tuple("".join(chr(0x10FFFF - ord(c)) for c in str(v)) if not isinstance(v, int) else -v for v in order)


def _line_str(line, by_src, r):
    for cand in (str(r["line"]), f"{r['line']:g}", f"{r['line']:.1f}"):
        if (r["src"], re.sub(r"[^a-z]", "", r["player"].lower()), r["market"], cand) in by_src:
            return cand
    return str(line)


def _gap(d):
    a = abs(d)
    return "lt05" if a < 0.05 else "05_10" if a < 0.10 else "10_20" if a < 0.20 else "ge20"


def volume_tiers(rows):
    """Line terciles within market (DK line as the volume proxy), labelled in place."""
    for mk in {r["market"] for r in rows}:
        g = sorted(r["line"] for r in rows if r["market"] == mk)
        lo, hi = g[len(g) // 3], g[2 * len(g) // 3]
        for r in rows:
            if r["market"] == mk:
                r["seg"]["volume_tier"] = "low" if r["line"] < lo else "high" if r["line"] >= hi else "mid"
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--nflverse", required=True); ap.add_argument("--rows", nargs="*", default=[])
    ap.add_argument("--csv", nargs="*", default=[]); ap.add_argument("--harvest", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if "_LOCAL" not in Path(a.out).name:
        sys.exit("--out must be a *_LOCAL* file (it holds prices)")
    props = [p for f in a.rows for p in E2.from_rows_json(f)] + [p for f in a.csv for p in E2.from_csv(f)] + \
        [p for f in a.harvest for p in from_harvest(f)]
    counts, rows = build(props, a.nflverse)
    rows = volume_tiers(rows)
    Path(a.out).write_text(json.dumps({"counts": counts, "rows": rows}))
    print(json.dumps({"counts": counts, "rows": len(rows)}, indent=1))


if __name__ == "__main__":
    main()
