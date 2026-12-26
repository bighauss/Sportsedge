"""CBB score-level diagnosis and recalibration candidates (PREREG.md). PAPER / 0u.

Baseline = the frozen-method replica used by `research/cbb_hca_h1/screen.py` (arm "base"):
venue-blind ridge ratings (lambda 3) refit every 4 days on finals strictly before the window,
frozen pace form pace_h * pace_a / league_pace, HCA = in-sample mean residual of prior non-neutral
finals (min 50), points = eff * poss / 100 +/- HCA/2 (as `cbbd_native_score_model.project`). It is a replica:
CBBD adjusted ratings are not point in time (audit D6), so the frozen model itself cannot be
backtested. Nothing here edits the frozen model, P1, the card or any weight.

Inputs are private CBBD captures (season 2027 games/teams box scores and lines). Committed
outputs are aggregates only; row files (they hold DK lines) go to a *_LOCAL path.

    python research/college_recal/cbb_recal.py rows     --boxes B --lines L --out ROWS_LOCAL.json
    python research/college_recal/cbb_recal.py diagnose --rows ROWS_LOCAL.json --out diag.json
    python research/college_recal/cbb_recal.py fit      --rows ROWS_LOCAL.json --out params.json
    python research/college_recal/cbb_recal.py score    --rows ROWS_LOCAL.json --params params.json \
        --prereg research/college_recal/PREREG.md --out holdout.json
"""
import argparse, hashlib, json, math, os, re, sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import importlib.util
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", rel))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


S = _load("cbb_pace_p1_screen", "cbb_pace_p1/screen.py")    # load_games, STEP_DAYS (unchanged)
H = _load("cbb_hca_h1_screen", "cbb_hca_h1/screen.py")      # fit_venue_blind, neutral_margin (unchanged)
MIN_HCA_GAMES = 50                                            # frozen cfg min_hca_games

FIRST_WINDOW = "2026-11-12"
HOLDOUT_START = "2026-12-06"
SEED, N_BOOT, ALPHA = 20261226, 10000, 0.05
SD_FROZEN_MARGIN = 12.5          # frozen card's fixed margin SD (CONFIG_CONSTANT_NOT_FITTED)
DK = S.DK
CANDIDATES = ("LIN", "MKT")
TARGETS = ("total", "margin")


# ------------------------------------------------------------------ rows
def dk_moneylines(lines):
    out = {}
    for g in lines:
        q = [x for x in g.get("lines") or [] if x.get("provider") == DK]
        if q and q[0].get("homeMoneyline") is not None and q[0].get("awayMoneyline") is not None:
            out[g["gameId"]] = (int(q[0]["homeMoneyline"]), int(q[0]["awayMoneyline"]))
    return out


def project_window(train, test):
    """Frozen-method projections for `test` from finals in `train` only."""
    m = H.fit_venue_blind(train)
    ix, T, b = m
    ins = [(g["hp"] - g["ap"]) - H.neutral_margin(m, g, g["poss"]) for g in train if g["neutral"] is False]
    hca = float(np.mean(ins)) if len(ins) >= MIN_HCA_GAMES else None
    pace = defaultdict(list)
    for g in train:
        pace[g["h"]].append(g["poss"]); pace[g["a"]].append(g["poss"])
    lp = float(np.mean([g["poss"] for g in train]))
    out = []
    for g in test:
        if min(len(pace[g["h"]]), len(pace[g["a"]])) < S.MIN_TEAM_GAMES or g["h"] not in ix or g["a"] not in ix:
            continue
        if not g["neutral"] and hca is None:
            continue
        poss = float(np.mean(pace[g["h"]]) * np.mean(pace[g["a"]]) / lp)
        eh = b[ix[g["h"]]] + b[T + ix[g["a"]]] + b[2 * T]
        ea = b[ix[g["a"]]] + b[T + ix[g["h"]]] + b[2 * T]
        h = 0.0 if g["neutral"] else hca
        hp, ap = eh * poss / 100 + h / 2, ea * poss / 100 - h / 2
        out.append((g, {"total": float(hp + ap), "margin": float(hp - ap), "possessions": poss, "hca_applied": h}))
    return out


