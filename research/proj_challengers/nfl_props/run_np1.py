"""Runner for NP1 vs locked P1 (projection test) + DK sanity test. Aggregate output only.
python -m research.proj_challengers.nfl_props.run_np1 --csv nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv \
   --props PARQUET --out DIR"""
import argparse, collections, json, os, re, sys, unicodedata

import pandas as pd

from research.proj_challengers.common import evalkit as ek
from research.proj_challengers.nfl_props import np1

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "models", "nfl", "props_p1"))
import props_model as P1  # locked model, read-only import

STATS = list(np1.STAT_SPEC)
TRAIN, TEST = (2023, 2024), (2025, 2026)


def key(g):
    return g["season"] * 100 + g["week"]


def run_p1(rows):
    P1.HL, P1.K = 8.0, 1.0  # documented tuned values (runtime only; file unchanged)
    out = {}
    for g, p in P1.walk(rows, set(TRAIN) | set(TEST)):
        out[(g["player_id"], key(g))] = p
    return out


def run_np1(rows):
    by_player = collections.defaultdict(list)
    for g in rows:
        by_player[g["player_id"]].append(g)
    weeks = sorted({key(g) for g in rows})
    # accumulators over prior weeks
    pos_opp = collections.defaultdict(lambda: collections.defaultdict(list))  # pos -> opp stat -> [(wk, val)]
    lg = collections.defaultdict(lambda: [0.0, 0.0])  # (pos, stat) -> [num, opp]
    allowed = collections.defaultdict(lambda: collections.defaultdict(float))  # (season, def team, pos) -> stat -> total
    allowed_games = collections.defaultdict(set)
    lg_allowed = collections.defaultdict(lambda: [0.0, set()])  # (pos, stat) -> [total, team-games]
    out = {}
    for wk in weeks:
        season = wk // 100
        cur = [g for g in rows if key(g) == wk]
        for g in cur:
            prior_games = [x for x in by_player[g["player_id"]] if key(x) < wk]
            pos = g["position"]
            pred = {}
            for s, (opp, num) in np1.STAT_SPEC.items():
                hist = [x for x in pos_opp[pos][opp] if x[0] >= wk - 200]
                prior_opp = sum(v for _, v in hist) / len(hist) if hist else 0.0
                m, n = np1.ewma([x[opp] for x in prior_games])
                o = np1.shrink_mean(m, n, prior_opp, np1.K_OPP_GAMES)
                ln, lo = lg[(pos, s)]
                lr = ln / lo if lo > 0 else 0.0
                e = np1.efficiency(sum(x[num] for x in prior_games), sum(x[opp] for x in prior_games), lr, np1.EFF_PSEUDO[opp])
                tot, games = 0.0, 0
                for ss in (season, season - 1):
                    tot += allowed[(ss, g["opponent_team"], pos)][s]; games += len(allowed_games[(ss, g["opponent_team"], pos)])
                la_tot, la_g = lg_allowed[(pos, s)]
                lpg = la_tot / len(la_g) if la_g else 0.0
                f = np1.opp_factor(tot, games, lpg)
                pred[s] = o * e * f
            pred["n_games"] = len(prior_games)
            out[(g["player_id"], wk)] = pred
        for g in cur:
            pos = g["position"]
            for opp in ("targets", "carries", "attempts"):
                pos_opp[pos][opp].append((wk, g[opp]))
            for s, (opp, num) in np1.STAT_SPEC.items():
                lg[(pos, s)][0] += g[num]; lg[(pos, s)][1] += g[opp]
                allowed[(season, g["opponent_team"], pos)][s] += g[s]
                lg_allowed[(pos, s)][0] += g[s]
            allowed_games[(season, g["opponent_team"], pos)].add(wk)
            for s in STATS:
                lg_allowed[(pos, s)][1].add((wk, g["opponent_team"]))
    return out


def population(rows, p1, n1):
    pop = []
    for g in rows:
        k = (g["player_id"], key(g))
        if k not in p1 or k not in n1 or p1[k]["n_games"] < 3:
            continue
        pop.append((g, p1[k], n1[k]))
    return pop


def eligible(g, s):
    if s == "passing_yards":
        return g["position"] == "QB" and g["attempts"] >= 15
    return True


