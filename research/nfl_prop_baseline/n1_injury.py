"""N1: NFL props with new pregame information — official injury-report status (PREREG_n1_injury.md).
PAPER / 0u / NON_COUNTED. Research only; P1R-B is unchanged and is the comparison model.

N1 projection = P1R-B projection x f, f = max(0.2, 1 + a_Q*Q + a_D*D + b*V), per stat:
  Q, D : the player's own final-report status Questionable / Doubtful;
  V    : vacated share = sum over same-team players ruled Out or Doubtful of their last-8-game mean of the stat
         (receiving yards for passing_yards) / the team's last-8-game mean team total of that stat.
Coefficients: OLS without intercept on (stat - proj) ~ proj*Q + proj*D + proj*V, TRAIN 2018-2024 only, using only
injury rows whose `date_modified` is on or before the game day (timestamped seasons). Priced with P1R-B's table.

  fit   --stats-dir D --games games.csv --inj-dir D --p1 props_model.py --pricer pricer.py --out PARAMS.json
  score --params PARAMS.json --cohort COHORT.json --holdout-rows ROWS.json --depth depth_charts_2026.csv (+ fit args)
"""
import argparse, collections, csv, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p1_reconstructed as R  # noqa: E402
import p1r_b as RB  # noqa: E402
import propline_holdout as PH  # noqa: E402

TRAIN_INJ = range(2018, 2025)        # seasons whose injury rows carry date_modified
FAMILY = {"receptions": "receptions", "receiving_yards": "receiving_yards", "rushing_yards": "rushing_yards",
          "passing_yards": "receiving_yards"}
LAST = 8
MIN_TRAIN_N = 30
STATS4 = tuple(FAMILY)


