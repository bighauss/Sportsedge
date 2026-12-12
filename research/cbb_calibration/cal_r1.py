"""CAL-R1: preregistered CBB probability calibration repair (PREREG_CBB_CALIBRATION_REPAIR.md).

PAPER / 0u. A challenger layer after the frozen pricer; the frozen model and pricer are untouched.
    logit(q_rep) = logit(q_dk) + K * (logit(q_model) - logit(q_dk)),  K = 0.5 (fixed prior, not fitted)
q_* are win probabilities conditional on no push; the frozen push probability is kept.
Public ledger rows carry no price information (with K public, p_rep would reveal the DK price);
private rows (0600 archive) carry p_dk / price / p_rep, committed to by sha256 in the public row.
"""
import hashlib, json, math, random

K = 0.5
SENSITIVITY_K = (0.3, 0.7)          # reported, never selectable
SEED, N_BOOT, N_GAMES, HARM_AT = 20261212, 10000, 150, 75
MIN_GAMES, MAX_GAME_SHARE = 30, 0.10   # Ruling 08-01 floors; ESS(rho=1) = games at equal weights
CALIB_SLOPE_BAND, CALIB_INTERCEPT_BAND = (0.80, 1.25), (-0.125, 0.125)
FAMILY = {"moneyline": "moneyline", "spread": "spread", "total": "total",
          "team_total_home": "team_total", "team_total_away": "team_total"}
FAMILY_WEIGHT = {"moneyline": 0.25, "spread": 0.25, "total": 0.25, "team_total": 0.25}


def _lg(p): return math.log(p / (1 - p))
def _ex(x): return 1 / (1 + math.exp(-x))


def shrink(p_win, p_push, p_dk, k=K):
    p_loss = 1 - p_win - p_push
    if not (0 < p_win < 1 and 0 <= p_push < 1 and p_loss > 0 and 0 < p_dk < 1):
        raise ValueError("CAL_R1_DEGENERATE_PROBABILITY")
    q = _ex(_lg(p_dk) + k * (_lg(p_win / (p_win + p_loss)) - _lg(p_dk)))
    return q * (1 - p_push), p_push, (1 - q) * (1 - p_push)


