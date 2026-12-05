"""MLB pitcher strikeouts: K1 vs DraftKings on PropLine closes (PREREGISTRATION.md). PAPER / 0u / NON_COUNTED.

K1 is the preregistered projection of #652 (research/proj_challengers/mlb_pitcher_k/k1.py, loaded from a file
pinned by git blob SHA). It beat naive baselines but had no market test; this is that test. Raw PropLine rows,
Statcast data and per-row outputs carry DraftKings-derived prices and stay OFF the repository.

  cohort --propline GZ [GZ ...] --out COHORT.json          outcome columns dropped on read
  score  --cohort COHORT.json --propline GZ [GZ ...] --statcast-dir DIR --k1 k1.py --out RESULT.json [--rows-out F]
"""
import argparse, collections, csv, datetime as dt, gzip, hashlib, importlib.util, json, math, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied  # noqa: E402 (frozen, read-only)

OUTCOME_COLS = ("home_score", "away_score", "resolution", "actual_value", "resolved_at")
K1_BLOB = "e08879a8b885aed93db250592ec23415cabca7db"     # k1.py @ grok-proj/challengers-20261203 (90e9f19e)
K_EVENTS = {"strikeout", "strikeout_double_play"}
SEED, REPS, ALPHA = 20261205, 2000, 0.05
MIN_BLOCKS, CONFIRMATORY_BLOCKS = 5, 30


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def blob_sha(p):
    b = Path(p).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def ts(s):
    return dt.datetime.fromisoformat(s)


def et_date(s):
    """US Eastern calendar date of a UTC time (September: EDT, UTC-4)."""
    return (ts(s) - dt.timedelta(hours=4)).date()


def read_quotes(paths):
    out = []
    for p in paths:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "pitcher_strikeouts" and r["outcome_name"] in ("Over", "Under"):
                out.append({k: v for k, v in r.items() if k not in OUTCOME_COLS})
    return out


def build_cohort(quotes):
    sides = collections.defaultdict(lambda: collections.defaultdict(list))
    for q in quotes:
        sides[(q["event_id"], q["player_id"])][q["outcome_name"]].append(q)
    census, rows = collections.Counter(), []
    for (eid, pid), s in sorted(sides.items()):
        pairs = [(o, u) for o in s["Over"] for u in s["Under"]
                 if o["closing_point"] and o["closing_point"] == u["closing_point"] and o["closing_price"]
                 and u["closing_price"] and o["closing_at"] and o["closing_at"] == u["closing_at"]]
        if not pairs:
            census["NO_SYNCHRONIZED_TWO_SIDED_CLOSE"] += 1; continue
        if len({(o["closing_point"], o["closing_at"]) for o, _ in pairs}) != 1:
            census["AMBIGUOUS_MULTIPLE_CLOSES"] += 1; continue
        o, u = pairs[0]
        if ts(o["closing_at"]) >= ts(o["commence_time"]):
            census["CLOSE_NOT_BEFORE_FIRST_PITCH"] += 1; continue
        if not pid.startswith("mlb:") or not pid[4:].isdigit():
            census["PLAYER_ID_NOT_MLBAM"] += 1; continue
        p_over, _ = devig_power(implied(o["closing_price"]), implied(u["closing_price"]))
        census["COHORT"] += 1
        rows.append(dict(key=f"{eid}|{pid}|{o['closing_point']}|{o['closing_at']}", event_id=eid, pitcher=int(pid[4:]),
                         player=o["player_name"], home=o["home_team"], away=o["away_team"],
                         game_date_et=et_date(o["commence_time"]).isoformat(), commence_time=o["commence_time"],
                         line=float(o["closing_point"]), price_over=int(o["closing_price"]),
                         price_under=int(u["closing_price"]), closing_at=o["closing_at"], p_market=p_over))
    if len({r["key"] for r in rows}) != len(rows):
        raise SystemExit("DUPLICATE_ROW_KEY")
    return rows, census


