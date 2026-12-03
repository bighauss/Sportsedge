"""MA1 runner (pre-registered). Aggregate output only.
python -m research.proj_challengers.mlb_market_anchor.run_ma1 --props PARQUET --k1 PKL --hb1 PKL --chadwick DIR --out DIR"""
import argparse, collections, json, os, pickle

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_market_test.run_mk1 import chadwick_names, norm
from research.proj_challengers.mlb_pitcher_k import k1
from research.proj_challengers.mlb_market_anchor import ma1

MKTS = ("pitcher_strikeouts", "batter_hits", "batter_total_bases")


def pairs(a, kind):
    names = chadwick_names(a.chadwick)
    K = pickle.load(open(a.k1, "rb")); H = pickle.load(open(a.hb1, "rb"))
    idx = collections.defaultdict(list)
    for r in K:
        idx[("pitcher_strikeouts", names.get(r["pid"]), r["day"])].append((r["pmf"], r["k"]))
    for r in H:
        idx[("batter_hits", names.get(r["pid"]), r["day"])].append((r["pmf_h"], r["h"]))
        idx[("batter_total_bases", names.get(r["pid"]), r["day"])].append((r["pmf_t"], r["tb"]))
    d = pd.read_parquet(a.props)
    d = d[d.source_file.str.startswith("mlb") & (d.sportsbook == "draftkings") & (d.timestamp_kind == kind)]
    if kind == "close":
        d = d[d.close_trust == "verified_pregame_timestamp"]
    d = d.assign(pname=d.player.str.split("|").str[0], mk=d.player.str.split("|").str[1], ev=d.source_event_id.str.split(":").str[0])
    d = d[d.mk.isin(MKTS)]
    out, cen = [], collections.Counter()
    for (ev, pname, mk), g in d.groupby(["ev", "pname", "mk"]):
        ov, un = g[g.side == "over"], g[g.side == "under"]
        if ov.empty or un.empty:
            cen["no_pair"] += 1; continue
        o, u = ov.iloc[-1], un.iloc[-1]
        if o.line != u.line:
            cen["line_mismatch"] += 1; continue
        day = pd.Timestamp(o.commence_utc).tz_convert("America/New_York").date()
        c = idx.get((mk, norm(pname), day), [])
        if len(c) != 1:
            cen["unmatched_or_void" if not c else "ambiguous"] += 1; continue
        pmf, yv = c[0]
        if yv == o.line:
            cen["push"] += 1; continue
        try:
            pdk, _ = ek.novig_pair(o.price_american, u.price_american)
        except ValueError:
            cen["bad_price"] += 1; continue
        out.append(dict(day=day, mk=mk, y=1 if yv > o.line else 0, p_dk=pdk, z=ma1.signal(k1.p_over(pmf, o.line), pdk),
                        po=o.price_american, pu=u.price_american))
        cen["matched"] += 1
    return out, dict(cen)


def walk(R):
    days = sorted({r["day"] for r in R})
    path = {}
    for d in days:
        for m in MKTS:
            prior = [(ma1.logit(r["p_dk"]), r["z"], r["y"]) for r in R if r["mk"] == m and r["day"] < d]
            b = ma1.fit_beta(prior)
            path[(str(d), m)] = round(b, 4)
            for r in R:
                if r["mk"] == m and r["day"] == d:
                    r["beta"] = b; r["p_ma1"] = ma1.anchored(r["p_dk"], r["z"], b)
    return path


def block(R):
    ys = [r["y"] for r in R]
    out = dict(n=len(R), n_beta_nonzero=sum(1 for r in R if r["beta"] != 0),
               logloss_ma1=round(ek.logloss([r["p_ma1"] for r in R], ys), 5), logloss_dk=round(ek.logloss([r["p_dk"] for r in R], ys), 5),
               brier_ma1=round(ek.brier([r["p_ma1"] for r in R], ys), 5), brier_dk=round(ek.brier([r["p_dk"] for r in R], ys), 5))
    by = collections.defaultdict(list)
    for r in R:
        by[r["day"]].append(r)
    pt, lo, hi = ek.day_block_bootstrap(by, lambda L: ek.logloss([x["p_ma1"] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_dk"] for x in L], [x["y"] for x in L]))
    out["ll_diff_ma1_minus_dk"] = [round(pt, 6), round(lo, 6), round(hi, 6)]
    bets = collections.defaultdict(list)
    for r in R:
        e = r["p_ma1"] - r["p_dk"]
        if e >= 0.03:
            bets[r["day"]].append(ek.profit("W" if r["y"] else "L", r["po"]))
        elif -e >= 0.03:
            bets[r["day"]].append(ek.profit("L" if r["y"] else "W", r["pu"]))
    nb = sum(len(v) for v in bets.values())
    out["bets"] = dict(n=nb)
    if nb and len(bets) >= 5:
        pt, lo, hi = ek.day_block_bootstrap(bets, lambda L: sum(L) / len(L))
        out["bets"].update(roi=round(pt, 4), ci=[round(lo, 4), round(hi, 4)])
    elif nb:  # D9: fewer than 5 betting days -> no CI
        allb = [x for v in bets.values() for x in v]
        out["bets"].update(roi=round(sum(allb) / len(allb), 4), ci=None, note="fewer than 5 betting days; no CI")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("props", "k1", "hb1", "chadwick", "out"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    res = dict(schema="ma1-results-v1", status="PAPER / 0u / NON_COUNTED")
    for kind in ("close", "open"):
        R, cen = pairs(a, kind)
        path = walk(R)
        res[kind] = dict(census=cen, beta_path={f"{d}|{m}": b for (d, m), b in sorted(path.items())},
                         markets={m: block([r for r in R if r["mk"] == m]) for m in MKTS}, pooled=block(R))
    p = res["close"]["pooled"]
    res["verdict"] = "PASS" if (p["ll_diff_ma1_minus_dk"][2] < 0 and p["bets"]["n"] >= 100 and (p["bets"].get("ci") or [0])[0] > 0) else "REJECT"
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "ma1_results.json"), "w"), indent=1, default=str)
    print(json.dumps({k: (v if k != "close" and k != "open" else {kk: vv for kk, vv in v.items() if kk != "beta_path"}) for k, v in res.items()}, indent=1, default=str))


if __name__ == "__main__":
    main()
