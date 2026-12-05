"""C1: market-relative calibration challenger for card probabilities (PREREG_c1_calibration.md). PAPER / 0u.

C1(p) = market_p + w * (model_p - market_p), one global w, fitted ONCE on chronological historical card slates
(graded pool, slate dates <= 2026-12-03) by log loss on a 0.00..1.00 grid (step 0.01), then frozen.
Paired controls on every scored row: MARKET (w = 0, the card's no-vig market_p) and FROZEN model (w = 1).
The frozen engine and its cards are untouched; C1 is computed beside them.

Forward scoring uses only slates dated after the freeze, and only rows whose game tipped strictly after the
card's independent receipt time (Drive createdTime). All priced rows are kept (fixed universe); the 1H and
long-shot subsets are predefined DIAGNOSTICS, never live suppression.

  fit   --pool graded_pool.csv --through 2026-12-03 --out c1_params.json
  score --params c1_params.json --slate ROWS.json:YYYY-MM-DD:RECEIPT_UTC [...] --out c1_forward.json
        (ROWS.json from grade_cards.py --rows-out; RECEIPT_UTC = card file Drive createdTime, ISO-8601 Z)
"""
import argparse, collections, csv, datetime as dt, hashlib, json, math, random
from pathlib import Path

SEED, REPS = 20261206, 2000
FREEZE_DATE = "2026-12-05"           # forward slates must be dated strictly after this
STOP_ROWS, STOP_GAMES, STOP_DATE = 600, 60, "2027-01-31"
ALPHA = 0.05 / 2                     # k = 2 primary comparisons (C1 vs market, C1 vs frozen model)
LONGSHOT = 400                       # American price >= +400


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def c1(w, model, market):
    return market + w * (model - market)


def fit_w(rows):
    best = None
    for i in range(101):
        w = i / 100
        v = sum(ll(c1(w, r["model_p"], r["market_p"]), r["y"]) for r in rows) / len(rows)
        if best is None or v < best[1] - 1e-12:
            best = (w, v)
    return best


def pool_rows(path, through):
    out = []
    for r in csv.DictReader(open(path)):
        if r["market_p"] and r["outcome"] in ("WIN", "LOSS") and r["date"] <= through:
            out.append(dict(date=r["date"], game=f'{r["date"]}|{r["game"]}', family=r["family_group"],
                            model_p=float(r["model_p"]), market_p=float(r["market_p"]), y=float(r["outcome"] == "WIN")))
    return out


