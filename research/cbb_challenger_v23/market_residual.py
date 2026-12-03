"""CBB v2.3 market-residual challenger (research only; PAPER / 0u / NON_COUNTED).
Target: residual = actual outcome - pregame market expectation (margin: -spread_home; total: close total).
Predictor (walk-forward ridge, weekly refit, PRIOR games only):
  r ~ a + c_home*h + c_neu*neutral + b*(model - market) + team ATS/OU offsets (ridge lam_team)
The model term uses frozen v2.2 predictions (point-in-time). Benchmark: the SAME market snapshot (residual = 0).
Market rows: DraftKings (id 100) preferred, else ESPN BET (id 58); book recorded per row; D5-conflict rows dropped."""
import sys, os, collections, json, math
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "cbb_calibration_audit")); sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22"))
import challenger_v2 as c2, evaluate_v2 as ev, challenger_v22 as v, evaluate_v22 as e22


def market_rows(tab, kind):
    out = []
    for x in tab:
        od = x["g"].get("odds", {})
        book = "DraftKings" if "DraftKings" in od else ("ESPN BET" if "ESPN BET" in od else None)
        if not book:
            continue
        cl = od[book]["close"]
        if not e22.consistent(cl):
            continue
        if kind == "margin":
            mk, act, mod = -cl["spread_home"], x["am"], x["m"]
            pr = (cl["spread_home_price"], cl["spread_away_price"])
        else:
            if cl["total"] is None:
                continue
            mk, act, mod = cl["total"], x["at"], x["t"]
            pr = (cl["over_price"], cl["under_price"])
        out.append(dict(g=x["g"], book=book, market=mk, actual=act, model=mod, prices=pr))
    return out


def fit(train, kind, lam_team, use_model=True, use_team=True):
    teams = sorted({r["g"]["home"] for r in train} | {r["g"]["away"] for r in train}); ix = {t: i for i, t in enumerate(teams)}; n = len(teams)
    k = 4 + (2 * n if use_team else 0)
    A = np.zeros((k, k)); b = np.zeros(k)
    for r in train:
        g = r["g"]
        iv = [(0, 1.0)]
        if not g["neutral"]:
            iv.append((1, 1.0))
        if use_model:
            iv.append((3, r["model"] - r["market"]))
        if use_team:
            if kind == "margin":
                iv += [(4 + ix[g["home"]], 1.0), (4 + ix[g["away"]], -1.0)]
            else:
                iv += [(4 + n + ix[g["home"]], 1.0), (4 + n + ix[g["away"]], 1.0)]
        y = r["actual"] - r["market"]
        idx = np.array([i for i, _ in iv]); val = np.array([x for _, x in iv])
        A[np.ix_(idx, idx)] += np.outer(val, val); b[idx] += val * y
    P = np.full(k, float(lam_team)); P[:4] = 1e-3; P[2] = 1.0
    w = np.linalg.solve(A + np.diag(P), b)
    return dict(w=w, ix=ix, n=n, use_model=use_model, use_team=use_team)


def predict(m, r, kind):
    g = r["g"]; w = m["w"]; v_ = w[0] + w[1] * (0 if g["neutral"] else 1)
    if m["use_model"]:
        v_ += w[3] * (r["model"] - r["market"])
    if m["use_team"]:
        n = m["n"]; ix = m["ix"]
        if kind == "margin":
            v_ += (w[4 + ix[g["home"]]] if g["home"] in ix else 0) - (w[4 + ix[g["away"]]] if g["away"] in ix else 0)
        else:
            v_ += (w[4 + n + ix[g["home"]]] if g["home"] in ix else 0) + (w[4 + n + ix[g["away"]]] if g["away"] in ix else 0)
    return v_


def walk(rows, kind, lam_team, start, use_model=True, use_team=True, refit_days=7, min_train=500):
    rows = sorted(rows, key=lambda r: (r["g"]["utc"], r["g"]["id"])); out = []; m = None; md = None
    byday = collections.defaultdict(list)
    for r in rows:
        byday[r["g"]["d"]].append(r)
    for d in sorted(byday):
        if d < start:
            continue
        if m is None or (d - md).days >= refit_days:
            tr = [r for r in rows if r["g"]["d"] < d]
            if len(tr) < min_train:
                continue
            m, md = fit(tr, kind, lam_team, use_model, use_team), d
        for r in byday[d]:
            out.append(dict(r, pred_resid=predict(m, r, kind), refit=md))
    return out


def score(out, thr):
    if not out:
        return {}
    e_mk = np.array([r["actual"] - r["market"] for r in out]); e_ch = np.array([r["actual"] - r["market"] - r["pred_resid"] for r in out])
    bets = []
    for r in out:
        if abs(r["pred_resid"]) < thr or r["actual"] == r["market"] or None in r["prices"]:
            continue
        side_hi = r["pred_resid"] > 0; price = r["prices"][0] if side_hi else r["prices"][1]
        win = (r["actual"] > r["market"]) == side_hi
        bets.append((price / 100 if price > 0 else 100 / -price) if win else -1.0)
    return dict(n=len(out), market_mae=float(np.mean(abs(e_mk))), challenger_mae=float(np.mean(abs(e_ch))),
                market_rmse=float(np.sqrt(np.mean(e_mk ** 2))), challenger_rmse=float(np.sqrt(np.mean(e_ch ** 2))),
                paper_bets=len(bets), paper_roi=float(np.mean(bets)) if bets else None,
                paper_win_rate=float(np.mean([b > 0 for b in bets])) if bets else None)