def build_rows(games, ml, first=FIRST_WINDOW, last=None):
    """Flat PIT rows over every 4-day window from `first`. Each row records its freeze, the last
    training day and the prior finals per team, so the time-ordering test can check them."""
    last = date.fromisoformat(last or max(g["day"] for g in games))
    rows, d = [], date.fromisoformat(first)
    while d <= last:
        fz = d.isoformat(); end = (d + timedelta(days=S.STEP_DAYS)).isoformat()
        train = [g for g in games if g["day"] < fz]
        test = [g for g in games if fz <= g["day"] < end]
        cnt = defaultdict(int)
        for x in train:
            cnt[x["h"]] += 1; cnt[x["a"]] += 1
        if train and test:
            for g, b in project_window(train, test):
                rows.append({
                    "id": g["id"], "day": g["day"], "tip": g["tip"], "freeze": fz,
                    "max_train_day": max(x["day"] for x in train), "neutral": g["neutral"],
                    "team_games_min": min(cnt[g["h"]], cnt[g["a"]]), "proj_total": b["total"],
                    "proj_margin": b["margin"], "proj_poss": b["possessions"], "hca": b["hca_applied"],
                    "act_total": g["hp"] + g["ap"], "act_margin": g["hp"] - g["ap"], "act_poss": g["poss"],
                    "dk_total": g["dk"][1] if g["dk"] else None, "dk_margin": -g["dk"][0] if g["dk"] else None,
                    "ml": ml.get(g["id"])})
        d += timedelta(days=S.STEP_DAYS)
    return sorted(rows, key=lambda r: (r["tip"], r["id"]))


def split(rows, holdout_start=HOLDOUT_START):
    return ([r for r in rows if r["day"] < holdout_start], [r for r in rows if r["day"] >= holdout_start])


# ------------------------------------------------------------------ stats helpers
def by_date(rows, vals):
    b = defaultdict(list)
    for r, v in zip(rows, vals):
        b[r["day"]].append(float(v))
    return b


def by_game(rows, vals):
    return {r["id"]: [float(v)] for r, v in zip(rows, vals)}


def cluster_boot(blocks, reps=N_BOOT, seed=SEED):
    """Date-clustered percentile bootstrap of a row-weighted mean. Returns mean, CI95, and a
    two-sided bootstrap p for mean == 0."""
    keys = sorted(blocks)
    s = np.array([sum(blocks[k]) for k in keys]); n = np.array([len(blocks[k]) for k in keys])
    est = float(s.sum() / n.sum())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(keys), (reps, len(keys)))
    bs = s[idx].sum(1) / n[idx].sum(1)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    p = min(1.0, 2 * min((np.sum(bs <= 0) + 1) / (reps + 1), (np.sum(bs >= 0) + 1) / (reps + 1)))
    return {"mean": round(est, 4), "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "p_two_sided": round(float(p), 5), "n": int(n.sum()), "clusters": len(keys)}


def cluster_slope(rows, x, y, reps=2000, seed=SEED):
    x, y = np.asarray(x, float), np.asarray(y, float)
    b = float(np.polyfit(x, y, 1)[0]); a = float(np.polyfit(x, y, 1)[1])
    days = sorted({r["day"] for r in rows}); pos = defaultdict(list)
    for i, r in enumerate(rows):
        pos[r["day"]].append(i)
    rng = np.random.default_rng(seed); bs = []
    for _ in range(reps):
        ii = np.concatenate([pos[days[k]] for k in rng.integers(0, len(days), len(days))])
        bs.append(np.polyfit(x[ii], y[ii], 1)[0])
    return {"slope": round(b, 4), "intercept": round(a, 3),
            "ci95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)],
            "n": len(rows)}


def holm(pvals):
    """Holm step-down adjusted p-values, same order as input."""
    m = len(pvals); order = sorted(range(m), key=lambda i: pvals[i]); adj = [0.0] * m; run = 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (m - k) * pvals[i])); adj[i] = run
    return adj


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def american_to_p(o):
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def novig_home(ml):
    ph, pa = american_to_p(ml[0]), american_to_p(ml[1])
    return ph / (ph + pa)


def logloss(p, y, e=1e-6):
    p = min(max(p, e), 1 - e)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


# ------------------------------------------------------------------ diagnosis (fit split only)
def _bias_mae(rows, key):
    e = [r["act_" + key] - r["proj_" + key] for r in rows]
    return {"n": len(rows), "bias_actual_minus_model": round(float(np.mean(e)), 3),
            "mae": round(float(np.mean(np.abs(e))), 3)} if rows else {"n": 0}


