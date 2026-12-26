"""CBB-S1 structural challenger (PREREG.md). PAPER / 0u.

Repairs the three root causes found by `research/college_recal` inside the projection itself
(no market blend, no DK input):

1. Possessions: opponent-adjusted ridge pace (poss = L_p + p_home + p_away, ridge lambda_p) with
   the league level L_p taken from finals in the last R days before the freeze (league pace
   drifts during the season). Replaces the unshrunk multiplicative raw-mean product.
2. Home court: estimated point in time *inside* the efficiency ridge (column +-0.5 per 100) and
   ridge-shrunk toward a prior h0 fixed before season 2027 from four completed Torvik seasons.
   The frozen method's in-sample residual mean is inflated because shrunk ratings understate
   home-heavy hosts (buy games); a free HCA column soaks the same confound up (16.9 pts).
3. Efficiency: team offence/defence ridge-shrunk toward the league mean (lambda_e) and the
   league level L_e taken from the same last-R-days finals.

Baseline rows (frozen-method replica) come from `research/college_recal/cbb_recal.py rows`.
Nothing here edits the frozen model, P1, the card or any weight. CBB card model weight stays 0.

    python research/cbb_struct_fix/cbb_s1.py prior  --torvik super_2022.csv ... --out prior.json
    python research/cbb_struct_fix/cbb_s1.py grid   --boxes B --lines L --rows ROWS_LOCAL.json --prior prior.json --out grid.json
    python research/cbb_struct_fix/cbb_s1.py fit    --grid grid.json --out params.json
    python research/cbb_struct_fix/cbb_s1.py score  --boxes B --lines L --rows ROWS_LOCAL.json --params params.json \
        --prereg research/cbb_struct_fix/PREREG.md --out holdout.json
"""
import argparse, ast, csv, hashlib, json, math, os, re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import importlib.util
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", rel))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


R = _load("college_recal_cbb", "college_recal/cbb_recal.py")   # baseline rows, bootstrap, Holm (unchanged)
S = R.S

HOLDOUT_START = R.HOLDOUT_START
SEED, N_BOOT, ALPHA = R.SEED, R.N_BOOT, R.ALPHA
PRIOR_LAMBDA = 3.0
GRID = {"lam_e": (1.0, 3.0, 10.0, 30.0, 100.0), "lam_p": (1.0, 3.0, 10.0, 30.0, 100.0),
        "recent_days": (7, 14, None), "lam_h": (50.0, 200.0, 1000.0, math.inf)}
MIN_RECENT_GAMES = 30


class FailClosed(ValueError):
    pass


# ------------------------------------------------------------------ input guards
def _finite(*xs):
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in xs)


def validate_games(games, freeze_iso=None):
    """Fail closed on duplicate ids, duplicate same-day pairings, non-finite numbers, and (given
    a freeze) any training final that is not strictly before it."""
    seen, pair = set(), set()
    for g in games:
        if g["id"] in seen:
            raise FailClosed(f"DUPLICATE_GAME_ID:{g['id']}")
        seen.add(g["id"])
        k = (g["day"], frozenset((g["h"], g["a"])))
        if k in pair:
            raise FailClosed(f"DUPLICATE_PAIRING:{g['day']}")
        pair.add(k)
        if g["h"] == g["a"]:
            raise FailClosed("SELF_GAME")
        if not _finite(g["hp"], g["ap"], g["poss"]) or g["poss"] <= 0:
            raise FailClosed(f"NON_FINITE:{g['id']}")
        if freeze_iso is not None and g["day"] >= freeze_iso[:10]:
            raise FailClosed(f"FUTURE_FINAL_IN_TRAIN:{g['id']}")
    return games


# ------------------------------------------------------------------ Torvik prior (completed seasons)
def load_torvik(path):
    """Torvik super_sked rows -> game dicts (D1 vs D1; away = box[2], home = box[3]; ' vs. ' = neutral).
    Used only for the HCA prior (seasons that ended before season 2027) and for the forward test."""
    out = []
    for r in csv.reader(open(path)):
        if len(r) < 51 or r[2].startswith("D2") or "D2" in r[2].split(" ")[-1:]:
            continue
        try:
            b = ast.literal_eval(r[50])
            day = datetime.strptime(r[1], "%m/%d/%y").date().isoformat()
            ap, hp, poss = float(b[18]), float(b[33]), float(b[34])
        except (ValueError, SyntaxError, IndexError, TypeError):
            continue
        if " vs. " not in r[3] and " at " not in r[3]:
            continue
        if not (_finite(ap, hp, poss) and 40 <= poss <= 110):
            continue
        out.append({"id": r[0], "day": day, "tip": day + "T00:00:00Z", "h": b[3], "a": b[2], "hp": hp, "ap": ap,
                    "poss": poss, "neutral": " vs. " in r[3], "dk": None})
    return out


