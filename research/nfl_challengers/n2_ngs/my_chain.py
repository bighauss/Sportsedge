#!/usr/bin/env python3
"""Rocky's independent re-implementation of the frozen N2 pricing chain, written from
the committed code's documented behaviour (props_model.py HL=8/K=1 EWMA projector;
empirical_ratio_pricer.py table + price; n1_injury.py features; n2_depth.py m1 x m2
with the committed parameter files). NO repo code is imported or executed — this file
exists so the chain can be validated against the frozen chain's own enrolled output
(200 rows, Dec 6) before it is trusted for the N2-NGS TRAIN fit. PAPER / 0u.
"""
import bisect, csv, json, math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
STATS9 = ["receiving_yards", "receptions", "rushing_yards", "passing_yards", "passing_tds",
          "targets", "carries", "attempts", "completions"]
MARKET = {"Receiving Yards": "receiving_yards", "Receptions": "receptions",
          "Rushing Yards": "rushing_yards", "Passing Yards": "passing_yards",
          "Passing TDs": "passing_tds", "Pass Attempts": "attempts", "Completions": "completions"}
PASSING = {"passing_yards", "passing_tds", "attempts", "completions"}
TRAIN_TABLE = range(2018, 2023)
HL, K = 8.0, 1.0
MIN_TRAIN_N = 30
FAMILY = {"receptions": "receptions", "receiving_yards": "receiving_yards",
          "rushing_yards": "rushing_yards", "passing_yards": "receiving_yards"}
STATS4 = tuple(FAMILY)
ABBR = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
LABEL = {"NY Jets": "NYJ", "NY Giants": "NYG", "LA Chargers": "LAC", "LA Rams": "LA"}


def team_abbr(label):
    return LABEL.get(label.strip(), ABBR.get(label.split()[0], label.split()[0]))


def key_of(season, week):
    return season * 100 + week


