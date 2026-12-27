"""FIX 4 v3 anytime-TD share model (spec: #687 comments 8121209736, 8121402705; pins: 8121737626). PAPER / 0u.

Usage: python td_share.py DATA_DIR games.csv FIRST_SEASON LAST_SEASON OUT_DIR
DATA_DIR holds nflverse play_by_play_YYYY.csv.gz, roster_weekly_YYYY.csv, snap_counts_YYYY.csv from 2018.
No market price is read.
"""
import hashlib, json, math, pathlib, sys
from collections import defaultdict
import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models/nfl/game_model_r2"))
import nfl_game_model as G

TD_PER_POINT, A, A_W, W_OPP, WINDOW = 0.114, 10.0, 2.0, 0.50, 8
GROUPS = ("QB", "RB", "WR", "TE")
POS = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE"}
TEAM = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA"}
R2 = {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
PBP = ["game_id", "season", "season_type", "week", "game_date", "home_team", "away_team", "posteam", "defteam", "yardline_100",
       "rush_attempt", "pass_attempt", "qb_kneel", "two_point_attempt", "rusher_player_id", "receiver_player_id", "play_type",
       "touchdown", "td_team", "td_player_id", "rush_touchdown", "pass_touchdown"]


def load_data(d, seasons):
    d = pathlib.Path(d)
    team = lambda s: s.replace(TEAM)
    pbp = pd.concat([pd.read_csv(d / f"play_by_play_{y}.csv.gz", usecols=PBP, low_memory=False) for y in seasons])
    ros = pd.concat([pd.read_csv(d / f"roster_weekly_{y}.csv", low_memory=False,
                                 usecols=["season", "team", "position", "status", "gsis_id", "pfr_id", "week"]) for y in seasons])
    snp = pd.concat([pd.read_csv(d / f"snap_counts_{y}.csv") for y in seasons])
    for c in ("home_team", "away_team", "posteam", "defteam", "td_team"):
        pbp[c] = team(pbp[c])
    ros["team"], snp["team"] = team(ros["team"]), team(snp["team"])
    return pbp, ros, snp


def build_tables(pbp, ros, snp):
    """Per-game facts. Every table is keyed by game_id; time order comes from the game list."""
    games = (pbp.drop_duplicates("game_id")[["game_id", "season", "season_type", "week", "game_date", "home_team", "away_team"]]
             .sort_values(["game_date", "game_id"]))
    p = pbp[pbp.two_point_attempt != 1]
    rz = p[p.yardline_100 <= 20]
    opp = {"rush": rz[(rz.rush_attempt == 1) & (rz.qb_kneel != 1) & rz.rusher_player_id.notna()][["game_id", "posteam", "rusher_player_id"]],
           "pass": rz[(rz.pass_attempt == 1) & rz.receiver_player_id.notna()][["game_id", "posteam", "receiver_player_id"]]}
    td = p[(p.touchdown == 1) & p.td_player_id.notna()]
    off = td[td.td_team == td.posteam]
    tds = {"rush": off[off.rush_touchdown == 1][["game_id", "td_team", "td_player_id"]],
           "pass": off[off.pass_touchdown == 1][["game_id", "td_team", "td_player_id"]]}
    count = lambda f: {k: {(g, t): dict(zip(x.pid, x.n)) for (g, t), x in
                           v.set_axis(["g", "t", "pid"], axis=1).value_counts().rename("n").reset_index().groupby(["g", "t"])}
                       for k, v in f.items()}
    returns = td[(td.td_team != td.posteam) | td.play_type.isin(["punt", "kickoff", "field_goal"])]
    ros = ros[ros.gsis_id.notna()].copy()
    ros["grp"] = ros.position.map(POS)
    pid = ros.dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id").gsis_id.to_dict()
    snp = snp.assign(pid=snp.pfr_player_id.map(pid), tot=snp.offense_snaps + snp.defense_snaps + snp.st_snaps)
    skill = snp[snp.position.isin(POS)]
    return dict(games=games, opp=count(opp), tds=count(tds),
                scorers={g: set(x) for g, x in td.groupby("game_id").td_player_id},
                dst={k for k in zip(returns.game_id, returns.td_team)},
                snapped={k: set(x) for k, x in skill[skill.tot > 0].dropna(subset=["pid"]).groupby(["game_id", "team"]).pid},
                offense={k: set(x) for k, x in skill[skill.offense_snaps > 0].dropna(subset=["pid"]).groupby(["game_id", "team"]).pid},
                snap_join_fail=skill.assign(bad=skill.pid.isna()).groupby("season").bad.mean().to_dict(),
                active={k: dict(zip(x.gsis_id, x.grp)) for k, x in
                        ros[(ros.status == "ACT") & ros.grp.notna()].groupby(["season", "week", "team"])},
                grp=ros.dropna(subset=["grp"]).drop_duplicates(["season", "gsis_id"], keep="last")
                    .set_index(["season", "gsis_id"]).grp.to_dict())


def two_stage(counts, universe, prior):
    """Team shares summing to 1: group stage (prior mass A once per group), then within group (A_W per player)."""
    by = defaultdict(list)
    for p, g in universe.items():
        by[g].append(p)
    n = {g: sum(counts.get(p, 0) for p in by[g]) for g in by}
    tot = sum(n.values())
    raw = {g: (n[g] + A * prior[g]) / (tot + A) for g in by}
    z = sum(raw.values())
    return {p: raw[g] / z * (counts.get(p, 0) + A_W) / (n[g] + A_W * len(by[g])) for g in by for p in by[g]}


def add(dst, src):
    for k, v in src.items():
        dst[k] += v
    return dst


def predict(T, r2, first, last):
    g_all = list(T["games"].itertuples(index=False))
    hist = defaultdict(list)                                   # team -> its earlier (game_id, season)
    by_season = defaultdict(list)
    for g in g_all:
        by_season[g.season].append(g)
    grp = lambda s, p: T["grp"].get((s, p))

    def group_share(kind, table, seasons):
        c = defaultdict(float)
        for s in seasons:
            for g in by_season[s]:
                for t in (g.home_team, g.away_team):
                    for p, n in T[table][kind].get((g.game_id, t), {}).items():
                        if grp(s, p):
                            c[grp(s, p)] += n
        z = sum(c.values())
        return {k: c[k] / z for k in GROUPS}

    base, priors = {}, {}
    for s in range(first, last + 1):
        played, scored, tg, td_dst = defaultdict(int), defaultdict(int), 0, 0
        for y in range(2018, s):
            for g in by_season[y]:
                for t in (g.home_team, g.away_team):
                    tg += 1; td_dst += (g.game_id, t) in T["dst"]
                    for p in T["offense"].get((g.game_id, t), ()):
                        if grp(y, p):
                            played[grp(y, p)] += 1
                            scored[grp(y, p)] += p in T["scorers"].get(g.game_id, ())
        base[s] = {**{k: scored[k] / played[k] for k in GROUPS}, "DST": td_dst / tg}
        priors[s] = {k: {"opp": group_share(k, "opp", [s - 1]), "tds": group_share(k, "tds", [s - 2, s - 1])} for k in ("rush", "pass")}

    rows, no_r2 = [], 0
    for g in g_all:
        teams = (g.home_team, g.away_team)
        if first <= g.season <= last and g.season_type == "REG":
            s = g.season
            pts = r2.get(g.game_id)
            if pts is None:
                no_r2 += 1
            else:
                lg = {k: 0 for k in ("rush", "pass")}; lg_dst = lg_n = 0
                for y in range(s - 3, s):
                    for h in by_season[y]:
                        for t in (h.home_team, h.away_team):
                            lg_n += 1; lg_dst += (h.game_id, t) in T["dst"]
                            for k in lg:
                                lg[k] += sum(T["tds"][k].get((h.game_id, t), {}).values())
                for t in teams:
                    past = hist[t]
                    recent = [x for x, _ in past[-WINDOW:]]
                    seen = set().union(*(T["snapped"].get((x, t), set()) for x in recent)) if recent else set()
                    uni = {p: k for p, k in T["active"].get((s, g.week, t), {}).items() if p in seen}
                    span = [x for x, y in past if y >= s - 3]
                    mine = {k: sum(sum(T["tds"][k].get((x, t), {}).values()) for x in span) for k in lg}
                    lam = pts[t] * TD_PER_POINT
                    shares = {}
                    for k in lg:
                        mix = (mine[k] + A * lg[k] / sum(lg.values())) / (sum(mine.values()) + A)
                        o, h = defaultdict(float), defaultdict(float)
                        for x in recent:
                            add(o, T["opp"][k].get((x, t), {}))
                        for x, y in past:
                            if y in (s - 2, s - 1):
                                add(h, T["tds"][k].get((x, t), {}))
                        S, H = two_stage(o, uni, priors[s][k]["opp"]), two_stage(h, uni, priors[s][k]["tds"])
                        shares[k] = (lam * mix, S, H)
                    for p, k in uni.items():
                        mu = {w: sum(l * (w * S[p] + (1 - w) * H[p]) for l, S, H in shares.values()) for w in (W_OPP, 0.25, 0.75)}
                        rows.append(dict(game_id=g.game_id, season=s, team=t, player_id=p, grp=k, mu=mu[W_OPP], p=1 - math.exp(-mu[W_OPP]),
                                         p25=1 - math.exp(-mu[0.25]), p75=1 - math.exp(-mu[0.75]), base=base[s][k],
                                         y=int(p in T["scorers"].get(g.game_id, ()))))
                    rate = (sum((x, t) in T["dst"] for x in span) + A * lg_dst / lg_n) / (len(span) + A)
                    rows.append(dict(game_id=g.game_id, season=s, team=t, player_id="DST_" + t, grp="DST", mu=rate, p=1 - math.exp(-rate),
                                     p25=1 - math.exp(-rate), p75=1 - math.exp(-rate), base=base[s]["DST"], y=int((g.game_id, t) in T["dst"])))
        for t in teams:
            hist[t].append((g.game_id, g.season))
    df = pd.DataFrame(rows)
    df["own"] = own_rate(T, by_season, df, grp)
    return df, base, no_r2


def own_rate(T, by_season, df, grp):
    """Descriptive comparator: (games with a TD + 8 x baseline) / (games + 8), prior two seasons plus season to date."""
    log = defaultdict(list)
    order = {}
    for i, g in enumerate(T["games"].itertuples(index=False)):
        order[g.game_id] = i
        for t in (g.home_team, g.away_team):
            for p in T["offense"].get((g.game_id, t), ()):
                log[p].append((i, g.season, p in T["scorers"].get(g.game_id, ())))
            log["DST_" + t].append((i, g.season, (g.game_id, t) in T["dst"]))
    out = []
    for r in df.itertuples(index=False):
        x = [y for i, s, y in log[r.player_id] if i < order[r.game_id] and s >= r.season - 2]
        out.append((sum(x) + 8 * r.base) / (len(x) + 8))
    return out


def evaluate(df, n_boot=10000, seed=20261227):
    y = df.y.to_numpy(float)
    ll = lambda p: float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    res = {"rows": len(df), "games": int(df.game_id.nunique()), "scorers": int(y.sum()), "expected": round(float(df.p.sum()), 1)}
    for c in ("p", "base", "own", "p25", "p75"):
        q = df[c].clip(1e-6, 1 - 1e-6).to_numpy()
        res[c] = {"brier": round(float(np.mean((q - y) ** 2)), 6), "logloss": round(ll(q), 6)}
    rng = np.random.default_rng(seed)
    for c in ("base", "own"):
        d = pd.Series((df.p - y) ** 2 - (df[c] - y) ** 2).groupby(df.game_id.to_numpy()).agg(["sum", "size"]).to_numpy()
        idx = rng.integers(0, len(d), (n_boot, len(d)))
        m = d[idx, 0].sum(1) / d[idx, 1].sum(1)
        res[f"diff_vs_{c}"] = {"brier_diff": round(float(d[:, 0].sum() / d[:, 1].sum()), 6),
                               "ci95": [round(float(v), 6) for v in np.percentile(m, [2.5, 97.5])],
                               "p_two_sided": float(min(1, 2 * max(1 / n_boot, min((m >= 0).mean(), (m <= 0).mean()))))}
    res["calibration_slope"] = round(float(np.polyfit(df.p, y, 1)[0]), 4)
    res["by_season"] = {int(s): dict(expected=round(float(x.p.sum()), 1), actual=int(x.y.sum()),
                                     brier_diff=round(float(((x.p - x.y) ** 2 - (x.base - x.y) ** 2).mean()), 6)) for s, x in df.groupby("season")}
    res["by_group"] = {k: dict(n=len(x), expected=round(float(x.p.mean()), 4), actual=round(float(x.y.mean()), 4)) for k, x in df.groupby("grp")}
    df = df.assign(bin=pd.qcut(df.p, 10, labels=False, duplicates="drop"))
    res["deciles"] = [dict(n=len(x), p=round(float(x.p.mean()), 4), y=round(float(x.y.mean()), 4)) for _, x in df.groupby("bin")]
    return res


def r2_points(games_csv, first, last):
    games = [g for g in G.qb_change_flags(G.load(games_csv)) if g["season"] <= last]
    fix = lambda t: TEAM.get(t, t)
    return {g["game_id"]: {fix(g["home_team"]): p["home"], fix(g["away_team"]): p["away"]}
            for g, p in G.walk_forward(games, R2, first, last)}


def main(data, games_csv, first, last, out):
    first, last, out = int(first), int(last), pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=False)
    T = build_tables(*load_data(data, range(2018, last + 1)))
    df, base, no_r2 = predict(T, r2_points(games_csv, first, last), first, last)
    unlisted = sum(len(T["scorers"].get(g, set()) - set(x.player_id)) for g, x in df.groupby("game_id"))
    df.to_csv(out / "rows.csv", index=False)
    res = {"seasons": [first, last], "games_without_r2": no_r2, "scorers_outside_universe": unlisted,
           "snap_join_fail": {int(k): round(v, 5) for k, v in T["snap_join_fail"].items()},
           "baseline": {s: {k: round(v, 4) for k, v in b.items()} for s, b in base.items()},
           "rows_sha256": hashlib.sha256((out / "rows.csv").read_bytes()).hexdigest(), **evaluate(df)}
    (out / "result.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:]), indent=1))