def hca_prior(seasons):
    """Per-100 HCA from a full-season ridge with a free HCA column, averaged over completed seasons."""
    per = {}
    for name, games in seasons.items():
        ix, T, b = fit_eff(games, PRIOR_LAMBDA, 0.0, 0.0)
        per[name] = {"hca_per100": float(b[2 * T + 1]), "n_games": len(games),
                     "hca_points_at_mean_pace": float(b[2 * T + 1] * np.mean([g["poss"] for g in games]) / 100)}
    return {"seasons": per, "h0_per100": float(np.mean([v["hca_per100"] for v in per.values()]))}


# ------------------------------------------------------------------ component fits
def fit_eff(train, lam_e, lam_h, h0):
    """Per-100 points = mu + O_off + D_def + 0.5*h*(+1 home row / -1 away row, 0 neutral).
    Team terms ridge lam_e toward 0 (league mean); h ridge lam_h toward h0 (inf = fixed at h0)."""
    teams = sorted({t for g in train for t in (g["h"], g["a"])})
    ix = {t: i for i, t in enumerate(teams)}; T = len(teams)
    X = np.zeros((2 * len(train), 2 * T + 2)); y = np.zeros(2 * len(train))
    for k, g in enumerate(train):
        for j, (o, d, pts, sgn) in enumerate(((g["h"], g["a"], g["hp"], 1), (g["a"], g["h"], g["ap"], -1))):
            r = 2 * k + j
            X[r, ix[o]] = 1; X[r, T + ix[d]] = 1; X[r, 2 * T] = 1
            X[r, 2 * T + 1] = 0.0 if g["neutral"] else 0.5 * sgn
            y[r] = pts / g["poss"] * 100
    if math.isinf(lam_h):
        y = y - X[:, 2 * T + 1] * h0
        X = X[:, : 2 * T + 1]
        Rm = np.eye(2 * T + 1) * lam_e; Rm[2 * T, 2 * T] = 0
        b = np.linalg.solve(X.T @ X + Rm, X.T @ y)
        return ix, T, np.append(b, h0)
    Rm = np.eye(2 * T + 2) * lam_e; Rm[2 * T, 2 * T] = 0; Rm[2 * T + 1, 2 * T + 1] = lam_h
    prior = np.zeros(2 * T + 2); prior[2 * T + 1] = h0
    b = np.linalg.solve(X.T @ X + Rm, X.T @ y + Rm @ prior)
    return ix, T, b


def fit_pace(train, lam_p):
    """poss = mu + p_home + p_away, team terms ridge lam_p toward 0."""
    teams = sorted({t for g in train for t in (g["h"], g["a"])})
    ix = {t: i for i, t in enumerate(teams)}; T = len(teams)
    X = np.zeros((len(train), T + 1)); y = np.zeros(len(train))
    for k, g in enumerate(train):
        X[k, ix[g["h"]]] += 1; X[k, ix[g["a"]]] += 1; X[k, T] = 1; y[k] = g["poss"]
    Rm = np.eye(T + 1) * lam_p; Rm[T, T] = 0
    return ix, T, np.linalg.solve(X.T @ X + Rm, X.T @ y)


def recent_levels(train, freeze_iso, days):
    """(league possessions, league per-100 points) of finals in the last `days` before the freeze;
    None = season to date. Falls back to season to date below MIN_RECENT_GAMES."""
    if days is not None:
        lo = (date.fromisoformat(freeze_iso[:10]) - timedelta(days=days)).isoformat()
        q = [g for g in train if lo <= g["day"] < freeze_iso[:10]]
        if len(q) >= MIN_RECENT_GAMES:
            train = q
    return (float(np.mean([g["poss"] for g in train])),
            float(np.mean([(g["hp"] + g["ap"]) / 2 / g["poss"] * 100 for g in train])))