def projection_test(pop):
    res = {}
    ratios = {"np1": {}, "p1": {}}
    for s in STATS:
        R = [(g, p, n) for g, p, n in pop if eligible(g, s)]
        tr = [(g, p, n) for g, p, n in R if g["season"] in TRAIN]
        ratios["np1"][s] = np1.ratio_quantiles([g[s] / n[s] for g, p, n in tr if n[s] > 0])
        ratios["p1"][s] = np1.ratio_quantiles([g[s] / p[s] for g, p, n in tr if p[s] > 0])
        blk = {}
        for name, ss in (("test_2025", (2025,)), ("test_2026", (2026,)), ("test_pooled", TEST)):
            T = [(g, p, n) for g, p, n in R if g["season"] in ss]
            by = collections.defaultdict(list)
            for g, p, n in T:
                by[key(g)].append((abs(n[s] - g[s]), abs(p[s] - g[s])))
            pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(a - b for a, b in L) / len(L))
            blk[name] = dict(n=len(T), mae_np1=round(sum(abs(n[s] - g[s]) for g, p, n in T) / len(T), 3),
                             mae_p1=round(sum(abs(p[s] - g[s]) for g, p, n in T) / len(T), 3),
                             bias_np1=round(sum(n[s] - g[s] for g, p, n in T) / len(T), 3),
                             bias_p1=round(sum(p[s] - g[s] for g, p, n in T) / len(T), 3),
                             diff_ci=[round(pt, 3), round(lo, 3), round(hi, 3)])
        blk["verdict"] = "PASS" if (blk["test_pooled"]["diff_ci"][2] < 0 and blk["test_2025"]["diff_ci"][0] < 0
                                    and blk["test_2026"]["diff_ci"][0] < 0) else "REJECT"
        res[s] = blk
    return res, ratios


def norm(name):
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


MK = {"player_reception_yds": "receiving_yards", "player_receptions": "receptions", "player_rush_yds": "rushing_yards",
      "player_pass_yds": "passing_yards"}