def fit(a):
    rows = pool_rows(a.pool, a.through)
    w, v = fit_w(rows)
    dates = sorted({r["date"] for r in rows})
    rolling = []                                             # chronological development check (historical, exposed)
    for i in range(1, len(dates)):
        tr = [r for r in rows if r["date"] < dates[i]]; te = [r for r in rows if r["date"] == dates[i]]
        wi = fit_w(tr)[0]
        rolling.append(dict(test_date=dates[i], train_rows=len(tr), test_rows=len(te), w=wi,
                            ll_c1=round(sum(ll(c1(wi, r["model_p"], r["market_p"]), r["y"]) for r in te) / len(te), 5),
                            ll_market=round(sum(ll(r["market_p"], r["y"]) for r in te) / len(te), 5),
                            ll_model=round(sum(ll(r["model_p"], r["y"]) for r in te) / len(te), 5)))
    out = dict(challenger="C1_MARKET_RELATIVE_SHRINK", w=w, train_logloss=round(v, 5),
               train=dict(pool_sha256=sha256(a.pool), through=a.through, rows=len(rows),
                          games=len({r["game"] for r in rows}), dates=dates),
               rolling_origin_development=rolling,
               note="w = 0 means C1 equals the no-vig market on the card; that is a legitimate frozen result.")
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def boot(rows, f):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by)
    if len(keys) < 5:
        return dict(ci=None, games=len(keys), status="WITHHELD_UNDER_5_GAMES")
    rng, st = random.Random(SEED), []
    for _ in range(REPS):
        st.append(f([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    lo, hi = int(REPS * ALPHA / 2), int(REPS * (1 - ALPHA / 2)) - 1
    return dict(ci=[round(st[lo], 5), round(st[hi], 5)], games=len(keys), level=1 - ALPHA,
                status="CONFIRMATORY_SIZE" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_GAMES")


def mean(rows, k):
    return sum(r[k] for r in rows) / len(rows)


def block(rows, total):
    if not rows:
        return dict(n=0)
    for r in rows:
        r["ll_c1"], r["ll_mk"], r["ll_md"] = ll(r["p_c1"], r["y"]), ll(r["market_p"], r["y"]), ll(r["model_p"], r["y"])
        r["br_c1"], r["br_mk"], r["br_md"] = ((r[k] - r["y"]) ** 2 for k in ("p_c1", "market_p", "model_p"))
    return dict(n=len(rows), games=len({r["game"] for r in rows}), coverage=round(len(rows) / total, 4),
                logloss=dict(c1=round(mean(rows, "ll_c1"), 5), market=round(mean(rows, "ll_mk"), 5), model=round(mean(rows, "ll_md"), 5)),
                brier=dict(c1=round(mean(rows, "br_c1"), 5), market=round(mean(rows, "br_mk"), 5), model=round(mean(rows, "br_md"), 5)),
                c1_minus_market_ll=boot(rows, lambda z: mean(z, "ll_c1") - mean(z, "ll_mk")),
                c1_minus_model_ll=boot(rows, lambda z: mean(z, "ll_c1") - mean(z, "ll_md")),
                model_minus_market_ll=boot(rows, lambda z: mean(z, "ll_md") - mean(z, "ll_mk")))


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t


def score(a):
    P = json.loads(Path(a.params).read_text()); w = P["w"]
    rows, cen, slates = [], collections.Counter(), []
    for spec in a.slate:
        path, date, receipt = spec.split(":", 2)
        rec = aware(receipt)
        slates.append(dict(rows_sha256=sha256(path), date=date, receipt_utc=rec.isoformat()))
        if date <= FREEZE_DATE:
            cen["SLATE_NOT_AFTER_FREEZE"] += 1; continue
        for r in json.loads(Path(path).read_text()):
            if not r.get("tip_utc"):
                cen["NO_TIP_TIME"] += 1; continue
            if aware(r["tip_utc"]) <= rec:
                cen["TIP_NOT_AFTER_CARD_RECEIPT"] += 1; continue
            rows.append(dict(r, game=f'{date}|{r["game"]}', p_c1=c1(w, r["model_p"], r["market_p"]),
                             first_half=r["bet"].startswith("1H_"), longshot=r["price"] >= LONGSHOT))
            cen["SCORED"] += 1
    n = len(rows)
    games = len({r["game"] for r in rows})
    out = dict(status="RESEARCH_ONLY_PAPER_0U", challenger=P["challenger"], w=w, params_sha256=sha256(a.params),
               slates=slates, census=dict(cen),
               stopping_rule=dict(rows=STOP_ROWS, games=STOP_GAMES, or_date=STOP_DATE,
                                  reached=n >= STOP_ROWS and games >= STOP_GAMES),
               primary=block(rows, n or 1),
               diagnostics_fixed_universe={
                   "FIRST_HALF": block([r for r in rows if r["first_half"]], n or 1),
                   "FULL_GAME": block([r for r in rows if not r["first_half"]], n or 1),
                   "LONGSHOT_PRICE_GE_+400": block([r for r in rows if r["longshot"]], n or 1),
                   "NOT_LONGSHOT": block([r for r in rows if not r["longshot"]], n or 1),
                   "BY_SPORT": {s: block([r for r in rows if r["sport"] == s], n or 1) for s in sorted({r["sport"] for r in rows})}})
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(dict(census=out["census"], n=n, games=games, w=w), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit"); f.add_argument("--pool", required=True); f.add_argument("--through", required=True)
    f.add_argument("--out", required=True)
    s = sub.add_parser("score"); s.add_argument("--params", required=True); s.add_argument("--slate", action="append", required=True)
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    fit(a) if a.cmd == "fit" else score(a)


if __name__ == "__main__":
    main()