def project(effm, pacem, levels, g):
    """S1 projection for one game; None if either team is unrated."""
    (ix, T, b), (px, PT, pb) = effm, pacem
    if not all(t in ix and t in px for t in (g["h"], g["a"])):
        return None
    Lp, Le = levels
    poss = Lp + (pb[px[g["h"]]] + pb[px[g["a"]]])
    h = 0.0 if g["neutral"] else b[2 * T + 1]
    eh = Le + b[ix[g["h"]]] + b[T + ix[g["a"]]] + 0.5 * h
    ea = Le + b[ix[g["a"]]] + b[T + ix[g["h"]]] - 0.5 * h
    hp, ap = eh * poss / 100, ea * poss / 100
    out = {"total": float(hp + ap), "margin": float(hp - ap), "possessions": float(poss),
           "hca_points": float(h * poss / 100)}
    if not all(math.isfinite(v) for v in out.values()):
        raise FailClosed("NON_FINITE_PROJECTION")
    return out


# ------------------------------------------------------------------ point-in-time windows
def windows(games, rows):
    """(freeze, train, test-games-in-rows) for each freeze present in the baseline rows.
    The candidate is projected for exactly the baseline's (game, freeze) pairs."""
    want = defaultdict(set)
    for r in rows:
        want[r["freeze"]].add(r["id"])
    byid = {g["id"]: g for g in games}
    for fz in sorted(want):
        train = [g for g in games if g["day"] < fz]
        validate_games(train, fz)
        test = [byid[i] for i in sorted(want[fz]) if i in byid]
        if len(test) != len(want[fz]):
            raise FailClosed(f"ROW_GAME_MISSING:{fz}")
        yield fz, train, test


def project_grid(games, rows, h0, grid=GRID):
    """{spec_key: {(id): projection}} over the whole grid; pace and efficiency are separable."""
    eff, pace = defaultdict(dict), defaultdict(dict)
    for fz, train, test in windows(games, rows):
        lev = {d: recent_levels(train, fz, d) for d in grid["recent_days"]}
        effs = {(le, lh): fit_eff(train, le, lh, h0) for le in grid["lam_e"] for lh in grid["lam_h"]}
        paces = {lp: fit_pace(train, lp) for lp in grid["lam_p"]}
        for g in test:
            for d in grid["recent_days"]:
                for (le, lh), em in effs.items():
                    for lp, pm in paces.items():
                        p = project(em, pm, lev[d], g)
                        if p is not None:
                            eff[spec_key(le, lp, d, lh)][g["id"]] = p
    return eff


def spec_key(le, lp, d, lh):
    return f"lam_e={le:g}|lam_p={lp:g}|recent_days={d}|lam_h={lh:g}"


def parse_key(k):
    d = dict(x.split("=") for x in k.split("|"))
    return {"lam_e": float(d["lam_e"]), "lam_p": float(d["lam_p"]),
            "recent_days": None if d["recent_days"] == "None" else int(d["recent_days"]), "lam_h": float(d["lam_h"])}


def grid_scores(rows, proj, holdout_start=HOLDOUT_START):
    """Fit-split MAE per spec. Refuses to read a hold-out row."""
    fit_rows = [r for r in rows if r["day"] < holdout_start]
    out = {}
    for k, p in proj.items():
        q = [r for r in fit_rows if r["id"] in p]
        if len(q) != len(fit_rows):
            continue
        et = [r["act_total"] - p[r["id"]]["total"] for r in q]
        em = [r["act_margin"] - p[r["id"]]["margin"] for r in q]
        ep = [r["act_poss"] - p[r["id"]]["possessions"] for r in q]
        hm = [e for r, e in zip(q, em) if not r["neutral"]]
        out[k] = {"n": len(q), "total_mae": float(np.mean(np.abs(et))), "margin_mae": float(np.mean(np.abs(em))),
                  "total_bias": float(np.mean(et)), "home_margin_bias": float(np.mean(hm)),
                  "poss_bias": float(np.mean(ep)), "poss_mae": float(np.mean(np.abs(ep))),
                  "total_slope": float(np.polyfit([p[r["id"]]["total"] for r in q], [r["act_total"] for r in q], 1)[0]),
                  "margin_sd": float(np.std(em, ddof=1))}
        out[k]["objective"] = out[k]["total_mae"] + out[k]["margin_mae"]
    return out


def choose(scores):
    """Smallest fit-split total MAE + margin MAE; ties broken by key order."""
    if not scores:
        raise FailClosed("EMPTY_GRID")
    return min(sorted(scores), key=lambda k: round(scores[k]["objective"], 9))


