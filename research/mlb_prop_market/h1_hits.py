"""H1: MLB batter hits vs DraftKings (PREREGISTRATION_H1.md). PAPER / 0u / NON_COUNTED. Research only.

H1 (constants fixed in the preregistration, nothing fitted on the test window):
  p_hit = batter H/PA this season shrunk to his prior with M_BAT PA; prior = previous-season H/PA shrunk to the
          league rate with M_PRIOR PA (league rate from all known plate appearances).
  PA    = discretized Normal(E[PA], PA_SD) truncated to [PA_MIN, PA_MAX];
          E[PA] = (sum of PA in his last 20 games + PA_PRIOR_GAMES * PA_PRIOR) / (n + PA_PRIOR_GAMES).
  hits | PA ~ Binomial(PA, p_hit). No opponent, park or lineup-slot terms.

  cohort --propline A.gz B.gz --out COHORT.json        quotes only; outcome columns dropped on read
  score  --cohort COHORT.json --propline A.gz B.gz --statcast-dir DIR --out RESULT.json [--rows-out F]
"""
import argparse, collections, csv, datetime as dt, gzip, json, math, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import k1_vs_dk as KD  # noqa: E402  (frozen v5 de-vig, sha helpers)

M_BAT, M_PRIOR = 200.0, 300.0
PA_PRIOR, PA_PRIOR_GAMES, PA_SD, PA_MIN, PA_MAX, RECENT = 4.1, 3.0, 0.8, 1, 6, 20
HIT_EVENTS = {"single", "double", "triple", "home_run"}
OUTCOME_COLS = ("home_score", "away_score", "resolution", "actual_value", "resolved_at")
SEED, REPS, K_TESTS = 20261205, 2000, 2
ALPHA = 0.05 / K_TESTS
KNOWN_AT_H = 10                     # a game on ET date X is known from (X + 1 day) 10:00 UTC


def ts(s):
    return dt.datetime.fromisoformat(s)


def known_cutoff(t):
    """Latest ET game date X whose games are known strictly before t (X known from X+1 10:00 UTC)."""
    t = t.astimezone(dt.timezone.utc)
    cut = (t - dt.timedelta(hours=KNOWN_AT_H)).date() - dt.timedelta(days=1)
    if not dt.datetime.combine(cut + dt.timedelta(days=1), dt.time(KNOWN_AT_H), dt.timezone.utc) < t:
        cut -= dt.timedelta(days=1)
    return cut


def binom(n, p):
    return [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]


def hits_pmf(e_pa, p):
    w = {}
    for n in range(PA_MIN, PA_MAX + 1):
        z1, z2 = (n - 0.5 - e_pa) / PA_SD, (n + 0.5 - e_pa) / PA_SD
        w[n] = 0.5 * (math.erf(z2 / math.sqrt(2)) - math.erf(z1 / math.sqrt(2)))
    s = sum(w.values()); pmf = [0.0] * (PA_MAX + 1)
    for n, wn in w.items():
        for k, pk in enumerate(binom(n, p)):
            pmf[k] += wn / s * pk
    return pmf


def p_over(pmf, line):
    return sum(p for k, p in enumerate(pmf) if k > line)


def h1_prob(st, batter, season, line):
    L = st["lg_h"] / st["lg_pa"]
    ph, ppa = st["bat"][(season - 1, batter)]
    prior = (ph + M_PRIOR * L) / (ppa + M_PRIOR) if ppa else L
    ch, cpa = st["bat"][(season, batter)]
    p = (ch + M_BAT * prior) / (cpa + M_BAT)
    recent = st["games"][batter][-RECENT:]
    e_pa = (sum(recent) + PA_PRIOR_GAMES * PA_PRIOR) / (len(recent) + PA_PRIOR_GAMES)
    return p_over(hits_pmf(e_pa, p), line)


