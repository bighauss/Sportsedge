"""N3: NFL player-prop families that frozen N2 does not price (PREREG_n3_props.md). PAPER / 0u / SHADOW.

Families (DraftKings label -> stat):
  Passing TDs -> passing_tds, Pass Attempts -> attempts, Completions -> completions   (QBs)
  Rush + Rec Yards -> rush_rec_yards = rushing_yards + receiving_yards               (non-QB)
  Anytime TD -> anytime_td = rushing_tds + receiving_tds; Yes = Y >= 1 (line 0.5)    (all positions)
Projection: the P1R projection (frozen props_model History, HL 8, K 1, >= 3 prior games, QB history
offense_pct >= 0.5), applied to these stats. No injury (N1) or depth (m2) multiplier: those were fitted
only for N2's four stats. Pricing: the frozen empirical-ratio pricer with per-stat forecast bins
N3_EDGES, fixed from TRAIN (2018-22) forecast quantiles (edge_rule). Market: DK two-sided price, power de-vig
(frozen sportsedge_v5). Frozen N2, P1, the pricer and v5 are read only; nothing frozen is edited.

  fit      --stats-dir D --p1 props_model.py --pricer pricer.py --out FIT.json   (TRAIN fit + 2023-24 holdout)
  forward  --stats-dir D --p1 P --pricer Q --games games.csv --players players.csv
           --capture CSV --receipt RECEIPT.json --out-local LOCAL.json --out-public PUBLIC.json
"""
import argparse, collections, csv, datetime as dt, hashlib, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p1_reconstructed as R  # noqa: E402
import n2_enroll as E  # noqa: E402

N3_MARKET = {"Passing TDs": "passing_tds", "Pass Attempts": "attempts", "Completions": "completions",
             "Rush + Rec Yards": "rush_rec_yards", "Anytime TD": "anytime_td"}
QB_ONLY = {"passing_tds", "attempts", "completions"}
NON_QB = {"rush_rec_yards"}
RAW_EXTRA = ("rushing_tds", "receiving_tds")
DERIVED = ("rush_rec_yards", "anytime_td")
# Fixed in PREREG_n3_props.md from TRAIN 2018-22 forecasts by edge_rule (quantiles rounded to 3 dp).
N3_EDGES = {
    "passing_tds": (0.0, 1.16, 1.394, 1.634, 1.938, 1e9),
    "attempts": (0.0, 30.129, 32.672, 34.365, 36.611, 1e9),
    "completions": (0.0, 19.025, 21.076, 22.484, 24.063, 1e9),
    "rush_rec_yards": (0.0, 9.95, 15.361, 20.439, 26.049, 32.322, 39.693, 48.0, 59.082, 73.613, 1e9),
    "anytime_td": (0.0, 0.028, 0.057, 0.098, 0.143, 0.19, 0.243, 0.307, 0.394, 0.543, 1e9),
}
HOLDOUT = (2023, 2024)


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


SKILL = ("QB", "RB", "WR", "TE", "FB")     # = n1_injury.OFFENSE_POS


def eligible(stat, pos):
    if pos not in SKILL:
        return False
    qb = pos == "QB"
    return qb if stat in QB_ONLY else (not qb) if stat in NON_QB else True


def setup(a):
    P = R.load_mod(a.p1, "p1_n3"); Q = R.load_mod(a.pricer, "pricer_n3"); P.HL, P.K = 8.0, 1.0
    P.STATS = list(P.STATS) + list(RAW_EXTRA)          # instance-local: the frozen file is not touched
    rows = R.load_stats(a.stats_dir, P.STATS)
    for g in rows:
        g["rush_rec_yards"] = g["rushing_yards"] + g["receiving_yards"]
        g["anytime_td"] = g["rushing_tds"] + g["receiving_tds"]
    P.STATS = P.STATS + list(DERIVED)
    return P, Q, rows, P.History(rows)


