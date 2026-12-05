"""K1 vs mean reversion on DK open-to-close moves (PREREGISTRATION_K1_vs_reversion.md). PAPER / 0u / NON_COUNTED.
No outcomes are used. Raw PropLine/Statcast rows and per-row outputs stay off the repository.

  python3 k1_vs_reversion.py --propline A.gz B.gz --statcast-dir DIR --k1 k1.py --out OUT.json
"""
import argparse, collections, csv, datetime as dt, gzip, importlib.util, json, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "mlb_prop_market"))
import k1_vs_dk as KD  # noqa: E402  (per_game, blob pin, frozen v5 de-vig)

OUTCOME_COLS = ("home_score", "away_score", "resolution", "actual_value", "resolved_at")
TEAM = {"Arizona Diamondbacks": "AZ", "Atlanta Braves": "ATL", "Baltimore Orioles": "BAL", "Boston Red Sox": "BOS",
        "Chicago Cubs": "CHC", "Chicago White Sox": "CWS", "Cincinnati Reds": "CIN", "Cleveland Guardians": "CLE",
        "Colorado Rockies": "COL", "Detroit Tigers": "DET", "Houston Astros": "HOU", "Kansas City Royals": "KC",
        "Los Angeles Angels": "LAA", "Los Angeles Dodgers": "LAD", "Miami Marlins": "MIA", "Milwaukee Brewers": "MIL",
        "Minnesota Twins": "MIN", "New York Mets": "NYM", "New York Yankees": "NYY", "Athletics": "ATH",
        "Oakland Athletics": "ATH", "Philadelphia Phillies": "PHI", "Pittsburgh Pirates": "PIT", "San Diego Padres": "SD",
        "San Francisco Giants": "SF", "Seattle Mariners": "SEA", "St. Louis Cardinals": "STL", "Tampa Bay Rays": "TB",
        "Texas Rangers": "TEX", "Toronto Blue Jays": "TOR", "Washington Nationals": "WSH"}
SEED, REPS, THRESH = 20261205, 2000, 0.05
KNOWN_AT = dt.time(10, 0)   # a game on ET date X is treated as known from (X + 1 day) 10:00 UTC


def ts(s):
    return dt.datetime.fromisoformat(s)


def cohort(paths):
    sides = collections.defaultdict(lambda: collections.defaultdict(list))
    for p in paths:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "pitcher_strikeouts" and r["outcome_name"] in ("Over", "Under"):
                r = {k: v for k, v in r.items() if k not in OUTCOME_COLS}
                sides[(r["event_id"], r["player_id"])][r["outcome_name"]].append(r)
    census, rows = collections.Counter(), []
    for (eid, pid), s in sorted(sides.items()):
        if len(s["Over"]) != 1 or len(s["Under"]) != 1:
            census["NOT_EXACTLY_ONE_PAIR"] += 1; continue
        o, u = s["Over"][0], s["Under"][0]
        if not (o["opening_point"] and o["closing_point"] and o["opening_point"] == u["opening_point"]
                and o["closing_point"] == u["closing_point"]):
            census["MISSING_OR_UNEQUAL_POINTS"] += 1; continue
        if o["opening_point"] != o["closing_point"]:
            census["LINE_MOVED"] += 1; continue
        if not all((o["opening_price"], u["opening_price"], o["closing_price"], u["closing_price"])):
            census["MISSING_PRICE"] += 1; continue
        if not (o["opening_at"] and o["opening_at"] == u["opening_at"] and o["closing_at"] and o["closing_at"] == u["closing_at"]):
            census["UNSYNCHRONIZED_TIMES"] += 1; continue
        if not ts(o["opening_at"]) < ts(o["closing_at"]) < ts(o["commence_time"]):
            census["TIME_ORDER"] += 1; continue
        if not (pid.startswith("mlb:") and pid[4:].isdigit()):
            census["NO_MLBAM_ID"] += 1; continue
        census["COHORT"] += 1
        p_open, _ = KD.devig_power(KD.implied(o["opening_price"]), KD.implied(u["opening_price"]))
        p_close, _ = KD.devig_power(KD.implied(o["closing_price"]), KD.implied(u["closing_price"]))
        rows.append(dict(event_id=eid, pitcher=int(pid[4:]), line=float(o["closing_point"]), opening_at=o["opening_at"],
                         game_date=(ts(o["commence_time"]) - dt.timedelta(hours=4)).date(),
                         home=TEAM.get(o["home_team"]), away=TEAM.get(o["away_team"]), p_open=p_open, p_close=p_close))
    return rows, census