def batter_games(statcast_dir):
    import pandas as pd
    cols = ["game_pk", "game_date", "game_type", "batter", "events", "inning_topbot", "home_team", "away_team"]
    tabs = []
    for y in (2023, 2024, 2025, 2026):
        d = pd.read_parquet(Path(statcast_dir) / f"mlb_statcast_{y}.parquet", columns=cols)
        d = d[(d.game_type == "R") & d.events.notna() & (d.events != "truncated_pa")]
        d["bat_team"] = d.away_team.where(d.inning_topbot == "Top", d.home_team)
        d["h"] = d.events.isin(HIT_EVENTS).astype(int)
        d["game_date"] = pd.to_datetime(d.game_date).dt.date
        g = d.groupby(["game_pk", "game_date", "bat_team", "batter"]).agg(pa=("h", "size"), h=("h", "sum")).reset_index()
        g["season"] = y; tabs.append(g)
    return pd.concat(tabs).sort_values(["game_date", "game_pk"])


def walk(bg, requests):
    """requests: {req: (cutoff_date, batter, season, line)} priced from games on dates <= cutoff_date."""
    st = dict(lg_h=0, lg_pa=0, bat=collections.defaultdict(lambda: [0, 0]), games=collections.defaultdict(list))
    pending = sorted(requests, key=lambda r: requests[r][0]); out = {}

    def serve(before):
        while pending and requests[pending[0]][0] < before:
            r = pending.pop(0); _, b, season, line = requests[r]
            out[r] = h1_prob(st, b, season, line)

    for day, g in bg.groupby("game_date", sort=True):
        if st["lg_pa"]:
            serve(day)
        for r in g.itertuples(index=False):
            st["bat"][(int(r.season), int(r.batter))][0] += int(r.h); st["bat"][(int(r.season), int(r.batter))][1] += int(r.pa)
            st["games"][int(r.batter)].append(int(r.pa)); st["lg_h"] += int(r.h); st["lg_pa"] += int(r.pa)
    serve(dt.date.max)
    return out


def read_pairs(paths):
    sides = collections.defaultdict(lambda: collections.defaultdict(list))
    for p in paths:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "batter_hits" and r["outcome_name"] in ("Over", "Under"):
                r = {k: v for k, v in r.items() if k not in OUTCOME_COLS}
                sides[(r["event_id"], r["player_id"])][r["outcome_name"]].append(r)
    return sides


def build_cohort(paths):
    census, close_rows, open_rows = collections.Counter(), [], []
    for (eid, pid), s in sorted(read_pairs(paths).items()):
        if len(s["Over"]) != 1 or len(s["Under"]) != 1:
            census["NOT_EXACTLY_ONE_PAIR"] += 1; continue
        o, u = s["Over"][0], s["Under"][0]
        if not (pid.startswith("mlb:") and pid[4:].isdigit()):
            census["NO_MLBAM_ID"] += 1; continue
        base = dict(event_id=eid, batter=int(pid[4:]), game_date=(ts(o["commence_time"]) - dt.timedelta(hours=4)).date().isoformat(),
                    home=o["home_team"], away=o["away_team"])
        if (o["closing_point"] and o["closing_point"] == u["closing_point"] and o["closing_price"] and u["closing_price"]
                and o["closing_at"] and o["closing_at"] == u["closing_at"] and ts(o["closing_at"]) < ts(o["commence_time"])):
            census["CLOSE_COHORT"] += 1
            close_rows.append(dict(base, key=f"{eid}|{pid}|{o['closing_point']}|{o['closing_at']}", line=float(o["closing_point"]),
                                   p_market=KD.devig_power(KD.implied(o["closing_price"]), KD.implied(u["closing_price"]))[0]))
            if (o["opening_point"] == o["closing_point"] == u["opening_point"] and o["opening_price"] and u["opening_price"]
                    and o["opening_at"] and o["opening_at"] == u["opening_at"] and ts(o["opening_at"]) < ts(o["closing_at"])):
                census["OPEN_CLOSE_COHORT"] += 1
                open_rows.append(dict(close_rows[-1], opening_at=o["opening_at"],
                                      p_open=KD.devig_power(KD.implied(o["opening_price"]), KD.implied(u["opening_price"]))[0]))
            elif o["opening_point"] != o["closing_point"]:
                census["OPEN_LINE_MOVED"] += 1
            else:
                census["OPEN_NOT_USABLE"] += 1
        else:
            census["NO_SYNCHRONIZED_PRE_GAME_CLOSE"] += 1
    return close_rows, open_rows, census


