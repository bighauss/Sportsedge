"""WL3 workload prop model (PREREG_WL3.md). Research only, PAPER / 0u. No price input.

Changes against WL2's open defects (research/nfl_props_wl2/DIAGNOSTIC.md):
1. Team volume: exponentially weighted, winsorized team-game totals shrunk toward the point-in-time
   league mean, times an optional opponent-allowed factor (WL2: plain mean of the last 8 games).
2. Carries: the team carry pool holds non-QB carries only. QB carries (kneels, scrambles and designed
   runs; box scores do not tell them apart) leave the RB pool, and QB rushing yards are a separate
   per-start model fitted on starting QBs, with its own additive distribution.
3. Shares: each player's share comes from the games he played (decayed over his own games), shrunk
   toward a role prior; the active shares are then rescaled partway toward a fitted coverage C with
   exponent gamma (gamma=0: no redistribution; gamma=1: full). The rest stays an unallocated residual,
   so players + residual = team totals.
4. Rates: shrinkage pseudo-counts fitted per rate (WL2: K=20 for all); ypc priors use non-QB carries.
5. Mean calibration: actual = a + b * raw per market (WL2: one multiplicative factor per market).
All parameters come from params.json, fitted by fit.py on nflverse 2023-2025 REG box scores only.
"""
import math
from collections import defaultdict
from math import fsum, isclose

from research.nfl_props_wl2 import model as M2  # read-only reuse of WL2's loader and distributions
from research.nfl_usage_props.opportunity_pool import GSIS, PoolError

load = M2.load
nb_cdf, nb_logpmf, ratio_cdf = M2.nb_cdf, M2.nb_logpmf, M2.ratio_cdf
COUNT, YARDS, PRIMARY, QB_MARKETS = M2.COUNT, M2.YARDS, M2.PRIMARY, M2.QB_MARKETS
TEAM_FIELDS = ("att", "rcar")           # pass attempts, non-QB carries
SHARE_FIELDS = {"tgt": ("tgt", "att"),  # player targets / team pass attempts
                "rcar": ("car", "rcar")}  # player carries / team non-QB carries
RATE = {"catch": ("rec", "tgt"), "ypt": ("recyd", "tgt"), "ypc": ("rushyd", "car"),
        "comp": ("comp", "att"), "ypa": ("passyd", "att"), "tdr": ("passtd", "att")}
QB_RUSH = "QB Rushing Yards"  # internal market key; scored as DK "Rushing Yards" for the starter
MIN_TEAM_GAMES = 4


class Data:
    """Point-in-time views of nflverse player-week rows. Every query takes a target (season, week) and
    reads weeks strictly before it."""

    def __init__(self, rows):
        self.by_team = defaultdict(lambda: defaultdict(list))
        self.by_pid = defaultdict(list)
        for r in rows:
            self.by_team[r["season"], r["team"]][r["week"]].append(r)
            self.by_pid[r["season"], r["pid"]].append(r)
        self.tg, self.allowed = {}, {}
        for (s, t), weeks in self.by_team.items():
            for w, g in weeks.items():
                qbs = [r for r in g if r["role"] == "QB" and r["att"] > 0]
                self.tg[s, t, w] = dict(att=fsum(r["att"] for r in g),
                                        rcar=fsum(r["car"] for r in g if r["role"] != "QB"),
                                        qb=max(qbs, key=lambda r: (r["att"], r["pid"]))["pid"] if qbs else None,
                                        opp=g[0].get("opp"), game=g[0]["game_id"])
        for (s, t, w), v in self.tg.items():
            if v["opp"]:
                self.allowed[s, v["opp"], w] = v
        self._lg = {}

    def team_weeks(self, team, target):
        return sorted(w for w in self.by_team[target[0], team] if w < target[1])

    def league(self, target):
        """League means over all team-games and rows strictly before the target week."""
        if target not in self._lg:
            s, wk = target
            tg = [v for (ss, _, w), v in self.tg.items() if ss == s and w < wk]
            vol = {k: fsum(v[k] for v in tg) / len(tg) for k in TEAM_FIELDS} if tg else None
            role = defaultdict(lambda: defaultdict(float))
            qb_start = []
            for (ss, t, w), v in self.tg.items():
                if ss != s or w >= wk:
                    continue
                for r in self.by_team[s, t][w]:
                    for f in ("rec", "tgt", "recyd", "rushyd", "car", "comp", "att", "passyd", "passtd"):
                        role[r["role"]][f] += r[f]
                    if r["pid"] == v["qb"]:
                        qb_start.append(r["rushyd"])
            qb = fsum(qb_start) / len(qb_start) if qb_start else None
            self._lg[target] = (vol, role, qb)
        return self._lg[target]