def diagnose(rows):
    """Diagnosis on the rows given (the caller passes the fit split only)."""
    dk = [r for r in rows if r["dk_total"] is not None]
    out = {"n_games": len(rows), "n_dk": len(dk), "days": [rows[0]["day"], rows[-1]["day"]]}
    for key in TARGETS:
        base = [r for r in rows if key == "total" or not r["neutral"]]
        q = [r for r in dk if key == "total" or not r["neutral"]]
        out[key] = {
            "all": _bias_mae(base, key),
            "dk_games": {**_bias_mae(q, key),
                         "dk_bias_actual_minus_dk": round(float(np.mean([r["act_" + key] - r["dk_" + key] for r in q])), 3),
                         "dk_mae": round(float(np.mean([abs(r["act_" + key] - r["dk_" + key]) for r in q])), 3),
                         "model_minus_dk": round(float(np.mean([r["proj_" + key] - r["dk_" + key] for r in q])), 3)},
            "slope_actual_on_model": cluster_slope(base, [r["proj_" + key] for r in base], [r["act_" + key] for r in base]),
            "slope_dk_on_model": cluster_slope(q, [r["proj_" + key] for r in q], [r["dk_" + key] for r in q]),
            "slope_actual_on_dk": cluster_slope(q, [r["dk_" + key] for r in q], [r["act_" + key] for r in q]),
            "signal_slope": cluster_slope(q, [r["proj_" + key] - r["dk_" + key] for r in q],
                                          [r["act_" + key] - r["dk_" + key] for r in q]),
            "sd_model_proj": round(float(np.std([r["proj_" + key] for r in q], ddof=1)), 3),
            "sd_dk": round(float(np.std([r["dk_" + key] for r in q], ddof=1)), 3),
            "resid_sd_model": round(float(np.std([r["act_" + key] - r["proj_" + key] for r in base], ddof=1)), 3),
        }
        X = np.column_stack([np.ones(len(q)), [r["proj_" + key] for r in q], [r["dk_" + key] for r in q]])
        coef = np.linalg.lstsq(X, np.array([r["act_" + key] for r in q], float), rcond=None)[0]
        out[key]["encompassing_ols_actual_on_model_and_dk"] = {"const": round(float(coef[0]), 3),
                                                               "model": round(float(coef[1]), 4),
                                                               "dk": round(float(coef[2]), 4)}
    pe = [r["act_poss"] - r["proj_poss"] for r in rows]
    out["possessions"] = {"bias_actual_minus_model": round(float(np.mean(pe)), 3), "mae": round(float(np.mean(np.abs(pe))), 3)}
    out["hca_applied_mean"] = round(float(np.mean([r["hca"] for r in rows if not r["neutral"]])), 3)
    # segments
    cuts = np.percentile([r["proj_poss"] for r in rows], [100 / 3, 200 / 3])
    seg = {
        "pace": {"slow": lambda r: r["proj_poss"] < cuts[0], "mid": lambda r: cuts[0] <= r["proj_poss"] < cuts[1],
                 "fast": lambda r: r["proj_poss"] >= cuts[1]},
        "site": {"neutral": lambda r: r["neutral"], "home": lambda r: not r["neutral"]},
        "season_phase": {"early_lt_2026-11-22": lambda r: r["day"] < "2026-11-22",
                         "later": lambda r: r["day"] >= "2026-11-22"},
        "team_games_min": {"3-4": lambda r: r["team_games_min"] <= 4, "5-6": lambda r: 5 <= r["team_games_min"] <= 6,
                           "7+": lambda r: r["team_games_min"] >= 7},
        "rating_gap_abs_proj_margin": {"lt5": lambda r: abs(r["proj_margin"]) < 5,
                                       "5-12": lambda r: 5 <= abs(r["proj_margin"]) < 12,
                                       "12+": lambda r: abs(r["proj_margin"]) >= 12},
        "days_since_freeze": {str(k): (lambda r, k=k: (date.fromisoformat(r["day"]) - date.fromisoformat(r["freeze"])).days == k)
                              for k in range(S.STEP_DAYS)},
    }
    out["pace_cuts_proj_poss"] = [round(float(c), 2) for c in cuts]
    out["segments"] = {}
    for name, parts in seg.items():
        out["segments"][name] = {}
        for lab, f in parts.items():
            rs = [r for r in rows if f(r)]; q = [r for r in rs if r["dk_total"] is not None]
            hm = [r for r in rs if not r["neutral"]]; qm = [r for r in q if not r["neutral"]]
            out["segments"][name][lab] = {
                "n": len(rs), "total_bias": _bias_mae(rs, "total").get("bias_actual_minus_model"),
                "total_mae": _bias_mae(rs, "total").get("mae"),
                "home_margin_bias": _bias_mae(hm, "margin").get("bias_actual_minus_model"),
                "margin_mae_nonneutral": _bias_mae(hm, "margin").get("mae"),
                "n_dk": len(q),
                "dk_total_mae": round(float(np.mean([abs(r["act_total"] - r["dk_total"]) for r in q])), 3) if q else None,
                "model_total_mae_dk_games": _bias_mae(q, "total").get("mae"),
                "dk_margin_mae_nonneutral": round(float(np.mean([abs(r["act_margin"] - r["dk_margin"]) for r in qm])), 3) if qm else None,
                "model_margin_mae_dk_nonneutral": _bias_mae(qm, "margin").get("mae"),
                "margin_slope_actual_on_model": (round(float(np.polyfit([r["proj_margin"] for r in rs], [r["act_margin"] for r in rs], 1)[0]), 3)
                                                 if len(rs) > 20 else None),
            }
    return out