# ------------------------------------------------------------------ hold-out scoring (once)
def score(rows, proj, params, holdout_start=HOLDOUT_START):
    if params["fit_days"][1] >= holdout_start:
        raise FailClosed("LEAKAGE")
    hold = [r for r in rows if r["day"] >= holdout_start and r["dk_total"] is not None]
    if not hold or any(r["id"] not in proj for r in hold):
        raise FailClosed("EMPTY_OR_MISSING_PROJECTION")
    out = {"n_holdout_dk_games": len(hold), "days": [hold[0]["day"], hold[-1]["day"]],
           "clusters": len({r["day"] for r in hold}), "primary": {}, "secondary": {}}
    tests = []
    for key in R.TARGETS:
        eb = [abs(r["act_" + key] - r["proj_" + key]) for r in hold]
        ec = [abs(r["act_" + key] - proj[r["id"]][key]) for r in hold]
        ed = [abs(r["act_" + key] - r["dk_" + key]) for r in hold]
        diff = [b - c for b, c in zip(eb, ec)]
        prim = R.cluster_boot(R.by_date(hold, diff))
        tests.append((f"S1_{key}", prim))
        out["primary"][f"S1_{key}"] = {
            "mae_baseline": round(float(np.mean(eb)), 3), "mae_candidate": round(float(np.mean(ec)), 3),
            "mae_dk": round(float(np.mean(ed)), 3), "baseline_minus_candidate_mae": prim,
            "baseline_minus_candidate_mae_game_clustered": R.cluster_boot(R.by_game(hold, diff))}
        out["secondary"][f"S1_{key}_vs_dk"] = {"dk_minus_candidate_mae": R.cluster_boot(R.by_date(hold, [d - c for d, c in zip(ed, ec)]))}
        out["secondary"][f"S1_{key}_bias"] = {"baseline": round(float(np.mean([r["act_" + key] - r["proj_" + key] for r in hold])), 3),
                                              "candidate": round(float(np.mean([r["act_" + key] - proj[r["id"]][key] for r in hold])), 3)}
        out["secondary"][f"S1_{key}_slope_actual_on_candidate"] = R.cluster_slope(
            hold, [proj[r["id"]][key] for r in hold], [r["act_" + key] for r in hold])
        out["secondary"][f"S1_{key}_signal_slope_vs_dk"] = R.cluster_slope(
            hold, [proj[r["id"]][key] - r["dk_" + key] for r in hold], [r["act_" + key] - r["dk_" + key] for r in hold])
    adj = R.holm([t[1]["p_two_sided"] for t in tests])
    for (name, t), a in zip(tests, adj):
        e = out["primary"][name]; e["holm_p"] = round(a, 5)
        gci = e["baseline_minus_candidate_mae_game_clustered"]["ci95"]
        e["verdict"] = "PASS" if (a < ALPHA and t["mean"] > 0 and t["ci95"][0] > 0 and gci[0] > 0) else "FAIL"
    nn = [r for r in hold if not r["neutral"]]
    out["secondary"]["home_margin_bias"] = {"n": len(nn),
        "baseline": round(float(np.mean([r["act_margin"] - r["proj_margin"] for r in nn])), 3),
        "candidate": round(float(np.mean([r["act_margin"] - proj[r["id"]]["margin"] for r in nn])), 3),
        "dk": round(float(np.mean([r["act_margin"] - r["dk_margin"] for r in nn])), 3)}
    out["secondary"]["possessions"] = {
        "baseline_bias": round(float(np.mean([r["act_poss"] - r["proj_poss"] for r in hold])), 3),
        "candidate_bias": round(float(np.mean([r["act_poss"] - proj[r["id"]]["possessions"] for r in hold])), 3),
        "baseline_mae": round(float(np.mean([abs(r["act_poss"] - r["proj_poss"]) for r in hold])), 3),
        "candidate_mae": round(float(np.mean([abs(r["act_poss"] - proj[r["id"]]["possessions"]) for r in hold])), 3)}
    mlr = [r for r in hold if r["ml"]]
    y = [1 if r["act_margin"] > 0 else 0 for r in mlr]
    ll = {"baseline": [R.logloss(R.phi(r["proj_margin"] / R.SD_FROZEN_MARGIN), v) for r, v in zip(mlr, y)],
          "S1": [R.logloss(R.phi(proj[r["id"]]["margin"] / params["sd_margin"]), v) for r, v in zip(mlr, y)],
          "dk_novig": [R.logloss(R.novig_home(r["ml"]), v) for r, v in zip(mlr, y)]}
    out["secondary"]["ml_logloss"] = {"n": len(mlr), **{k: round(float(np.mean(v)), 5) for k, v in ll.items()},
        "baseline_minus_S1": R.cluster_boot(R.by_date(mlr, [b - c for b, c in zip(ll["baseline"], ll["S1"])])),
        "dk_minus_S1": R.cluster_boot(R.by_date(mlr, [d - c for d, c in zip(ll["dk_novig"], ll["S1"])]))}
    return out