def market_test(rows, p1, n1, ratios, props_path):
    d = pd.read_parquet(props_path)
    d = d[(d.source_file == "nfl_graded_props_14d.csv") & (d.sportsbook == "draftkings") & (d.timestamp_kind == "close")]
    d = d[d.timestamp_utc < d.commence_utc]
    d["pname"] = d.player.str.split("|").str[0]; d["mk"] = d.player.str.split("|").str[1]
    d = d[d.mk.isin(MK)]
    rows26 = [g for g in rows if g["season"] == 2026]
    idx = collections.defaultdict(list)
    for g in rows26:
        idx[(norm(g.get("full_name") or g["player_name"]), g["gameday"])].append(g)
    cen = collections.Counter(); out = []
    d["ev"] = d.source_event_id.str.split(":").str[0]  # source_event_id = event:outcome; pair on the event
    for (ev, pname, mk), grp in d.groupby(["ev", "pname", "mk"]):
        ov, un = grp[grp.side == "over"], grp[grp.side == "under"]
        if ov.empty or un.empty:
            cen["no_pair"] += 1; continue
        o, u = ov.iloc[-1], un.iloc[-1]
        if o.line != u.line:
            cen["line_mismatch"] += 1; continue
        day = str(o.commence_utc)[:10]
        cands = [g for dd in (day, str((pd.Timestamp(day) - pd.Timedelta(days=1)).date())) for g in idx.get((norm(pname), dd), [])]
        if len(cands) == 0:
            cen["unmatched_or_void"] += 1; continue
        if len(cands) > 1:
            cen["ambiguous"] += 1; continue
        g = cands[0]; s = MK[mk]; k = (g["player_id"], key(g))
        if k not in p1 or k not in n1 or p1[k]["n_games"] < 3:
            cen["no_projection"] += 1; continue
        try:
            pnv, _ = ek.novig_pair(o.price_american, u.price_american)
        except ValueError:
            cen["bad_price"] += 1; continue
        y = 1 if g[s] > o.line else 0
        if g[s] == o.line:
            cen["push"] += 1; continue
        pn, pp = np1.p_over(n1[k][s], o.line, ratios["np1"][s]), np1.p_over(p1[k][s], o.line, ratios["p1"][s])
        out.append(dict(wk=key(g), s=s, y=y, p_np1=pn, p_p1=pp, p_dk=pnv, po=o.price_american, pu=u.price_american))
        cen["matched"] += 1
    res = dict(census=dict(cen), n=len(out))
    if not out:
        return res
    ys = [r["y"] for r in out]
    for m in ("np1", "p1", "dk"):
        ps = [r[f"p_{m}"] for r in out]
        res[f"logloss_{m}"] = round(ek.logloss(ps, ys), 5); res[f"brier_{m}"] = round(ek.brier(ps, ys), 5)
    diag = collections.defaultdict(lambda: collections.defaultdict(float))  # descriptive only, not a criterion
    for r in out:
        dg = diag[r["s"]]; dg["n"] += 1; dg["y"] += r["y"]
        for m in ("np1", "p1", "dk"):
            dg["p_" + m] += r[f"p_{m}"]
    res["diag_mean_by_stat"] = {s_: {k: (round(v / dg["n"], 4) if k != "n" else int(v)) for k, v in dg.items()} for s_, dg in diag.items()}
    by = collections.defaultdict(list)
    for r in out:
        by[r["wk"]].append(r)
    if len(by) < 5:  # D9 (found slice 3): 2 NFL weeks -> degenerate week-block CI; use pair-level blocks
        res["bootstrap_unit"] = "pair (only %d week blocks)" % len(by)
        by = {i: [r] for i, r in enumerate(out)}
    for m in ("np1", "p1"):
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: ek.logloss([x[f"p_{m}"] for x in L], [x["y"] for x in L]) - ek.logloss([x["p_dk"] for x in L], [x["y"] for x in L]))
        res[f"ll_diff_{m}_minus_dk"] = [round(pt, 5), round(lo, 5), round(hi, 5)]
        bets = []
        for r in out:
            e = r[f"p_{m}"] - r["p_dk"]
            if e >= 0.03:
                bets.append((r["wk"], ek.profit("W" if r["y"] else "L", r["po"])))
            elif -e >= 0.03:
                bets.append((r["wk"], ek.profit("L" if r["y"] else "W", r["pu"])))
        if bets:
            bb = collections.defaultdict(list)
            for i, (w, p) in enumerate(bets):
                bb[w if len({x for x, _ in bets}) >= 5 else i].append(p)
            pt, lo, hi = ek.day_block_bootstrap(bb, lambda L: sum(L) / len(L))
            res[f"bets_{m}"] = dict(n=len(bets), roi=round(pt, 4), ci=[round(lo, 4), round(hi, 4)])
    res["verdict_np1"] = "PASS" if (res["ll_diff_np1_minus_dk"][2] < 0 and res.get("bets_np1", {}).get("n", 0) >= 100
                                    and res["bets_np1"]["ci"][0] > 0) else "REJECT"
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--csv", required=True); ap.add_argument("--props", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--players", default=None, help="nflverse players.csv (gsis_id -> display_name); nflverse weekly rows carry abbreviated names")
    a = ap.parse_args(argv)
    rows = P1.load(a.csv)
    gd = {(r.player_id, int(r.season), int(r.week)): r.gameday for r in pd.read_csv(a.csv, usecols=["player_id", "season", "week", "gameday"]).itertuples()}
    for g in rows:
        g["gameday"] = gd.get((g["player_id"], g["season"], g["week"]))
    if a.players:  # pre-results implementation fix: weekly names are "J.Hurts"; join DK names on full display names
        full = dict(pd.read_csv(a.players, usecols=["gsis_id", "display_name"]).dropna().itertuples(index=False))
        for g in rows:
            g["full_name"] = full.get(g["player_id"])
    p1 = run_p1(rows); n1 = run_np1(rows)
    pop = population(rows, p1, n1)
    proj, ratios = projection_test(pop)
    mkt = market_test(rows, p1, n1, ratios, a.props)
    res = dict(schema="np1-results-v1", status="PAPER / 0u / NON_COUNTED", projection=proj, market_dk_sep2026=mkt)
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "np1_results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
