"""Local runner for XB1. Reads uncommitted local data; writes only an aggregate results JSON/MD.
Usage: python -m research.proj_challengers.cbb_xbook.run_xb1 --odds PARQUET --sched-dir DIR [--sched-dir DIR2] --out DIR
"""
import argparse, collections, json, os, glob
from datetime import date, datetime, timedelta

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.cbb_xbook import xbook as xb

TRAIN, TEST = (2021, 2022, 2023), (2024, 2025, 2026)


def load_snapshots(path):
    d = pd.read_parquet(path, columns=["season", "sportsbook", "is_consensus", "market", "period", "side", "line",
                                       "price_american", "timestamp_utc", "commence_utc", "home_team_id",
                                       "away_team_id", "source_event_id"])
    d = d[(~d.is_consensus) & d.market.isin(["spread", "total"]) & (d.timestamp_utc < d.commence_utc)]
    d = d[d.side.isin(["home", "away", "over", "under"])]
    d = d.sort_values("timestamp_utc").groupby(["source_event_id", "sportsbook", "market", "period", "side"]).tail(1)
    ev = {}
    for r in d.itertuples(index=False):
        e = ev.setdefault(r.source_event_id, dict(season=int(r.season), commence=r.commence_utc, home=str(r.home_team_id),
                                                 away=str(r.away_team_id), books=collections.defaultdict(dict)))
        e["books"][(r.market, r.period)].setdefault(r.sportsbook, {})[r.side] = (r.line, r.price_american, r.timestamp_utc)
    return ev


def load_results(dirs):
    res = {}
    for dd in dirs:
        for p in sorted(glob.glob(os.path.join(dd, "mbb_schedule_*.parquet"))):
            y = int(p.rsplit("_", 1)[1].split(".")[0])
            if y < 2021 or y > 2026:
                continue
            cols = ["date", "home_id", "away_id", "home_score", "away_score", "status_type_completed"]
            import pyarrow.parquet as pq
            has_ls = "home_linescores" in pq.read_schema(p).names
            s = pd.read_parquet(p, columns=cols + (["home_linescores", "away_linescores"] if has_ls else []))
            for r in s.itertuples(index=False):
                if not r.status_type_completed or r.home_score is None:
                    continue
                h1 = None
                if has_ls:
                    a, b = xb.first_period(r.home_linescores), xb.first_period(r.away_linescores)
                    h1 = (a, b) if a is not None and b is not None else None
                res[(str(r.home_id), str(r.away_id), r.date[:10])] = (int(r.home_score), int(r.away_score), h1)
    return res


def evaluate(ev, res, t_override=None):
    rows = []
    unmatched = collections.Counter()
    for eid, e in ev.items():
        d0 = date.fromisoformat(e["commence"][:10])
        out = None
        for k in (0, -1, 1):
            out = res.get((e["home"], e["away"], (d0 + timedelta(days=k)).isoformat()))
            if out:
                break
        if not out:
            unmatched[e["season"]] += 1
            continue
        hs, as_, h1 = out
        for (mkt, per), books in e["books"].items():
            dk = books.get("draftkings")
            if not dk:
                continue
            s1, s2 = ("home", "away") if mkt == "spread" else ("over", "under")
            if s1 not in dk or s2 not in dk:
                continue
            others = [b[s1][0] for name, b in books.items() if name != "draftkings" and s1 in b]
            cons = xb.consensus(others)
            if cons is None:
                continue
            dk_line = float(dk[s1][0])
            if per == "h1":
                if h1 is None:
                    continue
                ph, pa = h1
            else:
                ph, pa = hs, as_
            t = t_override if t_override is not None else xb.T_PRIMARY[(mkt, per)]
            side = xb.signal(mkt, dk_line, cons, t)
            mu_err = (abs(((-cons) - (ph - pa))) if mkt == "spread" else abs(cons - (ph + pa)))
            dk_err = (abs(((-dk_line) - (ph - pa))) if mkt == "spread" else abs(dk_line - (ph + pa)))
            row = dict(season=e["season"], day=d0, mkt=mkt, per=per, cons_err=mu_err, dk_err=dk_err, side=side)
            if side:
                line = dk_line
                price = dk[side][1]
                opp = dk[s2 if side == s1 else s1][1]
                try:
                    pnv, _ = ek.novig_pair(price, opp)
                    r = ek.grade_cover(xb.signed_result(mkt, side, line, ph, pa))
                    row.update(res=r, profit=ek.profit(r, price), p_model=xb.p_side(mkt, per, side, line, cons), p_dk=pnv)
                except ValueError:
                    row["side"] = None
            rows.append(row)
    return rows, unmatched


