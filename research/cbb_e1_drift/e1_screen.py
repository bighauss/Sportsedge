"""CBB-E1 design screen: baseline vs P1 vs E1 on the P1 chronological split. PAPER / 0u.

Same point-in-time ridge replica, windows and split as research/cbb_pace_p1/screen.py (imported
unchanged); the three arms differ only in the pace / efficiency rescale. Inputs are private
CBBD captures (games/teams box scores and lines); output is aggregate metrics and counts only,
never per-game lines or prices.

    python research/cbb_e1_drift/e1_screen.py --boxes BOXES.json --lines LINES.json \
        --first-window 2025-11-24 --holdout-start 2026-01-15 --out REPORT_LOCAL.json

Preregistered rule (section 2): (1) E1 total bias in [-0.75, +0.75]; (2) E1 total MAE strictly
below both baseline and P1; (3) E1 Over/Under log loss and Brier below the baseline's against the
DraftKings closing total, with DK no-vig as benchmark. CBBD `lines` carry no Over/Under prices,
so the DK no-vig part of (3) is NO_DATA (never assumed at -110).
"""
import argparse, hashlib, json, os, sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
import e1 as E1  # noqa: E402
P1 = E1.P1
# P1's screen imports `p1` by name; give it P1's directory only while loading it.
sys.path.insert(0, os.path.join(_HERE, "..", "cbb_pace_p1"))
try:
    PS = E1._load("cbb_p1_screen", os.path.join(_HERE, "..", "cbb_pace_p1", "screen.py"))
finally:
    sys.path.pop(0)
SEED, N_BOOT = 20261224, 2000
BIAS_LIMIT = 0.75
ARMS = ("base", "p1", "e1")


def _prior_rows(train):
    # Historical CBBD finals carry no capture time; as in P1's screen the tip is the capture time,
    # and every train game is on a UTC day strictly before the freeze day.
    return [{"possessions": g["poss"], "home_points": g["hp"], "away_points": g["ap"],
             "tipoff_utc": g["tip"], "final_captured_utc": g["tip"]} for g in train]


def project_window(train, test, freeze_iso):
    """Baseline, P1 and E1 projections for one window; every test game gets a status."""
    freeze = P1._z(freeze_iso)
    if any(P1._z(g["tip"]) >= freeze for g in train):
        raise ValueError("E1_LEAK:TRAIN_GAME_AT_OR_AFTER_FREEZE")
    if any(P1._z(g["tip"]) < freeze for g in test):
        raise ValueError("E1_LEAK:TEST_GAME_BEFORE_FREEZE")
    ix, T, beta = PS.fit_ratings(train)
    pace = defaultdict(list)
    for g in train:
        pace[g["h"]].append(g["poss"]); pace[g["a"]].append(g["poss"])
    lp = float(np.mean([g["poss"] for g in train]))
    prior = _prior_rows(train)
    rp = P1.recent_league_pace(prior, freeze_iso)
    rr = E1.recent_league_ppp(prior, freeze_iso)
    ps = E1.season_league_ppp(prior, freeze_iso)
    rows = []
    for g in test:
        if min(len(pace[g["h"]]), len(pace[g["a"]])) < PS.MIN_TEAM_GAMES or g["h"] not in ix or g["a"] not in ix:
            rows.append({"g": g, "status": "NO_MODEL:TEAM_GAMES_THIN"}); continue
        poss = np.mean(pace[g["h"]]) * np.mean(pace[g["a"]]) / lp
        hca = 0.0 if g["neutral"] else beta[2 * T + 1] * poss / 100
        eh = beta[ix[g["h"]]] + beta[T + ix[g["a"]]] + beta[2 * T]
        ea = beta[ix[g["a"]]] + beta[T + ix[g["h"]]] + beta[2 * T]
        base = {"home_points": eh * poss / 100 + hca / 2, "away_points": ea * poss / 100 - hca / 2,
                "possessions": poss, "hca_applied": hca}
        base.update(margin=base["home_points"] - base["away_points"], total=base["home_points"] + base["away_points"])
        if rp is None:
            rows.append({"g": g, "status": "NO_MODEL:RECENT_PACE_THIN", "base": base}); continue
        p1 = P1.rescale(base, lp, rp)
        if rr is None:
            rows.append({"g": g, "status": "NO_MODEL:RECENT_EFF_THIN", "base": base, "p1": p1}); continue
        rows.append({"g": g, "status": "PROJECTED", "base": base, "p1": p1,
                     "e1": E1.rescale(base, lp, rp, ps, rr)})
    return rows