def _utc(s):
    import datetime as dt
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def kickoffs(games_csv):
    """(season, week, team) -> kickoff UTC (gameday + gametime, US-Eastern); None if gametime is missing."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    out = {}
    for r in csv.DictReader(open(games_csv)):
        if r["game_type"] == "REG":
            k = None
            if r["gametime"]:
                k = dt.datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(
                    tzinfo=ZoneInfo("America/New_York")).astimezone(dt.timezone.utc)
            for t in (r["home_team"], r["away_team"]):
                out[(int(r["season"]), int(r["week"]), t)] = k
    return out


OFFENSE_GRP, OFFENSE_POS = "3WR 1TE", ("QB", "RB", "WR", "TE", "FB")


def load_depth(depth_csv):
    """Offensive depth rows only (fix of #57 audit: a special-teams rank-1 is not an offensive starter)."""
    import pandas as pd
    d = pd.read_csv(depth_csv, usecols=["dt", "gsis_id", "pos_grp", "pos_abb", "pos_rank"])
    d = d[(d.pos_grp == OFFENSE_GRP) & d.pos_abb.isin(OFFENSE_POS)].copy()
    d["t"] = pd.to_datetime(d.dt, utc=True)
    return d


def rank_at(d, snaps, gsis, t):
    """best offensive pos_rank in the latest snapshot strictly before t, None if absent."""
    import bisect
    i = bisect.bisect_left(snaps, t)
    if i == 0:
        return None
    z = d[(d.t == snaps[i - 1]) & (d.gsis_id == gsis)]
    return int(z.pos_rank.min()) if len(z) else None


def load_injuries(inj_dir, games_csv, seasons):
    """(season, week, team) -> {gsis: status}; timestamped seasons keep rows modified strictly before kickoff
    (fix of #57 audit: the first version accepted same-calendar-day updates made after kickoff)."""
    gday = kickoffs(games_csv)
    out, census = collections.defaultdict(dict), collections.Counter()
    for y in seasons:
        for r in csv.DictReader(open(Path(inj_dir) / f"injuries_{y}.csv")):
            st = r.get("report_status") or ""
            if r.get("game_type", r.get("season_type")) != "REG" or st not in ("Out", "Doubtful", "Questionable"):
                continue
            k = (y, int(r["week"]), r["team"])
            dm = r.get("date_modified") or ""
            if y in TRAIN_INJ:
                if not dm or k not in gday or gday[k] is None or _utc(dm) >= gday[k]:
                    census["TRAIN_ROW_NOT_TIMESTAMPED_BEFORE_KICKOFF"] += 1; continue
            out[k][r["gsis_id"]] = st; census[f"{y}_{st}"] += 1
    return out, census


class Usage:
    """Last-8-game player means and team totals, prior weeks only."""
    def __init__(self, rows):
        self.p = collections.defaultdict(list); self.t = collections.defaultdict(lambda: collections.defaultdict(float))
        for g in rows:
            if g["season"] < 2018 or g.get("week", 0) > 22:
                continue
            k = g["season"] * 100 + g["week"]
            self.p[g["player_id"]].append((k, g))
            for s in set(FAMILY.values()):
                self.t[g["team"]][(k, s)] += g[s]
        self.tk = {t: sorted({k for k, _ in d}) for t, d in self.t.items()}

    def pmean(self, pid, before, s):
        v = [g[s] for k, g in self.p.get(pid, []) if k < before][-LAST:]
        return sum(v) / len(v) if v else 0.0

    def tmean(self, team, before, s):
        ks = [k for k in self.tk.get(team, []) if k < before][-LAST:]
        return sum(self.t[team][(k, s)] for k in ks) / len(ks) if ks else 0.0


def features(inj, U, season, week, team, pid, stat):
    rep = inj.get((season, week, team), {})
    before = season * 100 + week; fs = FAMILY[stat]
    T = U.tmean(team, before, fs)
    vac = sum(U.pmean(j, before, fs) for j, st in rep.items() if j != pid and st in ("Out", "Doubtful"))
    own = rep.get(pid)
    return dict(Q=float(own == "Questionable"), D=float(own == "Doubtful"), OUT=own == "Out", V=vac / T if T > 0 else 0.0)


def setup(a):
    P = R.load_mod(a.p1, "p1"); Q = R.load_mod(a.pricer, "pricer"); P.HL, P.K = 8.0, 1.0
    rows = R.load_stats(a.stats_dir, P.STATS)
    return P, Q, rows, P.History(rows), Usage(rows)


def fit(a):
    import numpy as np
    P, Q, rows, H, U = setup(a)
    inj, census = load_injuries(a.inj_dir, a.games, TRAIN_INJ)
    X, Y, pm = collections.defaultdict(list), collections.defaultdict(list), {}
    for g in rows:
        if g["season"] not in TRAIN_INJ or g["week"] > (17 if g["season"] <= 2020 else 18):
            continue                                   # regular season only (injury reports are REG)
        wk = P.key(g); qb = g["position"] == "QB"
        if wk not in pm:
            pm[wk] = H.pos_means(wk)
        p = H.project(g["player_id"], g["position"], wk, pm[wk], min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        for s in STATS4:
            if (s in R.PASSING) != qb:
                continue
            f = features(inj, U, g["season"], g["week"], g["team"], g["player_id"], s)
            X[s].append([p[s] * f["Q"], p[s] * f["D"], p[s] * f["V"]]); Y[s].append(g[s] - p[s])
    coef = {}
    for s in STATS4:
        x, y = np.array(X[s]), np.array(Y[s])
        b = np.linalg.lstsq(x, y, rcond=None)[0]
        coef[s] = dict(a_Q=round(float(b[0]), 4), a_D=round(float(b[1]), 4), b_V=round(float(b[2]), 4), n=len(y),
                       n_Q=int((x[:, 0] != 0).sum()), n_D=int((x[:, 1] != 0).sum()), n_V=int((x[:, 2] != 0).sum()))
    out = dict(train_seasons=list(TRAIN_INJ), coef=coef, injury_census=dict(census))
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def depth_rank(depth_csv, rows):
    """gsis -> best OFFENSIVE pos_rank in the latest snapshot strictly before each row's closing_at."""
    import pandas as pd
    d = load_depth(depth_csv); snaps = sorted(d.t.unique())
    return {x["key"]: rank_at(d, snaps, x["gsis_id"], pd.Timestamp(x["closing_at"])) for x in rows}


def score(a):
    P, Q, rows, H, U = setup(a)
    prm = json.loads(Path(a.params).read_text())["coef"]
    pairs = R.train_pairs(P, H, rows)
    t_r = Q.fit_table(pairs, train_seasons=list(R.TRAIN)); t_b = RB.table_b(Q, pairs, t_r)
    inj, icen = load_injuries(a.inj_dir, a.games, [2026])
    cohort = {x["key"]: x for x in json.loads(Path(a.cohort).read_text())["rows"]}
    hold = json.loads(Path(a.holdout_rows).read_text())
    census, out, pm = collections.Counter(), [], {}
    for h in hold:
        x = cohort[h["key"]]; hist = H.by.get(x["gsis_id"], [])
        pos = hist[-1]["position"]; before = 2026 * 100 + x["week"]
        team = [g for g in hist if g["season"] * 100 + g["week"] < before][-1]["team"]
        if before not in pm:
            pm[before] = H.pos_means(before)
        p = H.project(x["gsis_id"], pos, before, pm[before], min_pct=0.5 if pos == "QB" else 0.0)
        pb = Q.price(t_b, x["stat"], p[x["stat"]], x["line"])["p_over"]
        if abs(pb - h["p_b"]) > 1e-9:
            raise SystemExit(f"P1R_B_REPRODUCTION_MISMATCH {h['key']}")
        if team not in x["game_id"].split("_")[2:]:
            census["TEAM_NOT_IN_GAME_NO_INJURY_TERMS"] += 1; f = dict(Q=0.0, D=0.0, V=0.0, OUT=False)
        else:
            f = features(inj, U, 2026, x["week"], team, x["gsis_id"], x["stat"])
        if f["OUT"]:
            census["OWN_STATUS_OUT_BUT_PLAYED"] += 1
        c = dict(prm[x["stat"]])
        for t, n in (("a_Q", "n_Q"), ("a_D", "n_D"), ("b_V", "n_V")):
            if c[n] < MIN_TRAIN_N:
                c[t] = 0.0                              # preregistered: too few training rows, term off
        mult = max(0.2, 1 + c["a_Q"] * f["Q"] + c["a_D"] * f["D"] + c["b_V"] * f["V"])
        pn = Q.price(t_b, x["stat"], p[x["stat"]] * mult, x["line"])["p_over"]
        census["HAS_INJURY_INFO" if (f["Q"] or f["D"] or f["V"]) else "NO_INJURY_INFO"] += 1
        out.append(dict(h, p_n1=pn, mult=mult, V=f["V"], Q=f["Q"], D=f["D"], closing_at=x["closing_at"], gsis_id=x["gsis_id"]))
    PH.ALPHA = 0.05 / 2
    info = [r for r in out if r["mult"] != 1.0]
    dr = depth_rank(a.depth, out)
    byr = collections.defaultdict(list)
    for r in out:
        byr["missing" if dr[r["key"]] is None else ("1" if dr[r["key"]] == 1 else "2+")].append(r)
    mean = lambda v: round(sum(v) / len(v), 4) if v else None
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="PREREG_n1_injury.md", census=dict(census),
               injury_census_2026=dict(icen), n=len(out), events=len({r["event_id"] for r in out}), alpha_each=PH.ALPHA,
               brier={k: round(PH.brier(out, k), 5) for k in ("p_n1", "p_b", "p_market")},
               logloss={k: round(PH.logloss(out, k), 5) for k in ("p_n1", "p_b", "p_market")},
               N_A_n1_minus_p1rb=PH.boot(out, "p_n1", "p_b", alpha=PH.ALPHA),
               N_B_n1_minus_dk=PH.boot(out, "p_n1", "p_market", alpha=PH.ALPHA),
               injury_rows=dict(n=len(info), brier={k: round(PH.brier(info, k), 4) for k in ("p_n1", "p_b", "p_market")} if info else None,
                                mean_shift_n1_minus_p1rb=mean([r["p_n1"] - r["p_b"] for r in info]),
                                slope_dk_gap_on_n1_shift=_slope([r["p_n1"] - r["p_b"] for r in info], [r["p_market"] - r["p_b"] for r in info])),
               depth_descriptive={k: dict(n=len(v), mean_y_minus_p1rb=mean([r["y"] - r["p_b"] for r in v]),
                                          mean_dk_minus_p1rb=mean([r["p_market"] - r["p_b"] for r in v]))
                                  for k, v in sorted(byr.items())},
               inactives="NO_DATA: no timestamped inactive-list source; post-game participation would be hindsight")
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def _slope(x, y):
    if len(x) < 3:
        return None
    mx, my = sum(x) / len(x), sum(y) / len(y); sxx = sum((u - mx) ** 2 for u in x)
    return round(sum((u - mx) * (v - my) for u, v in zip(x, y)) / sxx, 4) if sxx else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fit", "score"):
        s = sub.add_parser(name)
        for k in ("--stats-dir", "--games", "--inj-dir", "--p1", "--pricer", "--out"):
            s.add_argument(k, required=True)
        if name == "score":
            for k in ("--params", "--cohort", "--holdout-rows", "--depth"):
                s.add_argument(k, required=True)
    a = ap.parse_args(argv)
    fit(a) if a.cmd == "fit" else score(a)


if __name__ == "__main__":
    main()
