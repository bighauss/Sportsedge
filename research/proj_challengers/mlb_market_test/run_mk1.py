"""MK1 runner: K1/HB1 vs DraftKings closing props (pre-registered). Aggregate output only.
python -m research.proj_challengers.mlb_market_test.run_mk1 --props PARQUET --k1 K1PKL --hb1 HB1PKL --chadwick DIR --out DIR"""
import argparse, collections, glob, json, os, pickle, re, unicodedata
from datetime import date, timedelta

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.mlb_pitcher_k import k1

EDGE = 0.03


def norm(name):
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " ").replace(".", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def chadwick_names(d):
    names = {}
    for p in glob.glob(os.path.join(d, "people-*.csv")):
        for r in pd.read_csv(p, usecols=["key_mlbam", "name_first", "name_last"], dtype=str).itertuples():
            if isinstance(r.key_mlbam, str) and r.key_mlbam.isdigit() and isinstance(r.name_last, str):
                names[int(r.key_mlbam)] = norm(f"{r.name_first or ''} {r.name_last}")
    return names


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("props", "k1", "hb1", "chadwick", "out"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    names = chadwick_names(a.chadwick)
    K = pickle.load(open(a.k1, "rb")); H = pickle.load(open(a.hb1, "rb"))
    idx = collections.defaultdict(list)  # (market, name, day) -> [pmf]
    for r in K:
        idx[("pitcher_strikeouts", names.get(r["pid"]), r["day"])].append(r["pmf"])
    for r in H:
        idx[("batter_hits", names.get(r["pid"]), r["day"])].append(r["pmf_h"])
        idx[("batter_total_bases", names.get(r["pid"]), r["day"])].append(r["pmf_t"])
    # actual outcomes: from the pickles we only have pmfs; outcomes are stored in the same records
    act = collections.defaultdict(list)
    for r in K:
        act[("pitcher_strikeouts", names.get(r["pid"]), r["day"])].append(r["k"])
    for r in H:
        act[("batter_hits", names.get(r["pid"]), r["day"])].append(r["h"])
        act[("batter_total_bases", names.get(r["pid"]), r["day"])].append(r["tb"])
    d = pd.read_parquet(a.props)
    d = d[d.source_file.str.startswith("mlb") & (d.sportsbook == "draftkings")]
    d["pname"] = d.player.str.split("|").str[0]; d["mk"] = d.player.str.split("|").str[1]
    out, cen = [], collections.Counter()
    for kind in ("close", "open"):
        dd = d[d.timestamp_kind == kind]
        if kind == "close":
            dd = dd[dd.close_trust == "verified_pregame_timestamp"]
        dd = dd.assign(ev=dd.source_event_id.str.split(":").str[0])  # event:outcome -> pair on event
        for (ev, pname, mk), g in dd.groupby(["ev", "pname", "mk"]):
            ov, un = g[g.side == "over"], g[g.side == "under"]
            if ov.empty or un.empty:
                cen[kind + ":no_pair"] += 1; continue
            o, u = ov.iloc[-1], un.iloc[-1]
            if o.line != u.line:
                cen[kind + ":line_mismatch"] += 1; continue
            # POST-RESULT JOIN FIX (v1): v0 accepted the UTC date or the day before, which makes every everyday batter
            # "ambiguous" (he plays both days). MLB game_date is the local date, which equals the US/Eastern date of
            # commence for every MLB park, so join on that single date. v0 output is kept and reported.
            c0 = pd.Timestamp(o.commence_utc).tz_convert("America/New_York").date()
            hits = [(c0, i) for i in range(len(idx.get((mk, norm(pname), c0), [])))]
            if not hits:
                cen[kind + ":unmatched_or_void"] += 1; continue
            if len(hits) > 1:
                cen[kind + ":ambiguous"] += 1; continue
            dy, i = hits[0]
            pmf = idx[(mk, norm(pname), dy)][i]; y_val = act[(mk, norm(pname), dy)][i]
            if y_val == o.line:
                cen[kind + ":push"] += 1; continue
            try:
                pnv, _ = ek.novig_pair(o.price_american, u.price_american)
            except ValueError:
                cen[kind + ":bad_price"] += 1; continue
            out.append(dict(kind=kind, mk=mk, day=dy, y=1 if y_val > o.line else 0, p=k1.p_over(pmf, o.line), p_dk=pnv,
                            po=o.price_american, pu=u.price_american))
            cen[kind + ":matched"] += 1
    res = dict(schema="mk1-results-v1", status="PAPER / 0u / NON_COUNTED", census=dict(cen), markets={})
    for kind in ("close", "open"):
        for mk in ("pitcher_strikeouts", "batter_hits", "batter_total_bases", "ALL"):
            R = [r for r in out if r["kind"] == kind and (mk == "ALL" or r["mk"] == mk)]
            if not R:
                continue
            ys = [r["y"] for r in R]
            blk = dict(n=len(R), logloss_model=round(ek.logloss([r["p"] for r in R], ys), 5), logloss_dk=round(ek.logloss([r["p_dk"] for r in R], ys), 5),
                       brier_model=round(ek.brier([r["p"] for r in R], ys), 5), brier_dk=round(ek.brier([r["p_dk"] for r in R], ys), 5),
                       calib_slope_model=round(ek.calibration([r["p"] for r in R], ys)["slope"], 3))
            by = collections.defaultdict(list)
            for r in R:
                by[r["day"]].append(r)
            pt, lo, hi = ek.day_block_bootstrap(by, lambda L: ek.logloss([x["p"] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_dk"] for x in L], [x["y"] for x in L]))
            blk["ll_diff_model_minus_dk"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
            bets = collections.defaultdict(list)
            for r in R:
                e = r["p"] - r["p_dk"]
                if e >= EDGE:
                    bets[r["day"]].append(ek.profit("W" if r["y"] else "L", r["po"]))
                elif -e >= EDGE:
                    bets[r["day"]].append(ek.profit("L" if r["y"] else "W", r["pu"]))
            nb = sum(len(v) for v in bets.values())
            if nb:
                pt, lo, hi = ek.day_block_bootstrap(bets, lambda L: sum(L) / len(L))
                blk["bets"] = dict(n=nb, roi=round(pt, 4), ci=[round(lo, 4), round(hi, 4)])
            res["markets"][f"{kind}:{mk}"] = blk
    allc = res["markets"].get("close:ALL", {})
    res["verdict"] = "PASS (sanity only)" if (allc and allc["ll_diff_model_minus_dk"][2] < 0 and allc.get("bets", {}).get("n", 0) >= 100
                                             and allc["bets"]["ci"][0] > 0) else "REJECT"
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "mk1_results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
