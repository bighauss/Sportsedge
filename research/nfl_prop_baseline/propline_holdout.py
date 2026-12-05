"""Fresh-data holdout for the NFL prop challengers on PropLine DK closes (PREREG_propline_holdout.md).
PAPER / 0u / NON_COUNTED. Research only. Source: PropLine `graded-player-props-sample` (CC BY 4.0), the
publisher's file `nfl_graded_props_14d.csv.gz`. Raw rows and per-row outputs carry DraftKings-derived prices
and stay OFF the repository; only aggregates are committed.

  cohort --propline GZ --games games.csv --players players.csv --out COHORT.json
      Outcome-free: the outcome columns are dropped on read, before anything else is looked at.
  score  --cohort COHORT.json --propline GZ --stats-dir DIR --snap-dir DIR --players players.csv
         --p1 props_model.py --pricer empirical_ratio_pricer.py --out RESULT.json [--rows-out ROWS.json]
      Prices every cohort row with P1R, P1R-B and P1R-C, settles it from nflverse weekly stats (independent of
      PropLine) and cross-checks PropLine's own `actual_value`.
"""
import argparse, copy, csv, datetime as dt, gzip, hashlib, json, math, random, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline as B  # noqa: E402  (frozen v5 devig_power, read-only)
import p1_reconstructed as R  # noqa: E402
import p1r_b as RB  # noqa: E402
import p1r_c as C  # noqa: E402

OUTCOME_COLS = ("home_score", "away_score", "resolution", "actual_value", "resolved_at")
MARKETS = {"player_receptions": "receptions", "player_reception_yds": "receiving_yards",
           "player_rush_yds": "rushing_yards", "player_pass_yds": "passing_yards"}