def secondary_pit_arm(scores, chosen):
    """Best finite lam_h (estimated, shrunk HCA) at the chosen lam_e/lam_p/recent_days. Reported
    on the hold-out as a secondary read only (no test, no promotion)."""
    c = parse_key(chosen)
    ks = [k for k in scores if all(parse_key(k)[f] == c[f] for f in ("lam_e", "lam_p", "recent_days"))
          and not math.isinf(parse_key(k)["lam_h"])]
    k = choose({q: scores[q] for q in ks})
    return {"spec_key": k, "lam_h": parse_key(k)["lam_h"], "sd_margin": scores[k]["margin_sd"], "fit_split": scores[k]}


def secondary_reads(rows, proj, sd, holdout_start=HOLDOUT_START):
    hold = [r for r in rows if r["day"] >= holdout_start and r["dk_total"] is not None]
    nn = [r for r in hold if not r["neutral"]]
    diff = [abs(r["act_margin"] - r["proj_margin"]) - abs(r["act_margin"] - proj[r["id"]]["margin"]) for r in hold]
    return {"margin_mae": round(float(np.mean([abs(r["act_margin"] - proj[r["id"]]["margin"]) for r in hold])), 3),
            "baseline_minus_candidate_margin_mae": R.cluster_boot(R.by_date(hold, diff)),
            "home_margin_bias": round(float(np.mean([r["act_margin"] - proj[r["id"]]["margin"] for r in nn])), 3),
            "mean_hca_points_applied": round(float(np.mean([proj[r["id"]]["hca_points"] for r in nn])), 3)}


# ------------------------------------------------------------------ forward test (FORWARD_PREREG.md)
FORWARD_START = "2027-01-02"
FORWARD_FIRST_FREEZE = "2026-11-12"
FORWARD_N = 800
FORWARD_END = "2027-03-08"


def forward_rows(games, start=FORWARD_START, first=FORWARD_FIRST_FREEZE):
    """Baseline replica rows from one source (Torvik 2027 super_sked), kept only for games on or
    after the forward start. No market data."""
    validate_games(games)
    rows = R.build_rows(games, {}, first=first)
    return [r for r in rows if r["day"] >= start]


def score_forward(rows, proj, today, n_target=FORWARD_N, end=FORWARD_END, start=FORWARD_START):
    """Primary rule only, all eligible forward rows. Refuses to score early."""
    if any(r["day"] < start for r in rows):
        raise FailClosed("PRE_FORWARD_ROW")
    if len(rows) < n_target and today < end:
        raise FailClosed(f"NOT_DUE:{len(rows)}<{n_target} before {end}")
    rows = sorted(rows, key=lambda r: (r["tip"], str(r["id"])))[:n_target]
    if not rows or any(r["id"] not in proj for r in rows):
        raise FailClosed("EMPTY_OR_MISSING_PROJECTION")
    out, tests = {"n": len(rows), "days": [rows[0]["day"], rows[-1]["day"]], "primary": {}}, []
    for key in R.TARGETS:
        diff = [abs(r["act_" + key] - r["proj_" + key]) - abs(r["act_" + key] - proj[r["id"]][key]) for r in rows]
        prim = R.cluster_boot(R.by_date(rows, diff)); tests.append((f"S1_{key}", prim))
        out["primary"][f"S1_{key}"] = {"baseline_minus_candidate_mae": prim,
                                       "baseline_minus_candidate_mae_game_clustered": R.cluster_boot(R.by_game(rows, diff))}
    for (name, t), a in zip(tests, R.holm([t[1]["p_two_sided"] for t in tests])):
        e = out["primary"][name]; e["holm_p"] = round(a, 5)
        g = e["baseline_minus_candidate_mae_game_clustered"]["ci95"]
        e["verdict"] = "PASS" if (a < ALPHA and t["ci95"][0] > 0 and g[0] > 0) else "FAIL"
    return out


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def prereg_params_sha(path):
    m = re.search(r"params sha256: `([0-9a-f]{64})`", open(path).read())
    return m.group(1) if m else None