def run(games, first_window, holdout_start, last_day):
    rows, d = [], first_window
    while d <= last_day:
        end = d + timedelta(days=PS.STEP_DAYS)
        train = [g for g in games if g["day"] < d.isoformat()]
        test = [g for g in games if d.isoformat() <= g["day"] < end.isoformat()]
        if test and not train:
            rows += [{"g": g, "status": "NO_MODEL:NO_PRIOR_FINALS"} for g in test]
        elif test:
            rows += project_window(train, test, d.isoformat() + "T00:00:00Z")
        d = end
    fit = [r for r in rows if r["g"]["day"] < holdout_start.isoformat()]
    hold = [r for r in rows if r["g"]["day"] >= holdout_start.isoformat()]
    return fit, hold


def total_sd(rows, arm):
    t = [r["g"]["hp"] + r["g"]["ap"] - r[arm]["total"] for r in rows]
    return float(np.std(t, ddof=1)) if len(t) > 1 else None


def ou_prob(mu, sd, line):
    """P(over | not push) for a normal total rounded to integers (P1's push convention)."""
    po, pu = P1._over(mu, sd, line)
    return po / (1 - pu)


def _cluster_boot(days, stat, rng, n=N_BOOT):
    """Game-date cluster bootstrap: resample slate dates with replacement."""
    uniq = sorted(set(days)); by = defaultdict(list)
    for i, d in enumerate(days):
        by[d].append(i)
    out = []
    for _ in range(n):
        pick = rng.integers(0, len(uniq), len(uniq))
        idx = [i for k in pick for i in by[uniq[k]]]
        out.append(stat(np.array(idx)))
    return np.array(out)


def _ci(point, draws):
    return {"point": round(float(point), 4), "ci95": [round(float(np.percentile(draws, 2.5)), 4),
                                                      round(float(np.percentile(draws, 97.5)), 4)]}


def reads(hold, sd):
    rng = np.random.default_rng(SEED)
    out = {"n_attempted": len(hold), "status_counts": dict(Counter(r["status"] for r in hold))}
    q = [r for r in hold if r["status"] == "PROJECTED"]
    out["n_projected"] = len(q)
    if not q:
        return out
    days = [r["g"]["day"] for r in q]
    act = np.array([r["g"]["hp"] + r["g"]["ap"] for r in q], float)
    res = {a: act - np.array([r[a]["total"] for r in q]) for a in ARMS}
    for a in ARMS:
        out[a] = {"total_bias": round(float(res[a].mean()), 3), "total_mae": round(float(np.abs(res[a]).mean()), 3)}
    out["e1_total_bias_ci"] = _ci(res["e1"].mean(), _cluster_boot(days, lambda i: res["e1"][i].mean(), rng))
    for ref in ("base", "p1"):
        diff = np.abs(res["e1"]) - np.abs(res[ref])
        out["e1_minus_%s_total_mae_ci" % ref] = _ci(diff.mean(), _cluster_boot(days, lambda i: diff[i].mean(), rng))
    # (3) Over/Under at the DK closing total; pushes (actual == integer line) excluded and counted.
    dk = [r for r in q if r["g"]["dk"]]
    nopush = [r for r in dk if r["g"]["hp"] + r["g"]["ap"] != r["g"]["dk"][1]]
    out["ou"] = {"n_with_dk_total": len(dk), "n_push_excluded": len(dk) - len(nopush),
                 "sd_from_fit_split": {a: (round(sd[a], 3) if sd[a] else None) for a in ("base", "e1")},
                 "dk_novig_benchmark": "NO_DATA:CBBD_LINES_HAVE_NO_DK_OVER_UNDER_PRICES"}
    if nopush and sd["base"] and sd["e1"]:
        y = np.array([1.0 if r["g"]["hp"] + r["g"]["ap"] > r["g"]["dk"][1] else 0.0 for r in nopush])
        dd = [r["g"]["day"] for r in nopush]
        ll, br = {}, {}
        for a in ("base", "e1"):
            p = np.clip([ou_prob(r[a]["total"], sd[a], r["g"]["dk"][1]) for r in nopush], 1e-6, 1 - 1e-6)
            ll[a] = -(y * np.log(p) + (1 - y) * np.log(1 - p)); br[a] = (p - y) ** 2
            out["ou"][a] = {"log_loss": round(float(ll[a].mean()), 4), "brier": round(float(br[a].mean()), 4)}
        dl, db = ll["e1"] - ll["base"], br["e1"] - br["base"]
        out["ou"]["e1_minus_base_log_loss_ci"] = _ci(dl.mean(), _cluster_boot(dd, lambda i: dl[i].mean(), rng))
        out["ou"]["e1_minus_base_brier_ci"] = _ci(db.mean(), _cluster_boot(dd, lambda i: db[i].mean(), rng))
    return out