TEAM = {"Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF",
        "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE",
        "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
        "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC",
        "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA",
        "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
        "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF",
        "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}
K_COMPARISONS = 4
ALPHA = 0.05 / K_COMPARISONS
MIN_BLOCKS, CONFIRMATORY_BLOCKS = 5, 30


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ts(s):
    return dt.datetime.fromisoformat(s)


def read_quotes(gz):
    """DraftKings O/U rows of the four P1 markets, outcome columns removed on read."""
    out = []
    for r in csv.DictReader(gzip.open(gz, "rt")):
        if r["bookmaker"] != "draftkings" or r["market"] not in MARKETS or r["outcome_name"] not in ("Over", "Under"):
            continue
        out.append({k: v for k, v in r.items() if k not in OUTCOME_COLS})
    return out


def build_cohort(quotes, games_csv, players_csv):
    espn = defaultdict(set)
    for r in csv.DictReader(open(players_csv)):
        if r.get("espn_id") and r.get("gsis_id"):
            espn[r["espn_id"]].add(r["gsis_id"])
    sched = [r for r in csv.DictReader(open(games_csv)) if r["season"] == "2026"]
    sides = defaultdict(lambda: defaultdict(list))
    for q in quotes:
        sides[(q["event_id"], q["player_id"], q["market"])][q["outcome_name"]].append(q)
    census, rows = Counter(), []
    for (eid, pid, mkt), s in sorted(sides.items()):
        pairs = [(o, u) for o in s["Over"] for u in s["Under"]
                 if o["closing_point"] and o["closing_point"] == u["closing_point"]
                 and o["closing_price"] and u["closing_price"] and o["closing_at"] and o["closing_at"] == u["closing_at"]]
        if not pairs:
            census["NO_SYNCHRONIZED_TWO_SIDED_CLOSE"] += 1; continue
        if len({(o["closing_point"], o["closing_at"]) for o, _ in pairs}) != 1:
            census["AMBIGUOUS_MULTIPLE_CLOSES"] += 1; continue
        o, u = pairs[0]
        if ts(o["closing_at"]) >= ts(o["commence_time"]):
            census["CLOSE_NOT_BEFORE_KICKOFF"] += 1; continue
        if not pid.startswith("espn:") or len(espn.get(pid[5:], ())) != 1:
            census["PLAYER_ID_UNMATCHED"] += 1; continue
        kick_et = (ts(o["commence_time"]) - dt.timedelta(hours=4)).date().isoformat()   # September: EDT
        hit = [g for g in sched if g["home_team"] == TEAM.get(o["home_team"]) and g["away_team"] == TEAM.get(o["away_team"])
               and g["gameday"] == kick_et]
        if len(hit) != 1:
            census["EVENT_NOT_IN_SCHEDULE"] += 1; continue
        p_over, _ = B.devig_power(B.implied(o["closing_price"]), B.implied(u["closing_price"]))
        census["COHORT"] += 1
        rows.append(dict(key=f"{eid}|{pid}|{mkt}|{o['closing_point']}|{o['closing_at']}", event_id=eid,
                         game_id=hit[0]["game_id"], week=int(hit[0]["week"]), gsis_id=next(iter(espn[pid[5:]])),
                         espn_id=pid, player=o["player_name"], market=mkt, stat=MARKETS[mkt],
                         line=float(o["closing_point"]), price_over=int(o["closing_price"]),
                         price_under=int(u["closing_price"]), closing_at=o["closing_at"],
                         commence_time=o["commence_time"], p_market=p_over, outcome_ids=[o["outcome_id"], u["outcome_id"]]))
    keys = [r["key"] for r in rows]
    if len(keys) != len(set(keys)):
        raise SystemExit("DUPLICATE_ROW_KEY")
    return rows, census


def brier(rows, k):
    return sum((x[k] - x["y"]) ** 2 for x in rows) / len(rows)


def logloss(rows, k):
    return -sum(math.log(min(max(x[k] if x["y"] else 1 - x[k], 1e-6), 1)) for x in rows) / len(rows)


def boot(rows, a, b, cluster="event_id", alpha=ALPHA, reps=B.REPS):
    by = defaultdict(list)
    for x in rows:
        by[x[cluster]].append(x)
    keys = sorted(by)
    if len(keys) < MIN_BLOCKS:
        return dict(ci=None, blocks=len(keys), status="WITHHELD_FEWER_THAN_5_BLOCKS")
    rng = random.Random(B.SEED); st = []
    for _ in range(reps):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(brier(pool, a) - brier(pool, b))
    st.sort()
    ci = [round(st[int(alpha / 2 * reps)], 5), round(st[int((1 - alpha / 2) * reps) - 1], 5)]
    return dict(ci=ci, blocks=len(keys), passes=ci[1] < 0,
                status="CONFIRMATORY" if len(keys) >= CONFIRMATORY_BLOCKS else "EXPLORATORY_UNDER_30_BLOCKS")


def calibration(rows, k):
    bins = defaultdict(list)
    for x in rows:
        bins[min(int(x[k] * 10), 9)].append(x)
    return {f"{b/10:.1f}": dict(n=len(v), mean_p=round(sum(x[k] for x in v) / len(v), 3),
                                hit=round(sum(x["y"] for x in v) / len(v), 3)) for b, v in sorted(bins.items())}


def score(a):
    cohort = json.loads(Path(a.cohort).read_text())["rows"]
    P = R.load_mod(a.p1, "p1"); Q = R.load_mod(a.pricer, "pricer"); P.HL, P.K = 8.0, 1.0
    rows_proxy = R.load_stats(a.stats_dir, P.STATS)
    rows_snap = copy.deepcopy(rows_proxy)
    snap_census = C.apply_snaps(rows_snap, C.load_snaps(a.snap_dir, a.players))
    Hp, Hs = P.History(rows_proxy), P.History(rows_snap)
    pairs = R.train_pairs(P, Hp, rows_proxy)
    t_r = Q.fit_table(pairs, train_seasons=list(R.TRAIN)); t_b = RB.table_b(Q, pairs, t_r)
    t_c, refit = C.fit_c(Q, C.train_pairs_c(P, Hs, rows_snap), t_b)
    # Independent settlement: nflverse weekly stats; PropLine's own result is a cross-check only.
    stat_of = {(g["player_id"], g["week"]): g for g in rows_proxy if g["season"] == 2026}
    theirs = {}
    for r in csv.DictReader(gzip.open(a.propline, "rt")):
        if r["bookmaker"] == "draftkings" and r["outcome_name"] == "Over":
            theirs[(r["event_id"], r["player_id"], r["market"], r["closing_point"])] = (r["resolution"], r["actual_value"])
    census, scored, pm_p, pm_s = Counter(), [], {}, {}
    for x in cohort:
        hist = Hp.by.get(x["gsis_id"], [])
        if not hist:
            census["NO_P1_HISTORY"] += 1; continue
        pos = hist[-1]["position"]
        if (x["stat"] in R.PASSING) != (pos == "QB"):
            census["POSITION_MARKET_MISMATCH"] += 1; continue
        before = 2026 * 100 + x["week"]
        if before not in pm_p:
            pm_p[before] = Hp.pos_means(before)
        p = Hp.project(x["gsis_id"], pos, before, pm_p[before], min_pct=0.5 if pos == "QB" else 0.0)
        if p["n_games"] < 3:
            census["FEWER_THAN_3_PRIOR_GAMES"] += 1; continue
        pr, pb = Q.price(t_r, x["stat"], p[x["stat"]], x["line"]), Q.price(t_b, x["stat"], p[x["stat"]], x["line"])
        if pr["p_over"] is None or pb["p_over"] is None:
            census["P1R_CANNOT_PRICE"] += 1; continue
        res, act = theirs.get((x["event_id"], x["espn_id"], x["market"], f"{x['line']:g}"),
                              theirs.get((x["event_id"], x["espn_id"], x["market"], str(x["line"])), (None, None)))
        if res and res.lower() in ("void", "cancelled", "canceled", "refund", "push"):
            census["PROPLINE_VOID_OR_PUSH"] += 1; continue
        g = stat_of.get((x["gsis_id"], x["week"]))
        if g is None:
            census["NO_INDEPENDENT_RESULT"] += 1; continue
        v = g[x["stat"]]
        if act not in (None, "") and abs(float(act) - v) > 0.5:
            census["RESULT_CONFLICT_PROPLINE_VS_NFLVERSE"] += 1; continue
        if v == x["line"]:
            census["PUSH"] += 1; continue
        pc, why = C.price_c(P, Q, Hs, t_c, x["gsis_id"], pos, x["stat"], before, x["line"], pm_s)
        census["SCORED"] += 1; census[why] += 1
        scored.append(dict(key=x["key"], event_id=x["event_id"], market=x["market"], week=x["week"],
                           y=1.0 if v > x["line"] else 0.0, p_market=x["p_market"], p_r=pr["p_over"], p_b=pb["p_over"],
                           p_c=pc if pc is not None else pb["p_over"], c_basis=why,
                           propline_agrees=None if act in (None, "") else abs(float(act) - v) <= 0.5))
    if len({s["key"] for s in scored}) != len(scored):
        raise SystemExit("DUPLICATE_ROW_KEY")
    cmp = dict(C1_p1rb_minus_p1r=boot(scored, "p_b", "p_r"), C2_p1rb_minus_dk=boot(scored, "p_b", "p_market"),
               C3_p1rc_minus_p1rb=boot(scored, "p_c", "p_b"), C4_p1rc_minus_dk=boot(scored, "p_c", "p_market"))
    by = defaultdict(list)
    for s in scored:
        by[s["market"]].append(s)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED_FRESH_HOLDOUT", prereg="PREREG_propline_holdout.md",
               source=dict(name="PropLine graded-player-props-sample (CC BY 4.0)", file=Path(a.propline).name,
                           sha256=sha(a.propline)),
               cohort_rows=len(cohort), census=dict(census), snap_census=dict(snap_census), n=len(scored),
               events=len({s["event_id"] for s in scored}), alpha_each=ALPHA, k=K_COMPARISONS,
               brier={k: round(brier(scored, k), 5) for k in ("p_r", "p_b", "p_c", "p_market")},
               logloss={k: round(logloss(scored, k), 5) for k in ("p_r", "p_b", "p_c", "p_market")},
               comparisons=cmp,
               by_market={m: dict(n=len(v), over_rate=round(sum(x["y"] for x in v) / len(v), 3),
                                  **{f"brier_{k}": round(brier(v, k), 4) for k in ("p_r", "p_b", "p_c", "p_market")},
                                  **{f"mean_{k}": round(sum(x[k] for x in v) / len(v), 3) for k in ("p_b", "p_c", "p_market")})
                          for m, v in sorted(by.items())},
               calibration={k: calibration(scored, k) for k in ("p_b", "p_c", "p_market")},
               propline_result_agreement=dict(Counter(str(s["propline_agrees"]) for s in scored)),
               tables=dict(p1r=Q.table_sha256(t_r), p1r_b=Q.table_sha256(t_b), p1r_c=Q.table_sha256(t_c), p1r_c_bins_refit=refit),
               inputs={"cohort": sha(a.cohort), "players.csv": sha(a.players)})
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    if a.rows_out:
        Path(a.rows_out).write_text(json.dumps(scored) + "\n")
    print(json.dumps({k: res[k] for k in ("census", "n", "events", "brier", "logloss", "comparisons")}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cohort")
    for k in ("--propline", "--games", "--players", "--out"):
        c.add_argument(k, required=True)
    s = sub.add_parser("score")
    for k in ("--cohort", "--propline", "--stats-dir", "--snap-dir", "--players", "--p1", "--pricer", "--out"):
        s.add_argument(k, required=True)
    s.add_argument("--rows-out")
    a = ap.parse_args(argv)
    if a.cmd == "cohort":
        rows, census = build_cohort(read_quotes(a.propline), a.games, a.players)
        Path(a.out).write_text(json.dumps(dict(source_sha256=sha(a.propline), census=dict(census), rows=rows)) + "\n")
        print(json.dumps(dict(census=dict(census), events=len({r["event_id"] for r in rows}),
                              by_market=dict(Counter(r["market"] for r in rows)),
                              weeks=dict(Counter(r["week"] for r in rows))), indent=1))
    else:
        score(a)


if __name__ == "__main__":
    main()