def _ew(vals, decay, m, prior, lo=-math.inf, hi=math.inf):
    """Shrunk exponentially weighted mean; vals are most recent first, clipped to [lo, hi]."""
    num = fsum(decay ** i * min(max(x, lo), hi) for i, x in enumerate(vals))
    den = fsum(decay ** i for i in range(len(vals)))
    return (num + m * prior) / (den + m)


def team_volume(D, team, target, params, opp=None):
    """Projected team pass attempts (= target pool) and non-QB carries, or None if < 4 prior games."""
    weeks = D.team_weeks(team, target)
    if len(weeks) < MIN_TEAM_GAMES:
        return None
    vol = D.league(target)[0]
    out = {}
    for k in TEAM_FIELDS:
        p = params["team"][k]
        L = vol[k] if vol else p["league_fallback"]
        own = _ew([D.tg[target[0], team, w][k] for w in reversed(weeks)], p["decay"], p["m"], L, p["lo"], p["hi"])
        f = 1.0
        if opp and p["beta"]:
            ow = sorted(w for w in range(1, target[1]) if (target[0], opp, w) in D.allowed)
            if ow:
                a = _ew([D.allowed[target[0], opp, w][k] for w in reversed(ow)], p["decay"], p["m"], L, p["lo"], p["hi"])
                f = max(0.5, 1 + p["beta"] * (a / L - 1))
        out[k] = own * f
    out["tgt"] = out["att"]
    return out


def share_history(D, team, target, k):
    """pid -> this player's shares of the team field in his games for this team, most recent first."""
    num, den = SHARE_FIELDS[k]
    hist = defaultdict(list)
    for w in sorted(D.team_weeks(team, target), reverse=True):
        tot = D.tg[target[0], team, w][den]
        if tot <= 0:
            continue
        for r in D.by_team[target[0], team][w]:
            hist[r["pid"]].append(r[num] / tot)
    return hist


def shares(raw_hist, roles, sp):
    """Shrunk shares, then rescaled partway toward coverage C; capped so the sum is at most 1."""
    raw = {p: _ew(raw_hist.get(p, []), sp["decay"], sp["m"], sp["prior"].get(role, 0.0))
           if raw_hist.get(p) or sp["m"] > 0 else 0.0 for p, role in roles.items()}
    S = fsum(raw.values())
    if S <= 0:
        return raw
    scale = (sp["C"] / S) ** sp["gamma"]
    if S * scale > 1:
        scale = 1 / S
    return {p: v * scale for p, v in raw.items()}


def rates(D, pid, target, role, K):
    """Season-to-date rates (all teams, weeks before target), shrunk toward the league role mean."""
    lg = D.league(target)[1]
    mine = [r for r in D.by_pid[target[0], pid] if r["week"] < target[1]]
    if mine:
        role = mine[-1]["role"]
    out = {}
    for name, (num, den) in RATE.items():
        L = lg[role][num] / max(lg[role][den], 1e-9)
        out[name] = (fsum(r[num] for r in mine) + K[name] * L) / (fsum(r[den] for r in mine) + K[name])
    return out


def qb_rush_raw(D, pid, target, qp):
    """Rushing yards per start: this QB's starts this season (decayed), shrunk to the league starter mean."""
    starts = sorted((r for r in D.by_pid[target[0], pid] if r["week"] < target[1]
                     and D.tg[target[0], r["team"], r["week"]]["qb"] == pid), key=lambda r: -r["week"])
    L = D.league(target)[2]
    return _ew([r["rushyd"] for r in starts], qp["decay"], qp["m"], qp["league_fallback"] if L is None else L)


def calibrate(params, market, raw):
    c = params["calibration"][market]
    if market == QB_RUSH:  # additive scale: kneels make a QB's mean rushing yards small or negative
        return c["a"] + c["b"] * raw
    if raw <= 0:
        return 0.0
    if raw < c["floor"]:  # proportional below the fitted range, continuous at the floor
        return raw * max(c["a"] + c["b"] * c["floor"], 0.0) / c["floor"]
    return max(c["a"] + c["b"] * raw, 0.0)


