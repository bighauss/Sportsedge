"""Challenger P1R-U: P1R-B with the outcome-ratio table split by usage tier (PREREG_p1r_u.md).
PAPER / 0u / NON_COUNTED. Research only. Owner go #57 (Dec 6 2026): build + test spec, not adoption.

Defect addressed: the frozen empirical-ratio table pools every player-game in a forecast-size bin, so backups'
zero-yard games pull the distribution down for prop-listed starters (research/nfl_opportunity/results/
ratio_by_usage.json). P1R-U keeps P1R-B's projection (P1, tuned HL=8, K=1, prior games only) and P1R-B's forecast
bins, and adds one split inside each bin: the player's usage tier going into the game.

  usage tier = mean per-game share over the player's last <= 4 games strictly before the game
               receiving yards, receptions: share of team targets   tiers: < 12%, 12-20%, >= 20%
               rushing yards:               share of team carries   tiers: < 25%, 25-50%, >= 50%
  A (stat, bin, tier) cell with fewer than 200 TRAIN rows is not stored; that row is priced with P1R-B's pooled
  table and flagged TIER_FALLBACK. Passing markets have no tier: P1R-U equals P1R-B there by construction.

Nothing frozen is edited: p1_reconstructed, p1r_b, baseline, the P1 projector and the pricer are imported read-only.
  build:  python3 p1r_u.py build --stats-dir D --p1 props_model.py --pricer empirical_ratio_pricer.py --out T.json
  dev:    python3 p1r_u.py dev   --stats-dir D --p1 ... --pricer ... --table T.json --out DEV.json
  score:  python3 p1r_u.py score --stats-dir D --games games.csv --graded G.json --p1 ... --pricer ... \
                                 --table T.json --out OUT.json
"""
import argparse, hashlib, json, random, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline as B  # noqa: E402
import p1_reconstructed as R  # noqa: E402
import p1r_b as PB  # noqa: E402

SCHEMA = "sportsedge-nfl-p1r-u-v1"
LAG = 4
TIERS = {"receiving_yards": ("targets", (0.12, 0.20)), "receptions": ("targets", (0.12, 0.20)),
         "rushing_yards": ("carries", (0.25, 0.50))}
TIER_NAMES = ("LOW", "MID", "HIGH")
P1R_B_TABLE_SHA256 = "7633266a4538d537f63289843aa81639dbdef430f2c77e551ce64667ccab1b97"   # results/p1r_b_20261205.json
ALPHA = 0.05 / 2
DEV_SEASONS = range(2023, 2026)


def edges(stat):
    return PB.REC_EDGES_B if stat == "receptions" else None


class Usage:
    """Point-in-time usage shares from the same stats rows P1 reads."""

    def __init__(self, rows):
        team = defaultdict(lambda: [0.0, 0.0])
        for g in rows:
            t = team[(g["season"], g["week"], g["team"])]
            t[0] += g["targets"]
            t[1] += g["carries"]
        self.hist = defaultdict(list)            # player -> [(key, target share, carry share)]
        for g in rows:
            tt, tc = team[(g["season"], g["week"], g["team"])]
            self.hist[g["player_id"]].append((g["season"] * 100 + g["week"],
                                              g["targets"] / tt if tt > 0 else 0.0,
                                              g["carries"] / tc if tc > 0 else 0.0))
        for v in self.hist.values():
            v.sort()

    def tier(self, pid, before, stat):
        if stat not in TIERS:
            return None
        prior = [h for h in self.hist.get(pid, []) if h[0] < before][-LAG:]
        if not prior:
            return None
        col = 1 if TIERS[stat][0] == "targets" else 2
        s = sum(h[col] for h in prior) / len(prior)
        lo, hi = TIERS[stat][1]
        return TIER_NAMES[0] if s < lo else TIER_NAMES[1] if s < hi else TIER_NAMES[2]


