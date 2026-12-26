"""Line replay runner: diagnose / fit / score / forward (PREREG.md). PAPER / 0u; no edge claim.

python -m research.line_replay.run diagnose --rows R_LOCAL.json --sport S --half early --out diag.json
python -m research.line_replay.run fit      --rows R_LOCAL.json --sport S --out params_S.json
python -m research.line_replay.run score    --rows R_LOCAL.json --sport S --params params_S.json \
       --prereg research/line_replay/PREREG.md --out holdout_S.json
python -m research.line_replay.run forward  ... --min-kickoff ISO  (rows kicking off after the freeze)
Outputs are aggregates only (no prices, no per-row data).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from research.line_replay import core as C

SPORTS = {
    "NFL_PROPS": {"segments": ("market", "week", "dk_side", "model_vs_dk", "gap_size", "volume_tier", "timing"),
                  "miss": ("over_fav", "line_minus_mu_rel", "yards", "qb_rush")},
    "CBB": {"segments": ("market", "venue", "home_role", "line_size", "early_season", "pace", "model_vs_dk"),
            "miss": ("neutral", "early", "abs_dk", "poss", "is_total")},
    "CBB_ARCHIVE_ML": {"segments": ("venue", "home_role", "line_size", "early_season", "pace", "model_vs_dk"),
                       "miss": ("neutral", "early", "abs_dk", "poss")},   # untimed archive: diagnosis only
    "CFB": {"segments": ("venue", "home_role", "line_size", "season_part", "conference", "fbs_vs_fbs", "rest",
                         "season", "model_vs_dk"),
            "miss": ("neutral", "conf", "abs_dk", "post", "rest_diff", "early")},
    "NFL_GAME": {"segments": ("market", "home_role", "line_size", "week", "qb_change", "rest", "roof", "model_vs_dk",
                              "timing"),
                 "miss": ("home_fav", "abs_line", "qb_new_diff", "rest_diff", "dome", "is_total", "is_spread")},
}
CHALLENGERS = ("BLEND", "MISS", "PLATT")
MIN_N, ALPHA = 300, 0.05


def load_rows(path, sport):
    d = json.loads(Path(path).read_text())
    rows = d["rows"] if "rows" in d else d[sport]
    rows = [r for r in rows if r["sport"] == sport and r.get("p_model") is not None and r.get("p_dk") is not None]
    for r in rows:
        if r.get("capture_utc") is not None and r["capture_utc"] >= r["kickoff_utc"]:
            raise SystemExit(f"capture at/after kickoff in rows: {r['key']}")
    return sorted(rows, key=lambda r: (r["date"], r["gid"], r["key"]))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def diagnose(rows, sport, half):
    cut = C.chrono_cut(rows)
    early, late = C.split(rows, cut)
    use = early if half == "early" else rows
    seg = SPORTS[sport]["segments"]
    return {"label": f"DIAGNOSIS_{half.upper()}_PAPER_0U", "sport": sport, "cut": cut, "n_rows": len(use),
            "date_range": [use[0]["date"], use[-1]["date"]] if use else None,
            "timing": {t: sum(1 for r in use if r["timing"] == t) for t in sorted({r["timing"] for r in use})},
            "overall": C.compare(use), "by_market": C.segments(use, ("market",)) if sport != "NFL_PROPS" else {},
            "segments": C.segments(use, seg), "dk_calibration": C.dk_calibration(use, seg),
            "movement_descriptive_not_a_criterion": C.movement(use)}


def fit(rows, sport):
    cut = C.chrono_cut(rows)
    early, _ = C.split(rows, cut)
    return {"label": "LINE_REPLAY_CHALLENGERS_PAPER_0U", "sport": sport, "cut": cut, "n_fit": len(early),
            "fit_dates": [early[0]["date"], early[-1]["date"]],
            "BLEND": C.fit_blend(early), "MISS": C.fit_miss(early, SPORTS[sport]["miss"]), "PLATT": C.fit_platt(early)}


def evaluate(rows, params, cluster_sens="date"):
    res, pv = {}, {}
    base_ll = [C.ll(r["p_dk"], r["y"]) for r in rows]
    model_ll = [C.ll(r["p_model"], r["y"]) for r in rows]
    for ch in CHALLENGERS:
        p = [C.APPLY[ch](params[ch], r) for r in rows]
        lc = [C.ll(q, r["y"]) for q, r in zip(p, rows)]
        d = [a - b for a, b in zip(lc, base_ll)]
        g = C.cluster_boot(rows, d, "gid")
        dt = C.cluster_boot(rows, d, cluster_sens)
        per = {}
        for mk in sorted({r["market"] for r in rows}):
            ix = [i for i, r in enumerate(rows) if r["market"] == mk]
            per[mk] = C.cluster_boot([rows[i] for i in ix], [d[i] for i in ix], "gid", reps=2000)
        res[ch] = {"n": len(rows), "ll_challenger": round(float(np.mean(lc)), 5),
                   "ll_dk": round(float(np.mean(base_ll)), 5), "ll_model": round(float(np.mean(model_ll)), 5),
                   "d_ll_vs_dk_game_cluster": g, "d_ll_vs_dk_date_cluster": dt,
                   "d_ll_vs_model_game_cluster": C.cluster_boot(rows, [a - b for a, b in zip(lc, model_ll)], "gid"),
                   "per_market": per}
        pv[ch] = g["p_one_sided"] if g.get("p_one_sided") is not None else 1.0
    adj = C.holm(pv, ALPHA)
    for ch in CHALLENGERS:
        g = res[ch]["d_ll_vs_dk_game_cluster"]
        ok_ci = g.get("ci95") is not None and g["ci95"][1] < 0
        res[ch]["holm_p"], rej = adj[ch]
        res[ch]["verdict"] = ("INSUFFICIENT_N" if len(rows) < MIN_N else
                              "PASS" if (rej and ok_ci) else "FAIL")
    return res


def check_prereg(prereg, params_path):
    if params_path is None or sha(params_path) not in Path(prereg).read_text():
        raise SystemExit("params sha256 not registered in PREREG.md: refusing to score")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("diagnose", "fit", "score", "forward"))
    ap.add_argument("--rows", required=True); ap.add_argument("--sport", required=True, choices=sorted(SPORTS))
    ap.add_argument("--half", default="early", choices=("early", "all")); ap.add_argument("--params")
    ap.add_argument("--prereg"); ap.add_argument("--min-kickoff"); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = load_rows(a.rows, a.sport)
    if a.mode == "diagnose":
        out = diagnose(rows, a.sport, a.half)
    elif a.mode == "fit":
        out = fit(rows, a.sport)
    else:
        check_prereg(a.prereg, a.params)
        params = json.loads(Path(a.params).read_text())
        if a.mode == "score":
            test = [r for r in rows if r["date"] >= params["cut"]]
            label = "HOLDOUT_LATER_HALF_SCORED_ONCE_PAPER_0U"
        else:
            if not a.min_kickoff:
                sys.exit("forward needs --min-kickoff")
            test = [r for r in rows if r["kickoff_utc"] > a.min_kickoff]
            label = "FORWARD_PAPER_0U"
        out = {"label": label, "sport": a.sport, "params_sha256": sha(a.params), "n": len(test),
               "date_range": [test[0]["date"], test[-1]["date"]] if test else None,
               "games": len({r["gid"] for r in test}), "results": evaluate(test, params) if test else {}}
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k not in ("segments", "dk_calibration", "BLEND", "MISS", "PLATT")},
                     indent=1)[:3000])


if __name__ == "__main__":
    main()