def project(D, team, target, starter, *, outs=(), params, opp=None, raw=False):
    """Point-in-time opportunity and stat means for the active roster proxy.

    starter: GSIS id of the designated starting QB. outs: known inactives. opp: opponent team
    (for the opponent factor; from the schedule). raw=True skips the mean calibration (fitting only).
    Returns ({pid: dict(role, name, opp, raw, means)}, residual) or raises PoolError.
    """
    tv = team_volume(D, team, target, params, opp=opp)
    if tv is None:
        raise PoolError("FEWER_THAN_4_TEAM_GAMES")
    if not starter or not GSIS.fullmatch(starter):
        raise PoolError("STARTER_UNVERIFIED")
    weeks = D.team_weeks(team, target)
    s = target[0]
    roles, names = {}, {}
    for w in weeks[-3:]:
        for r in D.by_team[s, team][w]:
            if GSIS.fullmatch(r["pid"]):
                roles[r["pid"]] = r["role"]
    for w in weeks:
        for r in D.by_team[s, team][w]:
            names[r["pid"]] = r["name"]
    for p in set(outs) - {starter}:
        roles.pop(p, None)
    roles = {p: r for p, r in roles.items() if r != "QB"}  # QBs other than the starter get nothing
    roles[starter] = "QB"
    skill = {p: r for p, r in roles.items() if r != "QB"}
    opp_vol = {p: dict(att=0.0, tgt=0.0, car=0.0) for p in roles}
    opp_vol[starter]["att"] = tv["att"]
    left = dict(att=0.0)
    for k, field in (("tgt", "tgt"), ("rcar", "car")):
        sh = shares(share_history(D, team, target, k), skill, params["share"][k])
        for p, v in sh.items():
            opp_vol[p][field] = tv[k] * v
        left[field] = tv[k] - fsum(opp_vol[p][field] for p in skill)
    totals = dict(att=tv["att"], tgt=tv["tgt"], car=tv["rcar"])
    for k, expected in totals.items():
        if left[k] < -1e-9 or not isclose(fsum(v[k] for v in opp_vol.values()) + left[k], expected,
                                          rel_tol=1e-9, abs_tol=1e-9):
            raise PoolError("CONSERVATION_FAILURE")
    out = {}
    for p, role in roles.items():
        o = opp_vol[p]
        rt = rates(D, p, target, role, params["K"])
        if p == starter:
            q = qb_rush_raw(D, p, target, params["qb_rush"])
            m = {"Pass Attempts": o["att"], "Completions": o["att"] * rt["comp"],
                 "Passing Yards": o["att"] * rt["ypa"], "Passing TDs": o["att"] * rt["tdr"], QB_RUSH: q}
        else:
            if max(o.values()) <= 0:
                continue
            m = {"Receptions": o["tgt"] * rt["catch"], "Receiving Yards": o["tgt"] * rt["ypt"],
                 "Rushing Yards": o["car"] * rt["ypc"]}
            m["Rush + Rec Yards"] = m["Rushing Yards"] + m["Receiving Yards"]
        means = dict(m) if raw else {k: calibrate(params, k, v) for k, v in m.items()}
        out[p] = dict(role=role, name=names.get(p, p), opp=o, raw=m, means=means)
    return out, left


# --- distributions -------------------------------------------------------------

def additive_cdf(d, mu, x):
    """Empirical CDF of (actual - mean) in the fitted mean bin (QB rushing; values may be negative)."""
    b = sum(mu >= e for e in d["edges"])
    q = d["q"][b]
    z = x - mu
    if z < q[0]:
        return 0.0
    if z >= q[-1]:
        return 1.0
    step = 1 / (len(q) - 1)
    for i in range(1, len(q)):
        if z < q[i]:
            lo, hi = q[i - 1], q[i]
            return (i - 1 + ((z - lo) / (hi - lo) if hi > lo else 1.0)) * step
    return 1.0


def p_over(market, mu, line, params):
    """P(X > line) under the fitted WL3 distribution; clipped [0.01, 0.99]."""
    d = params["dispersion"][market]
    if market == QB_RUSH:
        p = 1 - additive_cdf(d, mu, line)
    elif mu <= 0:
        p = 0.0
    elif market in COUNT:
        p = 1 - nb_cdf(math.floor(line), mu, d.get("r"))
    else:
        p = 1 - ratio_cdf(d, mu, line / mu)
    return min(max(p, .01), .99)