def pairs_by_season(P, H, rows, seasons):
    out, pm = collections.defaultdict(list), {}
    for g in rows:
        if g["season"] not in seasons:
            continue
        wk = P.key(g); qb = g["position"] == "QB"
        if wk not in pm:
            pm[wk] = H.pos_means(wk)
        p = H.project(g["player_id"], g["position"], wk, pm[wk], min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        for s in N3_MARKET.values():
            if eligible(s, g["position"]):
                out[s].append((p[s], g[s], g["season"], g["week"], g["team"]))
    return out


def quantile_edges(fs, k):
    fs = sorted(f for f in fs if f > 0)
    return tuple([0.0] + [round(fs[int(j * len(fs) / k)], 3) for j in range(1, k)] + [1e9])


def edge_rule(stat, fs):
    """Fixed rule: QB stats (about 2.7k TRAIN rows) quintiles; non-QB stats (about 25k rows) deciles."""
    return quantile_edges(fs, 5 if stat in QB_ONLY else 10)


def make_table(Q, train, edges):
    t = None
    for s, e in edges.items():
        one = Q.fit_table({s: [(f, y) for f, y, *_ in train[s]]}, edges=e, train_seasons=list(R.TRAIN))
        if len(one["stats"][s]) != len(e) - 1:
            raise SystemExit(f"PREREG_STOP: a {s} bin has < {Q.MIN_BIN} training rows")
        if t is None:
            t = one
        else:
            t["edges_by_stat"][s] = one["edges_by_stat"][s]; t["stats"][s] = one["stats"][s]
    return t


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def fit(a):
    P, Q, rows, H = setup(a)
    train = pairs_by_season(P, H, rows, set(R.TRAIN))
    edges = N3_EDGES or {s: edge_rule(s, [f for f, *_ in train[s]]) for s in N3_MARKET.values()}
    t = make_table(Q, train, edges)
    hold = pairs_by_season(P, H, rows, set(HOLDOUT))
    rep = {}
    for s, v in hold.items():
        n = 0; br = brb = lls = llb = 0.0; mp = hit = 0.0; base = None
        tr = [y for _, y, *_ in train[s]]
        for f, y, *_ in v:
            if not f > 0:
                continue
            line = 0.5 if s == "anytime_td" else math.floor(f) + 0.5
            p = Q.price(t, s, f, line)["p_over"]
            if p is None:
                continue
            base = sum(1 for x in tr if x > line) / len(tr) if s == "anytime_td" else 0.5
            o = float(y > line); n += 1
            br += (p - o) ** 2; brb += (base - o) ** 2; lls += ll(p, o); llb += ll(base, o); mp += p; hit += o
        rep[s] = dict(n=n, line_rule="0.5" if s == "anytime_td" else "floor(f)+0.5", brier=round(br / n, 5),
                      brier_ref=round(brb / n, 5), logloss=round(lls / n, 5), logloss_ref=round(llb / n, 5),
                      mean_p=round(mp / n, 4), hit=round(hit / n, 4),
                      ref="TRAIN base rate" if s == "anytime_td" else "0.5")
    out = dict(status="RESEARCH_ONLY_PAPER_0U", edges={s: list(e) for s, e in edges.items()},
               table_sha256=Q.table_sha256(t), train_n={s: len(v) for s, v in train.items()}, holdout=rep)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def one_sided_td(r):
    """Anytime TD with a valid Yes price and no No price (DK posts long shots one-sided)."""
    return (r.get("market") == "Anytime TD" and E.odds_ok(r.get("over_price"))
            and not (r.get("under_price") or "").strip())


def gate(rows, receipt, ko, now):
    """Frozen N2 gate, with its market check replaced by the N3 market list (N2 code not modified).
    Anytime TD has no line field on DK: it is gated as line 0.5 (Yes = at least one TD). A Yes-only
    Anytime TD row is allowed through as ONE_SIDED (excluded from the primary test)."""
    prepped = [dict(r, line="0.5") if r.get("market") == "Anytime TD" else r for r in rows]
    out = []
    for r, cu, kick, gid, why in E.gate_rows(prepped, receipt, ko, now):
        why = [w for w in why if w != "MARKET_NOT_IN_N2"
               and not (w == "INVALID_OR_ONE_SIDED_ODDS" and one_sided_td(r))]
        if r["market"] not in N3_MARKET:
            why.append("MARKET_NOT_IN_N3")
        out.append((r, cu, kick, gid, why))
    return out


def forward(a, clock=lambda: dt.datetime.now(dt.timezone.utc)):
    """clock is injectable for mechanics tests only; the CLI always uses the real UTC clock."""
    from sportsedge_v5 import devig_power, implied  # frozen, read-only
    if N3_EDGES is None:
        raise SystemExit("NOT_FROZEN: N3_EDGES unset")
    receipt = json.loads(Path(a.receipt).read_text())
    if sha256(a.capture) != receipt.get("capture_file_sha256"):
        raise SystemExit("CAPTURE_SHA256_MISMATCH")
    if receipt.get("book") != "DraftKings" or receipt.get("source") != "dk_rendered_page":
        raise SystemExit("RECEIPT_NOT_DK_RENDERED")
    P, Q, rows, H = setup(a)
    t = make_table(Q, pairs_by_season(P, H, rows, set(R.TRAIN)), N3_EDGES)
    cap = [r for r in csv.DictReader(open(a.capture, encoding="utf-8-sig")) if (r.get("player") or "").strip()
           and r.get("market") in N3_MARKET]
    season = int(receipt["capture_date"][:4]) - (int(receipt["capture_date"][5:7]) < 3)
    ko = E.kickoffs(a.games, season)
    names = collections.defaultdict(list)
    for r in csv.DictReader(open(a.players)):
        names[(r["display_name"].lower(), r["latest_team"])].append(r["gsis_id"])
    sched_week = {gid: int(r["week"]) for r in csv.DictReader(open(a.games)) for gid in [r["game_id"]]
                  if int(r["season"]) == season}
    pm, recs, cen = {}, [], collections.Counter()
    for r, cu, kick, gid, why in gate(cap, receipt, ko, clock()):
        stat = N3_MARKET.get(r["market"]); p = None; line = 0.5 if stat == "anytime_td" else E.num_line(r.get("line"))
        if not why:
            team = R.team_abbr(r["team"]) if (r.get("team") or "").strip() else None
            ids = names.get((r["player"].strip().lower(), team), []) if team else []
            hist = H.by.get(ids[0], []) if len(ids) == 1 else []
            if len(ids) != 1:
                why.append("PLAYER_ID_NOT_UNIQUE")
            elif not hist:
                why.append("NO_HISTORY")
            elif not eligible(stat, hist[-1]["position"]):
                why.append("POSITION_MARKET_MISMATCH")
            elif line is None:
                why.append("NO_LINE")
            else:
                before = season * 100 + sched_week[gid]
                if before not in pm:
                    pm[before] = H.pos_means(before)
                pj = H.project(ids[0], hist[-1]["position"], before, pm[before],
                               min_pct=0.5 if hist[-1]["position"] == "QB" else 0.0)
                if pj["n_games"] < 3:
                    why.append("FEWER_THAN_3_PRIOR_GAMES")
                else:
                    pr = Q.price(t, stat, pj[stat], line)
                    if pr["p_over"] is None:
                        why.append("N3_DID_NOT_PRICE:" + str(pr["flag"]))
                    else:
                        p = dict(gsis_id=ids[0], week=sched_week[gid], forecast=round(pj[stat], 4),
                                 p_n3=pr["p_over"], p_push=pr["p_push"], bin_flag=pr["flag"])
        rec = dict(game=r["game"], game_id=gid, player=r["player"], team=r.get("team"), market=r["market"], line=line,
                   over_price=r.get("over_price"), under_price=r.get("under_price"),
                   capture_utc=cu.isoformat() if cu else None, kickoff_utc=kick.isoformat() if kick else None,
                   source_authentication="UNVERIFIED_DECLARED_DK_RENDERED", reasons=why)
        if p and one_sided_td(r):
            p.update(one_sided=True, p_market=None, p_market_raw_with_vig=implied(float(r["over_price"])))
        elif p:
            try:
                p["p_market"] = devig_power(implied(float(r["over_price"])), implied(float(r["under_price"])))[0]
                p["one_sided"] = False
            except (TypeError, ValueError):
                why.append("NO_PRICE_NOT_TWO_SIDED"); p = None
        if p:
            rec.update(p)
        recs.append(rec)
    pred = clock()
    for rec in recs:
        if (rec["kickoff_utc"] and not pred < E.aware(rec["kickoff_utc"])
                and "PREDICTION_NOT_BEFORE_KICKOFF" not in rec["reasons"]):
            rec["reasons"].append("PREDICTION_NOT_BEFORE_KICKOFF")
        rec["status"] = "PRICED_SHADOW" if not rec["reasons"] else "NOT_PRICED"
        cen[rec["status"]] += 1
        for w in rec["reasons"]:
            cen[w.split(":")[0]] += 1
    local = dict(status="PAPER_0U_SHADOW_NOT_ADOPTED", challenger="N3", prediction_utc=pred.isoformat(), receipt=receipt,
                 capture_sha256=sha256(a.capture), code_sha256=sha256(__file__), table_sha256=Q.table_sha256(t),
                 census=dict(cen), rows=recs)
    Path(a.out_local).write_text(json.dumps(local, indent=1) + "\n")
    pub = dict(local, local_record_sha256=sha256(a.out_local),
               rows=[{k: v for k, v in x.items() if k not in ("over_price", "under_price", "p_market",
                                                              "p_market_raw_with_vig")} for x in recs])
    Path(a.out_public).write_text(json.dumps(pub, indent=1) + "\n")
    print(json.dumps(dict(census=dict(cen)), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit")
    for k in ("--stats-dir", "--p1", "--pricer", "--out"):
        f.add_argument(k, required=True)
    w = sub.add_parser("forward")
    for k in ("--stats-dir", "--p1", "--pricer", "--games", "--players", "--capture", "--receipt", "--out-local",
              "--out-public"):
        w.add_argument(k, required=True)
    a = ap.parse_args(argv)
    fit(a) if a.cmd == "fit" else forward(a)


if __name__ == "__main__":
    main()