def per_game(statcast_dir):
    """Per (game, pitcher) BF and K from Statcast, regular season, starter = first pitcher used by a team.
    Same construction as #652's run_k1.per_game_tables."""
    import pandas as pd
    cols = ["game_pk", "game_date", "game_type", "pitcher", "events", "inning_topbot", "home_team", "away_team",
            "at_bat_number"]
    tabs = []
    for y in (2023, 2024, 2025, 2026):
        d = pd.read_parquet(Path(statcast_dir) / f"mlb_statcast_{y}.parquet", columns=cols)
        d = d[(d.game_type == "R") & d.events.notna() & (d.events != "truncated_pa")]
        d["fld_team"] = d.home_team.where(d.inning_topbot == "Top", d.away_team)
        d["bat_team"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
        d["k"] = d.events.isin(K_EVENTS).astype(int)
        d["game_date"] = pd.to_datetime(d.game_date).dt.date
        first = d.sort_values("at_bat_number").groupby(["game_pk", "fld_team"]).pitcher.first().rename("starter")
        pg = d.groupby(["game_pk", "game_date", "fld_team", "bat_team", "pitcher"]).agg(bf=("k", "size"), k=("k", "sum")).reset_index()
        pg = pg.merge(first.reset_index(), on=["game_pk", "fld_team"])
        pg["is_start"] = pg.pitcher == pg.starter
        pg["season"] = y
        tabs.append(pg)
    return pd.concat(tabs).sort_values(["game_date", "game_pk"])


def k1_pmfs(pg, K, want_days):
    """K1's walk-forward state (#652 run_k1.run, unchanged logic): each day priced from strictly earlier dates.
    Returns {(date, pitcher): (pmf, game_pk, bf, k)} for starters on want_days."""
    lg = dict(k=0, pa=0, sbf=0, sn=0)
    pit_season = collections.defaultdict(lambda: [0, 0])
    opp_season = collections.defaultdict(lambda: [0, 0])
    pit_starts = collections.defaultdict(list)
    out = {}
    for day, g in pg.groupby("game_date", sort=True):
        season = int(g.season.iloc[0])
        if day in want_days and lg["pa"] > 0 and lg["sn"] > 0:
            L = lg["k"] / lg["pa"]; Lbf = lg["sbf"] / lg["sn"]
            for r in g[g.is_start].itertuples(index=False):
                ck, cbf = pit_season[(season, r.pitcher)]
                pk, pbf = pit_season[(season - 1, r.pitcher)]
                prate = K.pitcher_rate(ck, cbf, K.pitcher_prior(pk, pbf, L))
                ok, opa = opp_season[(season, r.bat_team)]
                kr = K.log5(prate, K.opp_rate(ok, opa, L), L)
                pmf = K.k_pmf(K.expected_bf([b for (s, b, _) in pit_starts[r.pitcher]], Lbf), kr)
                key = (day, int(r.pitcher))
                out[key] = None if key in out else (pmf, int(r.game_pk), int(r.bf), int(r.k))   # doubleheader start: ambiguous
        for r in g.itertuples(index=False):
            pit_season[(season, r.pitcher)][0] += r.k; pit_season[(season, r.pitcher)][1] += r.bf
            opp_season[(season, r.bat_team)][0] += r.k; opp_season[(season, r.bat_team)][1] += r.bf
            lg["k"] += r.k; lg["pa"] += r.bf
            if r.is_start:
                pit_starts[r.pitcher].append((season, int(r.bf), int(r.k))); lg["sbf"] += r.bf; lg["sn"] += 1
    return out


def brier(rows, k):
    return sum((x[k] - x["y"]) ** 2 for x in rows) / len(rows)


def logloss(rows, k):
    return -sum(math.log(min(max(x[k] if x["y"] else 1 - x[k], 1e-6), 1)) for x in rows) / len(rows)


def boot(rows, a, b, cluster="event_id", alpha=ALPHA, reps=REPS):
    by = collections.defaultdict(list)
    for x in rows:
        by[x[cluster]].append(x)
    keys = sorted(by)
    if len(keys) < MIN_BLOCKS:
        return dict(ci=None, blocks=len(keys), status="WITHHELD_FEWER_THAN_5_BLOCKS")
    rng = random.Random(SEED); st = []
    for _ in range(reps):
        pool = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        st.append(brier(pool, a) - brier(pool, b))
    st.sort()
    ci = [round(st[int(alpha / 2 * reps)], 5), round(st[int((1 - alpha / 2) * reps) - 1], 5)]
    return dict(ci=ci, blocks=len(keys), passes=ci[1] < 0,
                status="CONFIRMATORY" if len(keys) >= CONFIRMATORY_BLOCKS else "EXPLORATORY_UNDER_30_BLOCKS")


def calibration(rows, k):
    bins = collections.defaultdict(list)
    for x in rows:
        bins[min(int(x[k] * 10), 9)].append(x)
    return {f"{b/10:.1f}": dict(n=len(v), mean_p=round(sum(x[k] for x in v) / len(v), 3),
                                hit=round(sum(x["y"] for x in v) / len(v), 3)) for b, v in sorted(bins.items())}


def score(a):
    if blob_sha(a.k1) != K1_BLOB:
        raise SystemExit("K1_FILE_NOT_THE_PREREGISTERED_BLOB")
    spec = importlib.util.spec_from_file_location("k1", a.k1); K = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(K)
    cohort = json.loads(Path(a.cohort).read_text())["rows"]
    days = {dt.date.fromisoformat(r["game_date_et"]) for r in cohort}
    pmfs = k1_pmfs(per_game(a.statcast_dir), K, days)
    theirs = {}
    for p in a.propline:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "pitcher_strikeouts" and r["outcome_name"] == "Over":
                theirs[(r["event_id"], r["player_id"], r["closing_point"])] = (r["resolution"], r["actual_value"])
    census, scored = collections.Counter(), []
    for x in cohort:
        res, act = theirs.get((x["event_id"], f"mlb:{x['pitcher']}", f"{x['line']:g}"),
                              theirs.get((x["event_id"], f"mlb:{x['pitcher']}", str(x["line"])), (None, None)))
        if res and res.lower() in ("void", "cancelled", "canceled", "refund", "push"):
            census["PROPLINE_VOID_OR_PUSH"] += 1; continue
        key = (dt.date.fromisoformat(x["game_date_et"]), x["pitcher"])
        if key not in pmfs:
            census["NOT_A_STARTER_THAT_DATE"] += 1; continue
        if pmfs[key] is None:
            census["AMBIGUOUS_TWO_STARTS_SAME_DATE"] += 1; continue
        pmf, game_pk, bf, k = pmfs[key]
        if act not in (None, "") and abs(float(act) - k) > 0.5:
            census["RESULT_CONFLICT_PROPLINE_VS_STATCAST"] += 1; continue
        if k == x["line"]:
            census["PUSH"] += 1; continue
        census["SCORED"] += 1
        scored.append(dict(key=x["key"], event_id=x["event_id"], game_pk=game_pk, y=1.0 if k > x["line"] else 0.0,
                           p_market=x["p_market"], p_k1=K.p_over(pmf, x["line"]), k1_mean=K.mean_of(pmf),
                           line=x["line"], propline_agrees=None if act in (None, "") else abs(float(act) - k) <= 0.5))
    if len({s["key"] for s in scored}) != len(scored):
        raise SystemExit("DUPLICATE_ROW_KEY")
    for s in scored:
        s["p_blend50"] = 0.5 * s["p_k1"] + 0.5 * s["p_market"]      # descriptive only, not a tested comparison
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED_FRESH_MARKET_TEST", prereg="PREREGISTRATION.md",
               source=dict(name="PropLine graded-player-props-sample (CC BY 4.0)",
                           files={Path(p).name: sha(p) for p in a.propline}),
               k1_blob=K1_BLOB, cohort_rows=len(cohort), census=dict(census), n=len(scored),
               events=len({s["event_id"] for s in scored}),
               brier={k: round(brier(scored, k), 5) for k in ("p_k1", "p_market", "p_blend50")},
               logloss={k: round(logloss(scored, k), 5) for k in ("p_k1", "p_market", "p_blend50")},
               M1_k1_minus_dk=boot(scored, "p_k1", "p_market"),
               mean=dict(p_k1=round(sum(s["p_k1"] for s in scored) / len(scored), 4),
                         p_market=round(sum(s["p_market"] for s in scored) / len(scored), 4),
                         over_rate=round(sum(s["y"] for s in scored) / len(scored), 4),
                         k1_mean_minus_line=round(sum(s["k1_mean"] - s["line"] for s in scored) / len(scored), 3)),
               calibration={k: calibration(scored, k) for k in ("p_k1", "p_market")},
               propline_result_agreement=dict(collections.Counter(str(s["propline_agrees"]) for s in scored)),
               statcast_sha256=json.loads(Path(a.statcast_dir, "SHA256SUMS.json").read_text())
               if Path(a.statcast_dir, "SHA256SUMS.json").exists() else "see SHA256SUMS in the statcast dir")
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    if a.rows_out:
        Path(a.rows_out).write_text(json.dumps(scored) + "\n")
    print(json.dumps({k: res[k] for k in ("census", "n", "events", "brier", "logloss", "M1_k1_minus_dk", "mean")}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cohort"); c.add_argument("--propline", nargs="+", required=True); c.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--propline", nargs="+", required=True)
    for k in ("--cohort", "--statcast-dir", "--k1", "--out"):
        s.add_argument(k, required=True)
    s.add_argument("--rows-out")
    a = ap.parse_args(argv)
    if a.cmd == "cohort":
        rows, census = build_cohort(read_quotes(a.propline))
        Path(a.out).write_text(json.dumps(dict(sources={Path(p).name: sha(p) for p in a.propline},
                                               census=dict(census), rows=rows)) + "\n")
        print(json.dumps(dict(census=dict(census), events=len({r["event_id"] for r in rows}),
                              dates=sorted({r["game_date_et"] for r in rows}),
                              lines=dict(collections.Counter(r["line"] for r in rows))), indent=1))
    else:
        score(a)


if __name__ == "__main__":
    main()