def verdict(r):
    """Preregistered rule; returns (verdict, per-criterion statuses)."""
    if not r.get("n_projected"):
        return "NO_DATA", {"c1": "NO_DATA", "c2": "NO_DATA", "c3": "NO_DATA"}
    e, b, p = r["e1"], r["base"], r["p1"]
    c1 = "PASS" if abs(e["total_bias"]) <= BIAS_LIMIT else "FAIL"
    c2 = "PASS" if e["total_mae"] < b["total_mae"] and e["total_mae"] < p["total_mae"] else "FAIL"
    ou = r.get("ou", {})
    if "e1" not in ou:
        c3 = "NO_DATA"
    elif ou["e1"]["log_loss"] < ou["base"]["log_loss"] and ou["e1"]["brier"] < ou["base"]["brier"]:
        c3 = "PASS_VS_BASELINE;DK_NOVIG_NO_DATA"
    else:
        c3 = "FAIL"
    crit = {"c1": c1, "c2": c2, "c3": c3}
    if "FAIL" in crit.values():
        return "KILLED", crit
    # Without DK Over/Under prices criterion 3 can never be completed, so E1 cannot pass here.
    return "NOT_KILLED_INCOMPLETE:" + ("C3_DK_NOVIG_NO_DATA" if c3 != "NO_DATA" else "C3_NO_DATA"), crit


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--boxes", required=True); a.add_argument("--lines", required=True)
    a.add_argument("--first-window", required=True); a.add_argument("--holdout-start", required=True)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    if "_LOCAL" not in os.path.basename(x.out):
        raise SystemExit("E1_OUT_MUST_BE_LOCAL: report name must contain _LOCAL")
    boxes, lines = json.load(open(x.boxes)), json.load(open(x.lines))
    games = PS.load_games(boxes, lines)
    if not games:
        raise SystemExit("NO_DATA: no loadable games")
    last = date.fromisoformat(max(g["day"] for g in games))
    fit, hold = run(games, date.fromisoformat(x.first_window), date.fromisoformat(x.holdout_start), last)
    fitp = [r for r in fit if r["status"] == "PROJECTED"]
    sd = {arm: total_sd(fitp, arm) for arm in ARMS}
    rep = {"label": "CBB_E1_DESIGN_SCREEN_PAPER_0U", "prereg": E1.PREREG, "prereg_sha256": E1.PREREG_SHA256,
           "inputs_sha256": {"boxes": _sha(x.boxes), "lines": _sha(x.lines)},
           "box_game_ids": len({b.get("gameId") for b in boxes}), "games_loaded": len(games),
           "fit_split": {"n_attempted": len(fit), "n_projected": len(fitp),
                         "total_sd": {k: (round(v, 3) if v else None) for k, v in sd.items()}},
           "holdout": reads(hold, sd),
           "params": {"lambda": PS.LAMBDA, "step_days": PS.STEP_DAYS, "recent_pace_days": P1.RECENT_DAYS,
                      "recent_eff_days": E1.RECENT_EFF_DAYS, "min_recent_games": E1.MIN_RECENT_EFF_GAMES,
                      "bias_limit": BIAS_LIMIT, "seed": SEED, "n_boot": N_BOOT,
                      "first_window": x.first_window, "holdout_start": x.holdout_start},
           "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    rep["verdict"], rep["criteria"] = verdict(rep["holdout"])
    with open(x.out, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    os.chmod(x.out, 0o600)
    print(rep["verdict"], json.dumps(rep["criteria"]))


if __name__ == "__main__":
    main()
