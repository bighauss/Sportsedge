"""Shape diagnostic: showdown_mc simulated prop distributions vs the frozen NFL table (PAPER).

For each player/stat the sim mean f is the forecast. At lines floor(f*(1+d))+0.5 it compares the
sim P(Y > line) with the train-only (2018-2022) empirical-ratio table p_over(stat, f, line).
Market-blind: no sportsbook file is read. Read-only on the engine. It reports a shape gap only,
not accuracy: neither number is graded against outcomes here.

python research/prop_variance/sim_shape_check.py params.json [game.json] [sims]
"""
import json, math, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from nfl_prop_dist import DistError, load, p_over  # noqa: E402

DELTAS = (-0.25, -0.10, 0.0, 0.10, 0.25)
SIM_KEYS = {"pass_yds": ("py",), "rush_yds": ("ry",), "rec_yds": ("rcy",), "receptions": ("rec",)}
MIN_MEAN = {"pass_yds": 100.0, "rush_yds": 10.0, "rec_yds": 10.0, "receptions": 1.0}


def player_values(raw, team, player, stat):
    keys = SIM_KEYS[stat]
    return [sum(r[team][0].get(player, {}).get(k, 0) for k in keys) for r in raw]


def compare(params, stat, vals):
    """Rows of (delta, line, p_sim, p_table) for one simulated distribution; [] if ineligible."""
    if stat not in SIM_KEYS:
        raise DistError(f"UNKNOWN_STAT:{stat}")
    if not vals:
        raise DistError("EMPTY_SIMS")
    f = statistics.fmean(vals); n = len(vals)
    if f < MIN_MEAN[stat]:
        return []
    out = []
    for d in DELTAS:
        line = math.floor(f * (1 + d)) + 0.5
        if line <= 0:
            continue
        ps = sum(v > line for v in vals) / n
        out.append((d, line, ps, p_over(params, stat, f, line)))
    return out


def summarize(rows):
    """rows: dicts with stat, delta, p_sim, p_table -> per-stat mean gap and max |gap|."""
    res = {}
    for st in sorted({r["stat"] for r in rows}):
        g = [r["p_sim"] - r["p_table"] for r in rows if r["stat"] == st]
        at0 = [r["p_sim"] - r["p_table"] for r in rows if r["stat"] == st and r["delta"] == 0.0]
        res[st] = {"pairs": len(g), "mean_gap": round(statistics.fmean(g), 4),
                   "max_abs_gap": round(max(abs(x) for x in g), 4),
                   "mean_gap_at_mean_line": round(statistics.fmean(at0), 4) if at0 else None}
    return res


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    params = load(a[0])
    sys.path.insert(0, os.path.join(HERE, "..", "..", "models", "nfl_dfs"))
    import showdown_mc as mc
    gpath = a[1] if len(a) > 1 else os.path.join(HERE, "..", "..", "models", "nfl_dfs", "games", "PIT_CIN_2026-11-15.json")
    n = int(a[2]) if len(a) > 2 else 20000
    cfg = json.load(open(gpath)); raw = []
    mc.run(cfg, n, seed=7, raw=raw)
    rows = []
    for p, info in sorted(cfg["players"].items()):
        for st in SIM_KEYS:
            if st == "pass_yds" and info.get("pos") != "QB":
                continue
            for d, line, ps, pt in compare(params, st, player_values(raw, info["team"], p, st)):
                rows.append(dict(player=p, stat=st, delta=d, line=line, p_sim=round(ps, 4), p_table=round(pt, 4)))
    print(json.dumps({"game": cfg.get("tag"), "sims": n, "params_sha256": params.get("sha256") or "verified",
                      "status": "PAPER_RESEARCH_ONLY", "summary": summarize(rows), "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