def sha_canonical(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def private_row(ev, capture_sha256):
    """One priced side from cbb_run_it.ev_report_rows -> private CAL-R1 row (stays in the 0600 archive)."""
    if ev["market"] not in FAMILY:
        raise ValueError("CAL_R1_MARKET_OUT_OF_SCOPE:" + str(ev["market"]))
    pw, pu, pd = ev["model_prob"], ev["push"], ev["market_novig"]
    row = {k: ev[k] for k in ("game_id", "market", "line", "side", "book", "captured_utc")}
    row.update(family=FAMILY[ev["market"]], capture_sha256=capture_sha256, price=ev["price"],
               p_model_win=pw, p_push=pu, p_dk=pd, p_rep=shrink(pw, pu, pd)[0],
               p_rep_k03=shrink(pw, pu, pd, 0.3)[0], p_rep_k07=shrink(pw, pu, pd, 0.7)[0], outcome=None)
    return row


def public_row(priv):
    """Repo-ledger row: identity, capture hash, frozen model probability, commitment; no price info."""
    pub = {k: priv[k] for k in ("game_id", "market", "family", "line", "side", "book", "captured_utc",
                                 "capture_sha256", "p_model_win", "p_push", "outcome")}
    pub["private_row_sha256"] = sha_canonical(priv)
    return pub


def _ll(q, won): return math.log(q if won else 1 - q)


def _cond(r, key):
    return r[key] / (1 - r["p_push"]) if key != "p_dk" else r["p_dk"]


def _logit_fit(xs, ys, ws, iters=25):
    """Weighted logistic y ~ c + b*x by Newton-Raphson; returns (b, c)."""
    b, c = 1.0, 0.0
    for _ in range(iters):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y, w in zip(xs, ys, ws):
            p = _ex(c + b * x); d = w * (y - p); v = w * p * (1 - p)
            g0 += d; g1 += d * x; h00 += v; h01 += v * x; h11 += v * x * x
        det = h00 * h11 - h01 * h01
        if det <= 1e-12:
            break
        c += (h11 * g0 - h01 * g1) / det; b += (h00 * g1 - h01 * g0) / det
    return b, c


def _ci(vals):
    s = sorted(vals); n = len(s)
    return s[int(0.025 * (n - 1))], s[int(math.ceil(0.975 * (n - 1)))]


def reads(rows, n_boot=N_BOOT, seed=SEED):
    """Reads A (repair vs raw), B (two-sided calibration), C (edge vs DK). Pushes excluded, counted."""
    graded = [r for r in rows if r["outcome"] in ("win", "loss")]
    games = {}
    for r in graded:
        games.setdefault(r["game_id"], []).append(r)
    ids = sorted(games)
    out = {"games": len(ids), "rows": len(graded), "push_rows_excluded": sum(r["outcome"] == "push" for r in rows),
           "K": K, "seed": seed, "n_boot": n_boot}

    def a_game(rs):
        return sum(_ll(_cond(r, "p_rep"), r["outcome"] == "win") - _ll(_cond(r, "p_model_win"), r["outcome"] == "win")
                   for r in rs) / len(rs)

    def c_game(rs):
        fam = {}
        for r in rs:
            fam.setdefault(r["family"], []).append(
                _ll(_cond(r, "p_rep"), r["outcome"] == "win") - _ll(r["p_dk"], r["outcome"] == "win"))
        tw = sum(FAMILY_WEIGHT[f] for f in fam)
        return sum(FAMILY_WEIGHT[f] * sum(v) / len(v) for f, v in fam.items()) / tw

    def b_fit(sample):
        xs, ys, ws = [], [], []
        for g in sample:
            for r in games[g]:
                xs.append(_lg(_cond(r, "p_rep"))); ys.append(r["outcome"] == "win"); ws.append(1 / len(games[g]))
        return _logit_fit(xs, ys, ws)

    if len(ids) < MIN_GAMES or 1 / max(len(ids), 1) > MAX_GAME_SHARE:
        for x in "ABC":
            out[x] = {"verdict": "INCONCLUSIVE", "reason": "BELOW_RULING_08_01_FLOOR"}
        return out
    A = {g: a_game(games[g]) for g in ids}; Cg = {g: c_game(games[g]) for g in ids}
    rnd = random.Random(seed); bootA, bootC, bootB = [], [], []
    for _ in range(n_boot):
        s = [ids[rnd.randrange(len(ids))] for _ in ids]
        bootA.append(sum(A[g] for g in s) / len(s)); bootC.append(sum(Cg[g] for g in s) / len(s))
        bootB.append(b_fit(s))
    def mean_read(point, boot):
        lo, hi = _ci(boot)
        v = "VALIDATED" if lo > 0 else "FAILED" if hi < 0 else "INCONCLUSIVE"
        return {"mean_logscore_diff_per_game": point, "ci95": [lo, hi], "verdict": v}
    out["A"] = mean_read(sum(A.values()) / len(ids), bootA)
    out["C"] = mean_read(sum(Cg.values()) / len(ids), bootC)
    b, c = b_fit(ids); bl, bh = _ci([x[0] for x in bootB]); cl, ch = _ci([x[1] for x in bootB])
    sb, ib = CALIB_SLOPE_BAND, CALIB_INTERCEPT_BAND
    inside = sb[0] <= bl and bh <= sb[1] and ib[0] <= cl and ch <= ib[1]
    outside = bh < sb[0] or bl > sb[1] or ch < ib[0] or cl > ib[1]
    out["B"] = {"slope": b, "slope_ci95": [bl, bh], "intercept": c, "intercept_ci95": [cl, ch],
                "verdict": "VALIDATED" if inside else "FAILED" if outside else "INCONCLUSIVE"}
    return out