# ------------------------------------------------------------------ candidates
def fit(rows, holdout_start=HOLDOUT_START):
    """Fit both candidates on fit-split rows. Refuses any row on or after the hold-out start."""
    if any(r["day"] >= holdout_start for r in rows):
        raise ValueError("LEAKAGE: fit given a hold-out row")
    pt = np.array([r["proj_total"] for r in rows]); at = np.array([r["act_total"] for r in rows], float)
    bt, a_t = np.polyfit(pt, at, 1)
    X = np.column_stack([[r["proj_margin"] for r in rows], [0.0 if r["neutral"] else 1.0 for r in rows]])
    bm, cm = np.linalg.lstsq(X, np.array([r["act_margin"] for r in rows], float), rcond=None)[0]
    q = [r for r in rows if r["dk_total"] is not None]
    w = {}
    for key in TARGETS:
        x = np.array([r["proj_" + key] - r["dk_" + key] for r in q]); y = np.array([r["act_" + key] - r["dk_" + key] for r in q])
        w[key] = float(min(1.0, max(0.0, (x @ y) / (x @ x))))
    p = {"fit_days": [rows[0]["day"], rows[-1]["day"]], "n_fit": len(rows), "n_fit_dk": len(q),
         "LIN": {"total_a": float(a_t), "total_b": float(bt), "margin_b": float(bm), "margin_home_c": float(cm)},
         "MKT": {"w_total": w["total"], "w_margin": w["margin"]}}
    lin = [apply("LIN", p, r) for r in rows]; mkt = [apply("MKT", p, r) for r in q]
    p["LIN"]["sd_margin"] = float(np.std([r["act_margin"] - m for r, (_, m) in zip(rows, lin)], ddof=1))
    p["MKT"]["sd_margin"] = float(np.std([r["act_margin"] - m for r, (_, m) in zip(q, mkt)], ddof=1))
    return p


def apply(name, p, r):
    """(total, margin) for candidate `name` on row `r`. MKT needs the DK line."""
    if name == "LIN":
        c = p["LIN"]
        return (c["total_a"] + c["total_b"] * r["proj_total"],
                c["margin_b"] * r["proj_margin"] + (0.0 if r["neutral"] else c["margin_home_c"]))
    if name == "MKT":
        c = p["MKT"]
        if r["dk_total"] is None:
            raise ValueError("NO_PRICE: MKT needs a DK line")
        return (c["w_total"] * r["proj_total"] + (1 - c["w_total"]) * r["dk_total"],
                c["w_margin"] * r["proj_margin"] + (1 - c["w_margin"]) * r["dk_margin"])
    raise KeyError(name)


