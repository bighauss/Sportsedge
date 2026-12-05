"""N2: NFL props = N1 (injury report) x depth-chart role, depth term trained on 2025 (PREREG_n2_forward.md).
PAPER / 0u / NON_COUNTED. Research only; frozen for a FORWARD-ONLY test (no exposed holdout is used as evidence).

N2 projection = P1R-B projection x m1 (N1, coefficients of results/n1_params_fit_2018_2024.json, terms with < 30
training rows off) x m2, m2 = max(0.2, 1 + c_S*S + c_3*R3 + c_N*NONE) per stat:
  S = own best OFFENSIVE depth rank 1, R3 = rank >= 3, NONE = not on the offensive depth chart (rank 2 = baseline),
  from the latest nflverse daily depth snapshot strictly before kickoff (training) / before capture (forward).
c fitted by OLS without intercept of (stat - proj*m1) on proj*m1*{S, R3, NONE}, 2025 regular season only.

  fit   --depth depth_charts_2025.csv --params-n1 N1.json (+ data args) --out N2.json
  price --params N2.json --params-n1 N1.json --capture CSV --capture-date YYYY-MM-DD --depth depth_charts_2026.csv
        (+ data args) --out PRICED.json
"""
import argparse, bisect, collections, csv, datetime as dt, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import n1_injury as N1  # noqa: E402
import p1_reconstructed as R  # noqa: E402
import p1r_b as RB  # noqa: E402

FIT_SEASON = 2025
MARKET = {"Receptions": "receptions", "Receiving Yards": "receiving_yards", "Rushing Yards": "rushing_yards",
          "Passing Yards": "passing_yards"}


class Depth:
    def __init__(self, depth_csv):
        d = N1.load_depth(depth_csv)
        self.snaps = sorted(d.t.unique())
        g = d.groupby(["t", "gsis_id"]).pos_rank.min()
        self.rank = collections.defaultdict(dict)
        for (t, pid), r in g.items():
            self.rank[t][pid] = int(r)

    def at(self, pid, t):
        i = bisect.bisect_left(self.snaps, t)
        return (None, False) if i == 0 else (self.rank[self.snaps[i - 1]].get(pid), True)


def m1(c1, f):
    c = {k: (0.0 if c1[n] < N1.MIN_TRAIN_N else c1[k]) for k, n in (("a_Q", "n_Q"), ("a_D", "n_D"), ("b_V", "n_V"))}
    return max(0.2, 1 + c["a_Q"] * f["Q"] + c["a_D"] * f["D"] + c["b_V"] * f["V"])


def role(rank):
    return dict(S=float(rank == 1), R3=float(rank is not None and rank >= 3), NONE=float(rank is None))


def m2(c2, r):
    return max(0.2, 1 + c2["c_S"] * r["S"] + c2["c_3"] * r["R3"] + c2["c_N"] * r["NONE"])