def k1_at_open(pg, K, rows):
    """K1 (#652 logic unchanged) per row from games known before its opening; DK-listed pitcher; event opponent."""
    for x in rows:
        t = ts(x["opening_at"]).astimezone(dt.timezone.utc)
        last_known = (t - dt.timedelta(hours=KNOWN_AT.hour)).date() - dt.timedelta(days=1)
        x["cutoff"] = last_known if dt.datetime.combine(last_known + dt.timedelta(days=1), KNOWN_AT, dt.timezone.utc) < t \
            else last_known - dt.timedelta(days=1)
    lg = dict(k=0, pa=0, sbf=0, sn=0)
    pit_season = collections.defaultdict(lambda: [0, 0]); opp_season = collections.defaultdict(lambda: [0, 0])
    pit_starts = collections.defaultdict(list); last_team = {}
    pending = sorted(range(len(rows)), key=lambda i: rows[i]["cutoff"]); census = collections.Counter()

    def serve(before):
        nonlocal pending
        L, Lbf = lg["k"] / lg["pa"], lg["sbf"] / lg["sn"]
        while pending and rows[pending[0]]["cutoff"] < before:
            x = rows[pending.pop(0)]
            team = last_team.get(x["pitcher"])
            if x["home"] is None or x["away"] is None:
                census["EVENT_TEAM_UNMAPPED"] += 1; continue
            if team not in (x["home"], x["away"]):
                census["PITCHER_TEAM_NOT_IN_EVENT"] += 1; continue
            opp = x["away"] if team == x["home"] else x["home"]
            season = x["game_date"].year
            ck, cbf = pit_season[(season, x["pitcher"])]; pk, pbf = pit_season[(season - 1, x["pitcher"])]
            prate = K.pitcher_rate(ck, cbf, K.pitcher_prior(pk, pbf, L))
            ok, opa = opp_season[(season, opp)]
            pmf = K.k_pmf(K.expected_bf([b for (_, b, _) in pit_starts[x["pitcher"]]], Lbf), K.log5(prate, K.opp_rate(ok, opa, L), L))
            x["p_k1"] = K.p_over(pmf, x["line"]); census["PRICED"] += 1

    for day, g in pg.groupby("game_date", sort=True):
        if lg["pa"]:
            serve(day)
        season = int(g.season.iloc[0])
        for r in g.itertuples(index=False):
            pit_season[(season, r.pitcher)][0] += r.k; pit_season[(season, r.pitcher)][1] += r.bf
            opp_season[(season, r.bat_team)][0] += r.k; opp_season[(season, r.bat_team)][1] += r.bf
            lg["k"] += r.k; lg["pa"] += r.bf; last_team[int(r.pitcher)] = r.fld_team
            if r.is_start:
                pit_starts[r.pitcher].append((season, int(r.bf), int(r.k))); lg["sbf"] += r.bf; lg["sn"] += 1
    serve(dt.date.max)
    return census


def ols(rows):
    """move = a + b_rev * r + b_k1 * k, by the normal equations (3x3)."""
    X = [(1.0, 0.5 - x["p_open"], x["p_k1"] - x["p_open"]) for x in rows]
    y = [x["p_close"] - x["p_open"] for x in rows]
    A = [[sum(a[i] * a[j] for a in X) for j in range(3)] for i in range(3)]
    b = [sum(a[i] * v for a, v in zip(X, y)) for i in range(3)]
    for c in range(3):                                   # Gauss-Jordan
        piv = max(range(c, 3), key=lambda r: abs(A[r][c])); A[c], A[piv] = A[piv], A[c]; b[c], b[piv] = b[piv], b[c]
        for r in range(3):
            if r != c:
                f = A[r][c] / A[c][c]
                A[r] = [A[r][j] - f * A[c][j] for j in range(3)]; b[r] -= f * b[c]
    return [b[i] / A[i][i] for i in range(3)]