# ---------------------------------------------------------------- stats loading
def load_stats():
    """Replicates p1_reconstructed.load_stats over the nflverse weekly player-stats
    parquets (2018-2024 legacy player_stats release uses recent_team; 2025+ the
    stats_player release uses team). REG+POST only; QB pct proxy = attempts >= 15."""
    frames = []
    for y in range(2018, 2027):
        frames.append(pd.read_parquet(DATA / f"splayer_week_{y}.parquet"))
    df = pd.concat(frames, ignore_index=True)
    df = df[df["season_type"].isin(["REG", "POST"])]
    rows = []
    for r in df.itertuples(index=False):
        d = r._asdict()
        g = dict(player_id=d["player_id"], player_name=d.get("player_display_name") or d["player_name"],
                 team=d["team"], position=d["position"], season=int(d["season"]), week=int(d["week"]))
        for s in STATS9:
            v = d.get(s)
            g[s] = float(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else 0.0
        g["pct"] = 1.0 if (g["position"] != "QB" or g["attempts"] >= 15) else 0.0
        rows.append(g)
    rows.sort(key=lambda g: (g["season"], g["week"]))
    return rows


class History:
    def __init__(self, rows):
        self.by = defaultdict(list)
        for g in rows:
            self.by[g["player_id"]].append(g)
        self.rows = rows
        self._pm = {}

    def pos_means(self, before):
        if before in self._pm:
            return self._pm[before]
        acc = defaultdict(lambda: defaultdict(list))
        for g in self.rows:
            k = key_of(g["season"], g["week"])
            if k < before and k >= before - 200:
                for s in STATS9:
                    acc[g["position"]][s].append(g[s])
        pm = {p: {s: float(np.mean(v)) for s, v in d.items()} for p, d in acc.items()}
        self._pm[before] = pm
        return pm

    def project(self, pid, pos, before, pm, min_pct=0.0):
        games = [g for g in self.by.get(pid, [])
                 if key_of(g["season"], g["week"]) < before and g["pct"] >= min_pct][-16:]
        out = {}
        n_eff = 0.0
        if games:
            w = np.array([0.5 ** ((len(games) - 1 - i) / HL) for i in range(len(games))])
            n_eff = float(w.sum())
        for s in STATS9:
            prior = pm.get(pos, {}).get(s, 0.0)
            if games:
                v = np.array([g[s] for g in games])
                m = float((w * v).sum() / w.sum())
                out[s] = (n_eff * m + K * prior) / (n_eff + K)
            else:
                out[s] = prior
        out["n_games"] = len(games)
        return out


def train_pairs(H, rows):
    out = defaultdict(list)
    pm_cache = {}
    for g in rows:
        if g["season"] not in TRAIN_TABLE:
            continue
        wk = key_of(g["season"], g["week"])
        if wk not in pm_cache:
            pm_cache[wk] = H.pos_means(wk)
        pm = pm_cache[wk]
        qb = g["position"] == "QB"
        p = H.project(g["player_id"], g["position"], wk, pm, min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        for s in MARKET.values():
            if (s in PASSING) != qb:
                continue
            out[s].append((p[s], g[s]))
    return out


# ---------------------------------------------------------------- pricer (empirical ratio)
EDGES = (0, 10, 25, 50, 100, 200, 1e9)
EDGES_BY_STAT = {"receptions": (0, 2.5, 3.5, 4.5, 6, 1e9)}
REC_EDGES_B = (0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.5, 4.5, 6, 1e9)
MIN_BIN, N_Q = 200, 201


def _bin_index(f, edges):
    for i, (lo, hi) in enumerate(zip(edges, edges[1:])):
        if lo <= f < hi:
            return i
    return None


def fit_table(train_by_stat, edges_override=None, only_stat=None):
    table = {"edges_by_stat": {}, "stats": {}}
    for stat, rows_ in sorted(train_by_stat.items()):
        if only_stat and stat != only_stat:
            continue
        se = tuple(edges_override) if edges_override is not None else EDGES_BY_STAT.get(stat, EDGES)
        table["edges_by_stat"][stat] = [e if e < 1e9 else "inf" for e in se]
        bins = defaultdict(list)
        for f, y in rows_:
            if f is None or y is None or not (f > 0) or not math.isfinite(y):
                continue
            i = _bin_index(f, se)
            if i is not None:
                bins[i].append(y / f)
        out = {}
        for i, v in sorted(bins.items()):
            if len(v) < MIN_BIN:
                continue
            r = sorted(v)
            q = [r[min(len(r) - 1, int(round(k * (len(r) - 1) / (N_Q - 1))))] for k in range(N_Q)]
            out[str(i)] = {"lo": se[i], "hi": se[i + 1] if se[i + 1] < 1e9 else "inf",
                           "n": len(r), "q": [round(x, 4) for x in q]}
        table["stats"][stat] = out
    return table


def table_b(base, pairs):
    rec = fit_table({"receptions": pairs["receptions"]}, edges_override=REC_EDGES_B, only_stat="receptions")
    stored = rec["stats"]["receptions"]
    if len(stored) != len(REC_EDGES_B) - 1:
        raise SystemExit(f"PREREG_STOP: receptions bin coverage {sorted(stored)}")
    t = json.loads(json.dumps(base))
    t["edges_by_stat"]["receptions"] = rec["edges_by_stat"]["receptions"]
    t["stats"]["receptions"] = stored
    return t


def _cdf_from_q(q, t):
    n = len(q)
    if t < q[0]:
        return 0.0
    if t >= q[-1]:
        return 1.0
    j = bisect.bisect_right(q, t)
    lo, hi = q[j - 1], q[j]
    frac = 0.0 if hi == lo else (t - lo) / (hi - lo)
    return (j - 1 + frac) / (n - 1)


def price(table, stat, f, line):
    if stat not in table["stats"] or not table["stats"][stat]:
        return {"p_over": None, "flag": "NO_TABLE"}
    if f is None or not (f > 0) or line is None or not math.isfinite(line):
        return {"p_over": None, "flag": "BAD_INPUT"}
    edges = [e if e != "inf" else 1e9 for e in table["edges_by_stat"][stat]]
    bins = table["stats"][stat]
    i = _bin_index(f, edges)
    flag = "OK"
    if i is None or str(i) not in bins:
        keys = sorted(int(k) for k in bins)
        i = min(keys, key=lambda k: (abs(k - (i if i is not None else len(edges))), k))
        flag = "EXTRAPOLATED_BIN"
    q = bins[str(i)]["q"]
    whole = float(line).is_integer()
    if whole:
        le = _cdf_from_q(q, (line + 0.5) / f)
        le_prev = _cdf_from_q(q, (line - 0.5) / f)
        p_under, p_push, p_over = le_prev, max(0.0, le - le_prev), 1.0 - le
    else:
        le = _cdf_from_q(q, line / f)
        p_under, p_push, p_over = le, 0.0, 1.0 - le
    s = p_over + p_push + p_under
    return {"p_over": p_over / s, "p_push": p_push / s, "p_under": p_under / s, "bin": i, "flag": flag}


# ---------------------------------------------------------------- injuries (m1)
def kickoffs(games_csv):
    out = {}
    for r in csv.DictReader(open(games_csv)):
        if r["game_type"] == "REG":
            k = None
            if r["gametime"]:
                k = datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(
                    tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
            for t in (r["home_team"], r["away_team"]):
                out[(int(r["season"]), int(r["week"]), t)] = k
    return out


TRAIN_INJ = range(2018, 2025)


def load_injuries(seasons, games_csv):
    gday = kickoffs(games_csv)
    out, census = defaultdict(dict), defaultdict(int)
    for y in seasons:
        df = pd.read_parquet(DATA / f"injuries_{y}.parquet")
        for r in df.itertuples(index=False):
            d = r._asdict()
            st = d.get("report_status") or ""
            gt = d.get("game_type") or d.get("season_type")
            if gt != "REG" or st not in ("Out", "Doubtful", "Questionable"):
                continue
            k = (y, int(d["week"]), d["team"])
            dm = d.get("date_modified") or ""
            if y in TRAIN_INJ:
                if not dm or k not in gday or gday[k] is None or \
                        datetime.fromisoformat(str(dm).replace("Z", "+00:00")).astimezone(timezone.utc) >= gday[k]:
                    census["TRAIN_ROW_NOT_TIMESTAMPED_BEFORE_KICKOFF"] += 1
                    continue
            out[k][d["gsis_id"]] = st
            census[f"{y}_{st}"] += 1
    return out, census


class Usage:
    LAST = 8

    def __init__(self, rows):
        self.p = defaultdict(list)
        self.t = defaultdict(lambda: defaultdict(float))
        for g in rows:
            if g["season"] < 2018 or g.get("week", 0) > 22:
                continue
            k = key_of(g["season"], g["week"])
            self.p[g["player_id"]].append((k, g))
            for s in set(FAMILY.values()):
                self.t[g["team"]][(k, s)] += g[s]
        self.tk = {t: sorted({k for k, _ in d}) for t, d in self.t.items()}

    def pmean(self, pid, before, s):
        v = [g[s] for k, g in self.p.get(pid, []) if k < before][-self.LAST:]
        return sum(v) / len(v) if v else 0.0

    def tmean(self, team, before, s):
        ks = [k for k in self.tk.get(team, []) if k < before][-self.LAST:]
        return sum(self.t[team][(k, s)] for k in ks) / len(ks) if ks else 0.0


def inj_features(inj, U, season, week, team, pid, stat):
    rep = inj.get((season, week, team), {})
    before = key_of(season, week)
    fs = FAMILY[stat]
    T = U.tmean(team, before, fs)
    vac = sum(U.pmean(j, before, fs) for j, st in rep.items() if j != pid and st in ("Out", "Doubtful"))
    own = rep.get(pid)
    return dict(Q=float(own == "Questionable"), D=float(own == "Doubtful"),
                OUT=own == "Out", V=vac / T if T > 0 else 0.0)


def m1(c1, f):
    c = {k: (0.0 if c1[n] < MIN_TRAIN_N else c1[k]) for k, n in (("a_Q", "n_Q"), ("a_D", "n_D"), ("b_V", "n_V"))}
    return max(0.2, 1 + c["a_Q"] * f["Q"] + c["a_D"] * f["D"] + c["b_V"] * f["V"])


def role(rank):
    return dict(S=float(rank == 1), R3=float(rank is not None and rank >= 3), NONE=float(rank is None))


def m2(c2, r):
    return max(0.2, 1 + c2["c_S"] * r["S"] + c2["c_3"] * r["R3"] + c2["c_N"] * r["NONE"])


# ---------------------------------------------------------------- depth
OFFENSE_POS = ("QB", "RB", "WR", "TE", "FB")


class DepthNew:
    """2025+ format: dt snapshots, pos_grp '3WR 1TE', min pos_rank per (snapshot, player)."""

    def __init__(self, parquet):
        d = pd.read_parquet(parquet)
        d = d[(d["pos_grp"] == "3WR 1TE") & (d["pos_abb"].isin(OFFENSE_POS))].copy()
        d["t"] = pd.to_datetime(d["dt"], utc=True)
        self.snaps = sorted(d["t"].unique())
        g = d.groupby(["t", "gsis_id"])["pos_rank"].min()
        self.rank = defaultdict(dict)
        for (t, pid), r in g.items():
            self.rank[t][pid] = int(r)

    def at(self, pid, t):
        i = bisect.bisect_left(self.snaps, t)
        return (None, False) if i == 0 else (self.rank[self.snaps[i - 1]].get(pid), True)


class DepthOld:
    """2018-2024 format: weekly charts; rank = min depth_team over the player's
    Offense-formation skill rows in the latest chart week <= the game week.
    Documented reconstruction deviation (frozen chain used daily snapshots)."""

    def __init__(self, parquet):
        d = pd.read_parquet(parquet)
        d = d[(d["formation"] == "Offense") & (d["position"].isin(OFFENSE_POS))].copy()
        d["depth_team"] = pd.to_numeric(d["depth_team"], errors="coerce")
        d = d.dropna(subset=["depth_team"])
        self.weeks = sorted(d["week"].unique())
        g = d.groupby(["week", "gsis_id"])["depth_team"].min()
        self.rank = defaultdict(dict)
        for (w, pid), r in g.items():
            self.rank[w][pid] = int(r)

    def at_week(self, pid, week):
        cand = [w for w in self.weeks if w <= week]
        if not cand:
            return None, False
        return self.rank[cand[-1]].get(pid), True