def params_sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# ------------------------------------------------------------------ hold-out scoring (once)
def score(rows, p, holdout_start=HOLDOUT_START):
    hold = [r for r in rows if r["day"] >= holdout_start and r["dk_total"] is not None]
    if not hold or p["fit_days"][1] >= holdout_start:
        raise ValueError("LEAKAGE_OR_EMPTY")
    pred = {c: [apply(c, p, r) for r in hold] for c in CANDIDATES}
    out = {"n_holdout_dk_games": len(hold), "days": [hold[0]["day"], hold[-1]["day"]], "primary": {}, "secondary": {}}
    tests = []
    for c in CANDIDATES:
        for j, key in enumerate(TARGETS):
            eb = [abs(r["act_" + key] - r["proj_" + key]) for r in hold]
            ec = [abs(r["act_" + key] - pc[j]) for r, pc in zip(hold, pred[c])]
            ed = [abs(r["act_" + key] - r["dk_" + key]) for r in hold]
            diff = [b - x for b, x in zip(eb, ec)]
            prim = cluster_boot(by_date(hold, diff))
            tests.append((f"{c}_{key}", prim))
            out["primary"][f"{c}_{key}"] = {"mae_baseline": round(float(np.mean(eb)), 3), "mae_candidate": round(float(np.mean(ec)), 3),
                                            "mae_dk": round(float(np.mean(ed)), 3),
                                            "baseline_minus_candidate_mae": prim,
                                            "baseline_minus_candidate_mae_game_clustered": cluster_boot(by_game(hold, diff))}
            out["secondary"][f"{c}_{key}_vs_dk"] = {"dk_minus_candidate_mae": cluster_boot(by_date(hold, [d - x for d, x in zip(ed, ec)]))}
    adj = holm([t[1]["p_two_sided"] for t in tests])
    for (name, t), a in zip(tests, adj):
        e = out["primary"][name]
        e["holm_p"] = round(a, 5)
        g = e["baseline_minus_candidate_mae_game_clustered"]
        e["verdict"] = "PASS" if (a < ALPHA and t["mean"] > 0 and t["ci95"][0] > 0 and g["ci95"][0] > 0) else "FAIL"
    # moneyline log loss (games with both DK moneylines; no ties in basketball)
    mlr = [(i, r) for i, r in enumerate(hold) if r["ml"]]
    y = [1 if r["act_margin"] > 0 else 0 for _, r in mlr]
    ll = {"baseline": [logloss(phi(r["proj_margin"] / SD_FROZEN_MARGIN), yy) for (_, r), yy in zip(mlr, y)],
          "dk_novig": [logloss(novig_home(r["ml"]), yy) for (_, r), yy in zip(mlr, y)]}
    for c in CANDIDATES:
        ll[c] = [logloss(phi(pred[c][i][1] / p[c]["sd_margin"]), yy) for (i, _), yy in zip(mlr, y)]
    rs = [r for _, r in mlr]
    out["secondary"]["ml_logloss"] = {"n": len(mlr), **{k: round(float(np.mean(v)), 5) for k, v in ll.items()}}
    for c in CANDIDATES:
        out["secondary"]["ml_logloss"][f"baseline_minus_{c}"] = cluster_boot(by_date(rs, [b - x for b, x in zip(ll["baseline"], ll[c])]))
        out["secondary"]["ml_logloss"][f"dk_minus_{c}"] = cluster_boot(by_date(rs, [d - x for d, x in zip(ll["dk_novig"], ll[c])]))
    out["secondary"]["ml_logloss"]["dk_minus_baseline"] = cluster_boot(by_date(rs, [d - b for d, b in zip(ll["dk_novig"], ll["baseline"])]))
    return out


def prereg_params_sha(prereg_path):
    m = re.search(r"params sha256: `([0-9a-f]{64})`", open(prereg_path).read())
    return m.group(1) if m else None


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("cmd", choices=["rows", "diagnose", "fit", "score"])
    a.add_argument("--boxes"); a.add_argument("--lines"); a.add_argument("--rows"); a.add_argument("--params")
    a.add_argument("--prereg"); a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if x.cmd == "rows":
        lines = json.load(open(x.lines))
        games = S.load_games(json.load(open(x.boxes)), lines)
        res = build_rows(games, dk_moneylines(lines))
        json.dump(res, open(x.out, "w")); os.chmod(x.out, 0o600)
        print(len(res)); return
    rows = json.load(open(x.rows))
    fit_rows, _ = split(rows)
    if x.cmd == "diagnose":
        res = {"label": "CBB_RECAL_DIAGNOSIS_FIT_SPLIT_ONLY_PAPER_0U", "generated_utc": stamp, **diagnose(fit_rows)}
    elif x.cmd == "fit":
        res = fit(fit_rows); res["generated_utc"] = stamp
    else:
        want = prereg_params_sha(x.prereg)
        if want != params_sha(x.params):
            raise SystemExit("PARAMS_NOT_PREREGISTERED")
        res = {"label": "CBB_RECAL_HOLDOUT_PAPER_0U", "generated_utc": stamp, "params_sha256": want,
               **score(rows, json.load(open(x.params)))}
    json.dump(res, open(x.out, "w"), indent=1, sort_keys=True)
    print(x.out)


if __name__ == "__main__":
    main()