def train_pairs_tiered(P, H, U, rows):
    """Same population and forecasts as R.train_pairs, plus the tier: {stat: [(f, y, tier)]}."""
    out = defaultdict(list)
    pm_cache = {}
    for g in rows:
        if g["season"] not in R.TRAIN:
            continue
        wk = P.key(g)
        if wk not in pm_cache:
            pm_cache[wk] = H.pos_means(wk)
        qb = g["position"] == "QB"
        p = H.project(g["player_id"], g["position"], wk, pm_cache[wk], min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        for s in R.MARKET.values():
            if (s in R.PASSING) != qb:
                continue
            out[s].append((p[s], g[s], U.tier(g["player_id"], wk, s)))
    return out


def build(P, Q, rows):
    H, U = P.History(rows), Usage(rows)
    tp = train_pairs_tiered(P, H, U, rows)
    pairs = {s: [(f, y) for f, y, _ in v] for s, v in tp.items()}
    base = PB.table_b(Q, pairs, Q.fit_table(pairs, train_seasons=list(R.TRAIN)))
    if Q.table_sha256(base) != P1R_B_TABLE_SHA256:
        raise SystemExit("BASE_TABLE_IS_NOT_P1R_B")          # the comparator must be exactly P1R-B
    tiers = {}
    for t in TIER_NAMES:
        tiers[t] = {}
        for s in TIERS:
            sub = Q.fit_table({s: [(f, y) for f, y, k in tp[s] if k == t]}, edges=edges(s),
                              train_seasons=list(R.TRAIN))
            tiers[t][s] = {"edges": sub["edges_by_stat"][s], "bins": sub["stats"][s]}
    return dict(schema=SCHEMA, status="PAPER_RESEARCH_ONLY", base_table=base, base_sha256=Q.table_sha256(base),
                tiers=tiers, tier_rule=dict(lag=LAG, cuts={s: list(v[1]) for s, v in TIERS.items()},
                                            share_of={s: v[0] for s, v in TIERS.items()}),
                train_seasons=list(R.TRAIN), min_bin=Q.MIN_BIN)


def price_u(Q, T, stat, f, line, tier):
    """(p_over P1R-U, p_over P1R-B, flag). P1R-U uses its tier cell only when that cell is stored."""
    b = Q.price(T["base_table"], stat, f, line)
    if b["p_over"] is None:
        return None, None, "PRICER_" + b["flag"]
    if stat in TIERS and tier is not None:
        cell = T["tiers"][tier][stat]
        i = Q._bin_index(f, Q._deser(cell["edges"]))
        if i is not None and str(i) in cell["bins"]:
            sub = dict(T["base_table"], edges_by_stat={stat: cell["edges"]}, stats={stat: cell["bins"]})
            u = Q.price(sub, stat, f, line)
            return u["p_over"], b["p_over"], "TIER_" + tier
    return b["p_over"], b["p_over"], "TIER_FALLBACK" if stat in TIERS else "NO_TIER_PASSING"


def table_sha(T):
    return hashlib.sha256(json.dumps(T, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def dev(P, Q, rows, T):
    """DEV only (seasons 2023-25, no market lines): event Y > pseudo-line (forecast rounded to x.5)."""
    H, U = P.History(rows), Usage(rows)
    acc, pm = defaultdict(list), {}
    for g in rows:
        if g["season"] not in DEV_SEASONS or g["position"] == "QB":
            continue
        wk = P.key(g)
        if wk not in pm:
            pm[wk] = H.pos_means(wk)
        p = H.project(g["player_id"], g["position"], wk, pm[wk])
        if p["n_games"] < 3:
            continue
        for s in TIERS:
            f = p[s]
            if not f > 0:
                continue
            line = int(f) + 0.5
            t = U.tier(g["player_id"], wk, s)
            pu, pb, flag = price_u(Q, T, s, f, line, t)
            if pu is None:
                continue
            y = 1.0 if g[s] > line else 0.0
            acc[(s, t or "NONE")].append((pu, pb, y))
    out = {}
    for (s, t), v in sorted(acc.items()):
        n = len(v)
        out[f"{s}|{t}"] = dict(n=n, over_rate=round(sum(x[2] for x in v) / n, 3),
                               mean_p_u=round(sum(x[0] for x in v) / n, 3), mean_p_b=round(sum(x[1] for x in v) / n, 3),
                               brier_u=round(sum((x[0] - x[2]) ** 2 for x in v) / n, 4),
                               brier_b=round(sum((x[1] - x[2]) ** 2 for x in v) / n, 4))
    return out


def boot(rows, a, b, alpha=ALPHA, reps=B.REPS):
    by = defaultdict(list)
    for x in rows:
        by[x["game"]].append(x)
    keys = sorted(by)
    rng = random.Random(B.SEED)
    st = []
    for _ in range(reps):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(B._brier(pool, a) - B._brier(pool, b))
    st.sort()
    return [round(st[int(alpha / 2 * reps)], 5), round(st[int((1 - alpha / 2) * reps) - 1], 5)]


def score(P, Q, rows, T, graded, weeks, min_rows=300, min_games=20):
    """Forward scoring on graded DK rows (N2-enrolled rows; see PREREG_p1r_u.md)."""
    H, U = P.History(rows), Usage(rows)
    ids = defaultdict(set)
    for g in rows:
        if g["season"] == 2026:
            ids[(B.pname(g["player_name"]), g["team"])].add((g["player_id"], g["position"]))
    census, scored, pm = Counter(), [], {}
    for x in graded:
        stat = R.MARKET.get(x["market"])
        if stat not in TIERS:
            census["NOT_A_TIERED_MARKET:" + x["market"]] += 1
            continue
        wk = weeks.get(x["game"])
        if wk is None:
            census["NO_WEEK_MATCH"] += 1
            continue
        cand = ids.get((B.pname(x["player"]), R.ABBR.get(x["team"], x["team"])), set())
        if len(cand) != 1:
            census["PLAYER_ID_" + ("UNMATCHED" if not cand else "AMBIGUOUS")] += 1
            continue
        pid, pos = next(iter(cand))
        if pos == "QB":
            census["POSITION_MARKET_MISMATCH"] += 1
            continue
        before = 2026 * 100 + wk
        if before not in pm:
            pm[before] = H.pos_means(before)
        p = H.project(pid, pos, before, pm[before])
        if p["n_games"] < 3:
            census["FEWER_THAN_3_PRIOR_GAMES"] += 1
            continue
        pu, pb, flag = price_u(Q, T, stat, p[stat], float(x["line"]), U.tier(pid, before, stat))
        if pu is None:
            census[flag] += 1
            continue
        census["SCORED"] += 1
        census[flag] += 1
        scored.append(dict(game=x["game"], player=x["player"], market=x["market"], line=x["line"], week=wk,
                           tier=flag, p_u=round(pu, 4), p_b=round(pb, 4), p_market=x["p_market"], y=x["y"]))
    games = len({r["game"] for r in scored})
    res = dict(n=len(scored), games=games, census=dict(census))
    if len(scored) < min_rows or games < min_games:
        res["status"] = "BELOW_STOPPING_RULE_COUNTS_ONLY"
        return res, scored
    res["brier"] = {k: round(B._brier(scored, k), 5) for k in ("p_u", "p_b", "p_market")}
    res["U1_p1ru_minus_p1rb"] = dict(ci=boot(scored, "p_u", "p_b"))
    res["U2_p1ru_minus_dk"] = dict(ci=boot(scored, "p_u", "p_market"))
    for k in ("U1_p1ru_minus_p1rb", "U2_p1ru_minus_dk"):
        res[k]["passes"] = res[k]["ci"][1] < 0
    res["status"] = "EXPLORATORY_UNDER_30_GAMES" if games < 30 else "CONFIRMATORY"
    return res, scored


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("build", "dev", "score"))
    for k in ("--stats-dir", "--p1", "--pricer", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--table")
    ap.add_argument("--games")
    ap.add_argument("--graded")
    a = ap.parse_args(argv)
    P = R.load_mod(a.p1, "p1")
    Q = R.load_mod(a.pricer, "pricer")
    P.HL, P.K = 8.0, 1.0
    rows = R.load_stats(a.stats_dir, P.STATS)
    if a.cmd == "build":
        T = build(P, Q, rows)
        T["code"] = dict(p1_props_model_blob=R.blob_sha(a.p1), pricer_blob=R.blob_sha(a.pricer))
        Path(a.out).write_text(json.dumps(T, indent=1) + "\n")
        cells = {t: {s: {k: v["n"] for k, v in T["tiers"][t][s]["bins"].items()} for s in TIERS} for t in TIER_NAMES}
        print(json.dumps(dict(base_sha256=T["base_sha256"], table_sha256=table_sha(T), cells=cells), indent=1))
        return
    T = json.loads(Path(a.table).read_text())
    if a.cmd == "dev":
        out = dict(status="DEV_DESCRIPTIVE_NO_MARKET_NOT_A_TEST", seasons=list(DEV_SEASONS),
                   table_sha256=table_sha(T), result=dev(P, Q, rows, T))
    else:
        graded = [x for x in json.loads(Path(a.graded).read_text()) if x["status"] == "GRADED"]
        res, scored = score(P, Q, rows, T, graded, R.week_of(a.games, graded))
        out = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="PREREG_p1r_u.md", table_sha256=table_sha(T),
                   result=res, rows=scored)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out.get("result") if a.cmd == "score" else out["result"], indent=1)[:4000])


if __name__ == "__main__":
    sys.exit(main())