def _games(x):
    lines = json.load(open(x.lines))
    return validate_games(S.load_games(json.load(open(x.boxes)), lines))


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("cmd", choices=["prior", "grid", "fit", "score", "forward"])
    a.add_argument("--torvik", nargs="*"); a.add_argument("--boxes"); a.add_argument("--lines"); a.add_argument("--rows")
    a.add_argument("--prior"); a.add_argument("--grid"); a.add_argument("--params"); a.add_argument("--prereg")
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    if x.cmd in ("score", "forward") and prereg_params_sha(x.prereg) != sha(x.params):
        raise SystemExit("PARAMS_NOT_PREREGISTERED")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if x.cmd == "prior":
        res = hca_prior({os.path.basename(p): load_torvik(p) for p in x.torvik})
        res["sources_sha256"] = {os.path.basename(p): sha(p) for p in x.torvik}
    elif x.cmd == "grid":
        rows = json.load(open(x.rows)); fit_rows, _ = R.split(rows)
        h0 = json.load(open(x.prior))["h0_per100"]
        proj = project_grid(_games(x), fit_rows, h0)      # fit-split freezes and rows only
        res = {"label": "CBB_S1_GRID_FIT_SPLIT_ONLY_PAPER_0U", "generated_utc": stamp, "h0_per100": h0,
               "scores": grid_scores(fit_rows, proj)}
    elif x.cmd == "fit":
        gr = json.load(open(x.grid)); k = choose(gr["scores"])
        res = {"spec_key": k, **parse_key(k), "h0_per100": gr["h0_per100"], "sd_margin": gr["scores"][k]["margin_sd"],
               "fit_split": gr["scores"][k], "fit_days": ["2026-11-12", "2026-12-05"], "generated_utc": stamp}
        res["lam_h"] = None if math.isinf(res["lam_h"]) else res["lam_h"]
        res["secondary_pit_hca"] = secondary_pit_arm(gr["scores"], k)
    elif x.cmd == "forward":
        p = json.load(open(x.params)); lh = math.inf if p["lam_h"] is None else p["lam_h"]
        games = load_torvik(x.torvik[0]); rows = forward_rows(games)
        grid = {"lam_e": (p["lam_e"],), "lam_p": (p["lam_p"],), "recent_days": (p["recent_days"],), "lam_h": (lh,)}
        proj = project_grid(games, rows, p["h0_per100"], grid)[spec_key(p["lam_e"], p["lam_p"], p["recent_days"], lh)]
        res = {"label": "CBB_S1_FORWARD_PAPER_0U", "generated_utc": stamp, "params_sha256": sha(x.params),
               "source_sha256": sha(x.torvik[0]), **score_forward(rows, proj, stamp[:10])}
    else:
        p = json.load(open(x.params)); rows = json.load(open(x.rows))
        lh = math.inf if p["lam_h"] is None else p["lam_h"]
        grid = {"lam_e": (p["lam_e"],), "lam_p": (p["lam_p"],), "recent_days": (p["recent_days"],), "lam_h": (lh,)}
        proj = project_grid(_games(x), rows, p["h0_per100"], grid)[spec_key(p["lam_e"], p["lam_p"], p["recent_days"], lh)]
        res = {"label": "CBB_S1_HOLDOUT_PAPER_0U", "generated_utc": stamp, "params_sha256": sha(x.params),
               **score(rows, proj, p)}
        sp = p["secondary_pit_hca"]
        g2 = dict(grid, lam_h=(sp["lam_h"],))
        p2 = project_grid(_games(x), rows, p["h0_per100"], g2)[spec_key(p["lam_e"], p["lam_p"], p["recent_days"], sp["lam_h"])]
        res["secondary"]["S1h_pit_hca_margin"] = {"lam_h": sp["lam_h"], **secondary_reads(rows, p2, sp["sd_margin"])}
        res["secondary"]["S1_mean_hca_points_applied"] = secondary_reads(rows, proj, p["sd_margin"])["mean_hca_points_applied"]
    json.dump(res, open(x.out, "w"), indent=1, sort_keys=True)
    print(x.out)


if __name__ == "__main__":
    main()