def boot(rows, key, alpha=0.05):
    by = collections.defaultdict(list)
    for x in rows:
        by[key(x)].append(x)
    keys = sorted(by); rng = random.Random(SEED); st = []
    for _ in range(REPS):
        st.append(ols([x for k in (rng.choice(keys) for _ in keys) for x in by[k]])[2])
    st.sort()
    return dict(ci=[round(st[int(alpha / 2 * REPS)], 4), round(st[int((1 - alpha / 2) * REPS) - 1], 4)], blocks=len(keys),
                status="CONFIRMATORY" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_BLOCKS")


def signed(rows, pcol):
    out = {}
    for i, x in enumerate(rows):
        d = x[pcol] - x["p_open"]
        if abs(d) >= THRESH:
            out[i] = (1 if d > 0 else -1) * (x["p_close"] - x["p_open"])
    return out


def describe(s):
    v = list(s.values())
    return dict(acted=len(v), mean_signed_move_pp=round(100 * sum(v) / len(v), 3) if v else None,
                share_positive=round(sum(a > 0 for a in v) / len(v), 3) if v else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--propline", nargs="+", required=True); ap.add_argument("--statcast-dir", required=True)
    ap.add_argument("--k1", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if KD.blob_sha(a.k1) != KD.K1_BLOB:
        raise SystemExit("K1_FILE_NOT_THE_PREREGISTERED_BLOB")
    spec = importlib.util.spec_from_file_location("k1", a.k1); K = importlib.util.module_from_spec(spec); spec.loader.exec_module(K)
    rows, census = cohort(a.propline)
    kc = k1_at_open(KD.per_game(a.statcast_dir), K, rows)
    rows = [x for x in rows if "p_k1" in x]
    for x in rows:
        x["p_n50"] = 0.5; x["p_shr"] = 0.5 + 0.5 * (x["p_open"] - 0.5)
    coef = ols(rows)
    sk, sn, ss = signed(rows, "p_k1"), signed(rows, "p_n50"), signed(rows, "p_shr")
    both = sorted(set(sk) & set(sn))
    dis = [i for i, x in enumerate(rows) if abs(x["p_k1"] - x["p_open"]) >= THRESH
           and (x["p_k1"] - x["p_open"]) * (0.5 - x["p_open"]) < 0]
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED_NO_OUTCOMES", prereg="PREREGISTRATION_K1_vs_reversion.md",
               cohort_census=dict(census), k1_census=dict(kc), n=len(rows),
               events=len({x["event_id"] for x in rows}), game_dates=len({x["game_date"] for x in rows}),
               ols=dict(intercept=round(coef[0], 5), b_rev=round(coef[1], 4), b_k1=round(coef[2], 4)),
               PRIMARY_b_k1_event_clustered=boot(rows, lambda x: x["event_id"]),
               sensitivity_b_k1_date_blocks=boot(rows, lambda x: x["game_date"]),
               signed_move=dict(K1=describe(sk), N50=describe(sn), SHR=describe(ss)),
               paired_K1_minus_N50_where_both_act=dict(
                   n=len(both), mean_pp=round(100 * sum(sk[i] - sn[i] for i in both) / len(both), 3) if both else None),
               disagreement_subset=dict(n=len(dis), mean_move_toward_K1_pp=round(100 * sum(sk[i] for i in dis) / len(dis), 3)
                                        if dis else None,
                                        share_toward_K1=round(sum(sk[i] > 0 for i in dis) / len(dis), 3) if dis else None))
    res["PRIMARY_pass"] = res["PRIMARY_b_k1_event_clustered"]["ci"][0] > 0
    Path(a.out).write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