def fit(a):
    import numpy as np
    import pandas as pd
    P, Q, rows, H, U = N1.setup(a)
    c1 = json.loads(Path(a.params_n1).read_text())["coef"]
    inj, icen = N1.load_injuries(a.inj_dir, a.games, [FIT_SEASON])   # 2025: rule-based (no per-row timestamps)
    ko = N1.kickoffs(a.games); D = Depth(a.depth)
    X, Y, pm, cen = collections.defaultdict(list), collections.defaultdict(list), {}, collections.Counter()
    for g in rows:
        if g["season"] != FIT_SEASON or g["week"] > 18 or g["position"] not in N1.OFFENSE_POS:
            continue                                   # regular season, offensive skill positions only
        k = ko.get((g["season"], g["week"], g["team"]))
        if k is None:
            cen["NO_KICKOFF"] += 1; continue
        wk = P.key(g); qb = g["position"] == "QB"
        if wk not in pm:
            pm[wk] = H.pos_means(wk)
        p = H.project(g["player_id"], g["position"], wk, pm[wk], min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        rank, have = D.at(g["player_id"], pd.Timestamp(k))
        if not have:
            cen["NO_SNAPSHOT_BEFORE_KICKOFF"] += 1; continue
        r = role(rank); cen["ROLE_" + ("S" if r["S"] else "R3" if r["R3"] else "NONE" if r["NONE"] else "R2")] += 1
        for s in N1.STATS4:
            if (s in R.PASSING) != qb:
                continue
            pr = p[s] * m1(c1[s], N1.features(inj, U, g["season"], g["week"], g["team"], g["player_id"], s))
            X[s].append([pr * r["S"], pr * r["R3"], pr * r["NONE"]]); Y[s].append(g[s] - pr)
    coef = {}
    for s in N1.STATS4:
        x, y = np.array(X[s]), np.array(Y[s])
        b = np.linalg.lstsq(x, y, rcond=None)[0]
        coef[s] = dict(c_S=round(float(b[0]), 4), c_3=round(float(b[1]), 4), c_N=round(float(b[2]), 4), n=len(y),
                       n_S=int((x[:, 0] != 0).sum()), n_3=int((x[:, 1] != 0).sum()), n_N=int((x[:, 2] != 0).sum()))
        for t, n in (("c_S", "n_S"), ("c_3", "n_3"), ("c_N", "n_N")):
            if coef[s][n] < N1.MIN_TRAIN_N:
                coef[s][t] = 0.0
    out = dict(fit_season=FIT_SEASON, coef=coef, census=dict(cen), injury_census=dict(icen))
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def price(a):
    """Price two-sided DK capture rows (markets in MARKET) with P1R-B and N2; state strictly before capture time."""
    import pandas as pd
    from sportsedge_v5 import devig_power, implied  # frozen, read-only (path set by baseline import)
    P, Q, rows, H, U = N1.setup(a)
    pairs = R.train_pairs(P, H, rows)
    t_r = Q.fit_table(pairs, train_seasons=list(R.TRAIN)); t_b = RB.table_b(Q, pairs, t_r)
    c1 = json.loads(Path(a.params_n1).read_text())["coef"]; c2 = json.loads(Path(a.params).read_text())["coef"]
    season = int(a.capture_date[:4]) if int(a.capture_date[5:7]) >= 3 else int(a.capture_date[:4]) - 1
    inj, _ = N1.load_injuries(a.inj_dir, a.games, [season]); D = Depth(a.depth)
    sched = [r for r in csv.DictReader(open(a.games)) if int(r["season"]) == season and r["game_type"] == "REG"]
    names = collections.defaultdict(list)
    for r in csv.DictReader(open(a.players)):
        names[(r["display_name"].lower(), r["latest_team"])].append(r["gsis_id"])
    cd = dt.date.fromisoformat(a.capture_date); out, cen, pm = [], collections.Counter(), {}
    for r in csv.DictReader(open(a.capture, encoding="utf-8-sig")):
        if r["market"] not in MARKET or not r["player"].strip():
            continue
        rec = dict(game=r["game"], player=r["player"], market=r["market"], line=r["line"])
        try:
            p_dk = devig_power(implied(float(r["over_price"])), implied(float(r["under_price"])))[0]
        except ValueError:
            cen["NO_PRICE_NOT_TWO_SIDED"] += 1; continue
        aw, hm = (R.team_abbr(t) for t in r["game"].split(" @ "))
        g = [s for s in sched if s["away_team"] == aw and s["home_team"] == hm
             and 0 <= (dt.date.fromisoformat(s["gameday"]) - cd).days <= 4]
        if len(g) != 1:
            cen["NO_UNIQUE_SCHEDULED_GAME"] += 1; continue
        g = g[0]; week = int(g["week"])
        hh, mm = r["capture_time_ct"].split()[0].split(":"); pmh = r["capture_time_ct"].split()[1] == "PM"
        t_cap = dt.datetime(cd.year, cd.month, cd.day, int(hh) % 12 + 12 * pmh, int(mm), tzinfo=ZoneInfo("America/Chicago"))
        team = R.team_abbr(r["team"]) if r["team"].strip() else None
        ids = names.get((r["player"].strip().lower(), team), []) if team else []
        if len(ids) != 1:
            cen["PLAYER_ID_NOT_UNIQUE"] += 1; continue
        pid = ids[0]; stat = MARKET[r["market"]]; before = season * 100 + week
        hist = H.by.get(pid, [])
        if not hist:
            cen["NO_HISTORY"] += 1; continue
        pos = hist[-1]["position"]
        if (stat in R.PASSING) != (pos == "QB"):
            cen["POSITION_MARKET_MISMATCH"] += 1; continue
        if before not in pm:
            pm[before] = H.pos_means(before)
        p = H.project(pid, pos, before, pm[before], min_pct=0.5 if pos == "QB" else 0.0)
        if p["n_games"] < 3:
            cen["FEWER_THAN_3_PRIOR_GAMES"] += 1; continue
        line = float(r["line"])
        rank, have = D.at(pid, pd.Timestamp(t_cap.astimezone(dt.timezone.utc)))
        if not have:
            cen["NO_DEPTH_SNAPSHOT_BEFORE_CAPTURE"] += 1; continue
        has_report = any(k[0] == season and k[1] == week for k in inj)
        if not has_report:
            cen["NO_INJURY_REPORT_FOR_WEEK_M1_EQUALS_1"] += 1
        mult1 = m1(c1[stat], N1.features(inj, U, season, week, team, pid, stat)) if has_report else 1.0
        mult2 = m2(c2[stat], role(rank))
        out.append(dict(rec, gsis_id=pid, week=week, game_id=g["game_id"], capture_utc=t_cap.astimezone(dt.timezone.utc).isoformat(),
                        kickoff_after_capture=True, p_market=p_dk, p_b=Q.price(t_b, stat, p[stat], line)["p_over"],
                        p_n2=Q.price(t_b, stat, p[stat] * mult1 * mult2, line)["p_over"], depth_rank=rank,
                        injury_report=has_report))
        cen["PRICED"] += 1
    Path(a.out).write_text(json.dumps(dict(census=dict(cen), rows=out), indent=1) + "\n")
    print(json.dumps(dict(census=dict(cen), n=len(out)), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fit", "price"):
        s = sub.add_parser(name)
        for k in ("--stats-dir", "--games", "--inj-dir", "--p1", "--pricer", "--out", "--depth", "--params-n1"):
            s.add_argument(k, required=True)
        if name == "price":
            for k in ("--params", "--capture", "--capture-date", "--players"):
                s.add_argument(k, required=True)
    a = ap.parse_args(argv)
    fit(a) if a.cmd == "fit" else price(a)


if __name__ == "__main__":
    main()