def brier(rows, k):
    return sum((x[k] - x["y"]) ** 2 for x in rows) / len(rows)


def logloss(rows, k):
    return -sum(math.log(min(max(x[k] if x["y"] else 1 - x[k], 1e-6), 1)) for x in rows) / len(rows)


def boot(rows, stat, cluster="event_id"):
    by = collections.defaultdict(list)
    for x in rows:
        by[x[cluster]].append(x)
    keys = sorted(by); rng = random.Random(SEED); st = []
    for _ in range(REPS):
        st.append(stat([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    return dict(ci=[round(st[int(ALPHA / 2 * REPS)], 5), round(st[int((1 - ALPHA / 2) * REPS) - 1], 5)], blocks=len(keys),
                status="CONFIRMATORY" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_BLOCKS")


def b_model(rows):
    import numpy as np
    r = np.array([0.5 - x["p_open"] for x in rows]); k = np.array([x["p_h1"] - x["p_open"] for x in rows])
    y = np.array([x["p_close"] - x["p_open"] for x in rows])
    return float(np.linalg.lstsq(np.c_[np.ones(len(rows)), r, k], y, rcond=None)[0][2])


def score(a):
    coh = json.loads(Path(a.cohort).read_text())
    close_rows, open_rows = coh["close"], coh["open"]
    bg = batter_games(a.statcast_dir)
    req = {}
    moved_cut = 0
    for i, x in enumerate(close_rows):
        gd = dt.date.fromisoformat(x["game_date"])
        cut = min(known_cutoff(ts(x["key"].split("|", 3)[3])), gd - dt.timedelta(days=1))   # amendment A1-PIT
        moved_cut += cut < gd - dt.timedelta(days=1)
        req[("c", i)] = (cut, x["batter"], gd.year, x["line"])
    for i, x in enumerate(open_rows):
        req[("o", i)] = (known_cutoff(ts(x["opening_at"])), x["batter"], dt.date.fromisoformat(x["game_date"]).year, x["line"])
    P = walk(bg, req)
    # independent settlement: Statcast hits for the batter in his team's single game that ET date
    games = collections.defaultdict(list)
    for r in bg.itertuples(index=False):
        games[(r.game_date, int(r.batter))].append((int(r.h), int(r.pa)))
    theirs = {}
    for p in a.propline:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "batter_hits" and r["outcome_name"] == "Over":
                theirs[(r["event_id"], r["player_id"])] = (r["resolution"], r["actual_value"])
    census, scored = collections.Counter(), []
    for i, x in enumerate(close_rows):
        res, act = theirs.get((x["event_id"], f"mlb:{x['batter']}"), (None, None))
        if res and res.lower() in ("void", "cancelled", "canceled", "refund", "push"):
            census["PROPLINE_VOID_OR_PUSH"] += 1; continue
        g = games.get((dt.date.fromisoformat(x["game_date"]), x["batter"]), [])
        if len(g) != 1:
            census["NO_PA_THAT_DATE" if not g else "TWO_GAMES_THAT_DATE"] += 1; continue
        h = g[0][0]
        if act not in (None, "") and abs(float(act) - h) > 0.5:
            census["RESULT_CONFLICT_PROPLINE_VS_STATCAST"] += 1; continue
        if h == x["line"]:
            census["PUSH"] += 1; continue
        census["SCORED"] += 1
        scored.append(dict(key=x["key"], event_id=x["event_id"], y=1.0 if h > x["line"] else 0.0, line=x["line"],
                           p_market=x["p_market"], p_h1=P[("c", i)], propline_agrees=None if act in (None, "") else abs(float(act) - h) <= 0.5))
    if len({s["key"] for s in scored}) != len(scored):
        raise SystemExit("DUPLICATE_ROW_KEY")
    orows = [dict(x, p_h1=P[("o", i)], p_close=x["p_market"]) for i, x in enumerate(open_rows)]
    signed = lambda rs, c: [(1 if x[c] > x["p_open"] else -1) * (x["p_close"] - x["p_open"]) for x in rs if abs(x[c] - x["p_open"]) >= 0.05]
    for x in orows:
        x["p_n50"] = 0.5
    sh, sn = signed(orows, "p_h1"), signed(orows, "p_n50")
    dis = [x for x in orows if abs(x["p_h1"] - x["p_open"]) >= 0.05 and (x["p_h1"] - x["p_open"]) * (0.5 - x["p_open"]) < 0]
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="PREREGISTRATION_H1.md", census=dict(census),
               cohort_census=coh["census"], close_rows_with_earlier_pit_cutoff=moved_cut,
               settlement_agreement=dict(agree=len(scored), conflict=census["RESULT_CONFLICT_PROPLINE_VS_STATCAST"]), n=len(scored), events=len({s["event_id"] for s in scored}), alpha_each=ALPHA,
               brier={k: round(brier(scored, k), 5) for k in ("p_h1", "p_market")},
               logloss={k: round(logloss(scored, k), 5) for k in ("p_h1", "p_market")},
               A1_h1_minus_dk=boot(scored, lambda rs: brier(rs, "p_h1") - brier(rs, "p_market")),
               mean=dict(p_h1=round(sum(s["p_h1"] for s in scored) / len(scored), 4),
                         p_market=round(sum(s["p_market"] for s in scored) / len(scored), 4),
                         over_rate=round(sum(s["y"] for s in scored) / len(scored), 4)),
               by_line={str(l): dict(n=len(v), over_rate=round(sum(s["y"] for s in v) / len(v), 3),
                                     brier_h1=round(brier(v, "p_h1"), 4), brier_dk=round(brier(v, "p_market"), 4))
                        for l, v in sorted(_group(scored, "line").items())},
               propline_result_agreement=dict(collections.Counter(str(s["propline_agrees"]) for s in scored)),
               open_close=dict(n=len(orows), events=len({x["event_id"] for x in orows}), b_h1=round(b_model(orows), 4),
                               A2_b_h1=boot(orows, b_model),
                               H1_signed=dict(acted=len(sh), mean_pp=round(100 * sum(sh) / len(sh), 3) if sh else None),
                               N50_signed=dict(acted=len(sn), mean_pp=round(100 * sum(sn) / len(sn), 3) if sn else None),
                               disagreement=dict(n=len(dis), mean_move_toward_H1_pp=round(100 * sum(
                                   (1 if x["p_h1"] > x["p_open"] else -1) * (x["p_close"] - x["p_open"]) for x in dis) / len(dis), 3) if dis else None)))
    res["A1_pass"] = res["A1_h1_minus_dk"]["ci"][1] < 0
    res["A2_pass"] = res["open_close"]["A2_b_h1"]["ci"][0] > 0
    Path(a.out).write_text(json.dumps(res, indent=1, default=str) + "\n")
    if a.rows_out:
        Path(a.rows_out).write_text(json.dumps(scored) + "\n")
    print(json.dumps({k: res[k] for k in ("census", "n", "events", "brier", "logloss", "A1_h1_minus_dk", "mean", "open_close")}, indent=1, default=str))


def _group(rows, k):
    g = collections.defaultdict(list)
    for r in rows:
        g[r[k]].append(r)
    return g


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cohort"); c.add_argument("--propline", nargs="+", required=True); c.add_argument("--out", required=True)
    s = sub.add_parser("score"); s.add_argument("--propline", nargs="+", required=True)
    for k in ("--cohort", "--statcast-dir", "--out"):
        s.add_argument(k, required=True)
    s.add_argument("--rows-out")
    a = ap.parse_args(argv)
    if a.cmd == "cohort":
        close_rows, open_rows, census = build_cohort(a.propline)
        Path(a.out).write_text(json.dumps(dict(census=dict(census), close=close_rows, open=open_rows)) + "\n")
        print(json.dumps(dict(census=dict(census), close_events=len({r["event_id"] for r in close_rows}),
                              open_events=len({r["event_id"] for r in open_rows}),
                              lines=dict(collections.Counter(r["line"] for r in close_rows))), indent=1))
    else:
        score(a)


if __name__ == "__main__":
    main()