def summarize(rows, mkt, per, seasons):
    R = [r for r in rows if r["mkt"] == mkt and r["per"] == per and r["season"] in seasons]
    bets = [r for r in R if r.get("side")]
    out = dict(n_matched=len(R), n_bets=len(bets))
    if R:
        by = collections.defaultdict(list)
        for r in R:
            by[r["day"]].append(r)
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(x["cons_err"] - x["dk_err"] for x in L) / len(L), reps=1000, report=out.setdefault("mae_bootstrap", {}))
        out["mae_consensus"] = round(sum(r["cons_err"] for r in R) / len(R), 4)
        out["mae_dk"] = round(sum(r["dk_err"] for r in R) / len(R), 4)
        out["mae_diff_cons_minus_dk"] = [round(pt, 4), round(lo, 4), round(hi, 4)]
    if bets:
        by = collections.defaultdict(list)
        for r in bets:
            by[r["day"]].append(r)
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(x["profit"] for x in L) / len(L), report=out.setdefault("roi_bootstrap", {}))
        w = sum(r["res"] == "W" for r in bets); l = sum(r["res"] == "L" for r in bets); p = sum(r["res"] == "P" for r in bets)
        nb = [r for r in bets if r["res"] != "P"]
        ys = [1 if r["res"] == "W" else 0 for r in nb]
        out.update(W=w, L=l, P=p, roi=round(pt, 4), roi_ci95=[round(lo, 4), round(hi, 4)],
                   logloss_model=round(ek.logloss([r["p_model"] for r in nb], ys), 5),
                   logloss_dk_novig=round(ek.logloss([r["p_dk"] for r in nb], ys), 5),
                   brier_model=round(ek.brier([r["p_model"] for r in nb], ys), 5),
                   brier_dk_novig=round(ek.brier([r["p_dk"] for r in nb], ys), 5),
                   calib_slope_model=round(ek.calibration([r["p_model"] for r in nb], ys)["slope"], 3))
        out["roi_by_season"] = {s: round(sum(r["profit"] for r in bets if r["season"] == s) / max(1, sum(1 for r in bets if r["season"] == s)), 4) for s in seasons}
        out["n_by_season"] = {s: sum(1 for r in bets if r["season"] == s) for s in seasons}
    return out


def verdict(s):
    if not s.get("n_bets") or s["n_bets"] < 200:
        return "REJECT (n<200)"
    ok = (s["roi"] > 0 and s["roi_ci95"][0] > 0 and sum(v > 0 for v in s["roi_by_season"].values()) >= 2
          and s["logloss_model"] < s["logloss_dk_novig"])
    return "PASS (paper only; needs prospective confirmation)" if ok else "REJECT"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--odds", required=True)
    ap.add_argument("--sched-dir", action="append", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ev = load_snapshots(a.odds)
    ek.guard_spent("CBB", [date.fromisoformat(e["commence"][:10]) for e in ev.values()])
    res = load_results(a.sched_dir)
    ek.guard_spent("CBB", [date.fromisoformat(k[2]) for k in res])
    rows, unmatched = evaluate(ev, res)
    out = dict(schema="xb1-results-v1", status="PAPER / 0u / NON_COUNTED", events=len(ev), unmatched_by_season=dict(unmatched),
               primary={}, sweep={})
    for mkt, per in xb.T_PRIMARY:
        k = f"{mkt}_{per}"
        tr, te = summarize(rows, mkt, per, TRAIN), summarize(rows, mkt, per, TEST)
        out["primary"][k] = dict(T=xb.T_PRIMARY[(mkt, per)], train=tr, test=te, verdict=verdict(te))
    for t in (0.5, 1.0, 1.5, 2.0):
        rws, _ = evaluate(ev, res, t_override=t)
        out["sweep"][str(t)] = {f"{m}_{p}": {k: v for k, v in summarize(rws, m, p, TEST).items() if k in ("n_bets", "roi", "roi_ci95")} for m, p in xb.T_PRIMARY}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "xb1_results.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    print(json.dumps(out["primary"], indent=1, default=str))


if __name__ == "__main__":
    main()
