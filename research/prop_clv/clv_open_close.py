"""Open-to-close test for NFL P1R-B and MLB K1 on PropLine DK prices (PREREGISTRATION.md). PAPER / 0u / NON_COUNTED.
No outcomes are read. Inputs are the local per-row outputs of the two holdouts and the PropLine files (not committed).

  python3 clv_open_close.py --nfl-rows ROWS.json --nfl-propline NFL.gz --mlb-rows ROWS.json --mlb-propline A.gz B.gz --out OUT.json
"""
import argparse, collections, csv, gzip, json, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied  # noqa: E402 (frozen, read-only)

OUTCOME_COLS = ("home_score", "away_score", "resolution", "actual_value", "resolved_at")
THRESH, ALPHA, SEED, REPS = 0.05, 0.05 / 2, 20261205, 2000


def quotes(paths, markets):
    """(event, player, market, closing_point, closing_at, side) -> row, DK O/U only, outcome columns dropped."""
    out = {}
    for p in paths:
        for r in csv.DictReader(gzip.open(p, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] in markets and r["outcome_name"] in ("Over", "Under"):
                r = {k: v for k, v in r.items() if k not in OUTCOME_COLS}
                out.setdefault((r["event_id"], r["player_id"], r["market"], r["closing_point"], r["closing_at"],
                                r["outcome_name"]), []).append(r)
    return out


def novig(po, pu):
    return devig_power(implied(po), implied(pu))[0]


def analyse(rows, q, key_of, pcol):
    census, out = collections.Counter(), []
    for x in rows:
        k = key_of(x)
        o, u = q.get(k + ("Over",), []), q.get(k + ("Under",), [])
        if len(o) != 1 or len(u) != 1:
            census["QUOTE_NOT_UNIQUE"] += 1; continue
        o, u = o[0], u[0]
        if not (o["opening_point"] and o["opening_point"] == u["opening_point"] == o["closing_point"]):
            census["LINE_MOVED_OR_NO_OPENING_POINT"] += 1; continue
        if not (o["opening_price"] and u["opening_price"]):
            census["NO_OPENING_PRICE"] += 1; continue
        if not (o["opening_at"] and o["opening_at"] == u["opening_at"] and o["opening_at"] < o["closing_at"]):
            census["OPENING_NOT_SYNCHRONIZED_BEFORE_CLOSE"] += 1; continue
        p_open = novig(o["opening_price"], u["opening_price"])
        p_close = novig(o["closing_price"], u["closing_price"])
        census["ELIGIBLE"] += 1
        out.append(dict(event_id=x["event_id"], d=x[pcol] - p_open, move=p_close - p_open))
    return out, census


def boot_mean(rows):
    by = collections.defaultdict(list)
    for x in rows:
        by[x["event_id"]].append(x["s"])
    keys = sorted(by)
    if len(keys) < 5:
        return dict(ci=None, blocks=len(keys), status="WITHHELD_FEWER_THAN_5_BLOCKS")
    rng = random.Random(SEED); st = []
    for _ in range(REPS):
        pool = [v for k in (rng.choice(keys) for _ in keys) for v in by[k]]
        st.append(sum(pool) / len(pool))
    st.sort()
    ci = [round(st[int(ALPHA / 2 * REPS)], 5), round(st[int((1 - ALPHA / 2) * REPS) - 1], 5)]
    return dict(ci=ci, blocks=len(keys), passes=ci[0] > 0,
                status="CONFIRMATORY" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_BLOCKS")


def summarize(rows, census):
    act = [dict(x, s=(1 if x["d"] > 0 else -1) * x["move"]) for x in rows if abs(x["d"]) >= THRESH]
    md = sum(x["d"] for x in rows) / len(rows); mm = sum(x["move"] for x in rows) / len(rows)
    sxx = sum((x["d"] - md) ** 2 for x in rows)
    return dict(census=dict(census), eligible=len(rows), acted=len(act), events=len({x["event_id"] for x in act}),
                mean_signed_move=round(sum(x["s"] for x in act) / len(act), 5) if act else None,
                share_positive=round(sum(x["s"] > 0 for x in act) / len(act), 3) if act else None,
                share_zero_move=round(sum(x["s"] == 0 for x in act) / len(act), 3) if act else None,
                test=boot_mean(act) if act else None,
                slope_move_on_d=round(sum((x["d"] - md) * (x["move"] - mm) for x in rows) / sxx, 4) if sxx else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--nfl-rows", required=True); ap.add_argument("--nfl-propline", required=True)
    ap.add_argument("--mlb-rows", required=True); ap.add_argument("--mlb-propline", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    nq = quotes([a.nfl_propline], {"player_receptions", "player_reception_yds", "player_rush_yds", "player_pass_yds"})
    nfl, nc = analyse(json.loads(Path(a.nfl_rows).read_text()), nq,
                      lambda x: tuple(x["key"].split("|")[:3]) + (x["key"].split("|")[3], x["key"].split("|", 4)[4]), "p_b")
    mq = quotes(a.mlb_propline, {"pitcher_strikeouts"})
    mlb, mc = analyse(json.loads(Path(a.mlb_rows).read_text()), mq,
                      lambda x: (x["key"].split("|")[0], x["key"].split("|")[1], "pitcher_strikeouts",
                                 x["key"].split("|")[2], x["key"].split("|", 3)[3]), "p_k1")
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED_NO_OUTCOMES", prereg="PREREGISTRATION.md",
               threshold=THRESH, alpha_each=ALPHA, CLV_N_nfl_p1r_b=summarize(nfl, nc), CLV_M_mlb_k1=summarize(mlb, mc))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------- strict point-in-time K1 (as of the opening)
def k1_pmfs_asof(pg, K, requests):
    """requests: {(cutoff_date, game_date, pitcher)}. Each is priced from games on dates <= cutoff_date only
    (cutoff = the day BEFORE the opening's US-Eastern date), with #652's K1 logic unchanged; the opponent is the
    team he actually faced on game_date. Returns {request: pmf}."""
    import datetime as dt
    starts = {(r.game_date, int(r.pitcher)): r.bat_team for r in pg[pg.is_start].itertuples(index=False)}
    lg = dict(k=0, pa=0, sbf=0, sn=0)
    pit_season = collections.defaultdict(lambda: [0, 0]); opp_season = collections.defaultdict(lambda: [0, 0])
    pit_starts = collections.defaultdict(list)
    pending = sorted(requests); out = {}

    def serve(before):
        nonlocal pending
        L = lg["k"] / lg["pa"]; Lbf = lg["sbf"] / lg["sn"]
        keep = []
        for req in pending:
            cut, day, pit = req
            if cut >= before:
                keep.append(req); continue
            season = day.year
            ck, cbf = pit_season[(season, pit)]; pk, pbf = pit_season[(season - 1, pit)]
            prate = K.pitcher_rate(ck, cbf, K.pitcher_prior(pk, pbf, L))
            ok, opa = opp_season[(season, starts[(day, pit)])]
            out[req] = K.k_pmf(K.expected_bf([b for (s, b, _) in pit_starts[pit]], Lbf), K.log5(prate, K.opp_rate(ok, opa, L), L))
        pending = keep

    for day, g in pg.groupby("game_date", sort=True):
        if lg["pa"]:
            serve(day)                       # state holds every date < day, i.e. <= any cutoff < day
        season = int(g.season.iloc[0])
        for r in g.itertuples(index=False):
            pit_season[(season, r.pitcher)][0] += r.k; pit_season[(season, r.pitcher)][1] += r.bf
            opp_season[(season, r.bat_team)][0] += r.k; opp_season[(season, r.bat_team)][1] += r.bf
            lg["k"] += r.k; lg["pa"] += r.bf
            if r.is_start:
                pit_starts[r.pitcher].append((season, int(r.bf), int(r.k))); lg["sbf"] += r.bf; lg["sn"] += 1
    serve(dt.date.max)
    return out
