"""WL2 workload prop model (PREREG_WL2.md). Research only, PAPER / 0u. No price input.

Fixes over WL1: (1) the designated starter QB gets the whole QB-role pool; (2) the residual
left by players outside the roster proxy goes to active players of the same role, keeping
allocate's conservation; (3) per-market dispersion and mean bias come from params.json,
fitted by fit.py on nflverse 2023-2025 box scores only.
"""
import csv
import math
from collections import defaultdict
from math import fsum, isclose
from pathlib import Path

from research.nfl_usage_props.opportunity_pool import FIELDS, GSIS, PoolError, allocate

DECAY = 0.8
K = 20.0  # WL1 shrinkage pseudo-count, unchanged
RATE = {"catch": ("rec", "tgt"), "ypt": ("recyd", "tgt"), "ypc": ("rushyd", "car"),
        "comp": ("comp", "att"), "ypa": ("passyd", "att"), "tdr": ("passtd", "att")}
SKILL = {"QB", "RB", "FB", "WR", "TE"}
COUNT = {"Receptions", "Pass Attempts", "Completions", "Passing TDs"}
YARDS = {"Receiving Yards", "Rushing Yards", "Rush + Rec Yards", "Passing Yards"}
PRIMARY = ("Receptions", "Receiving Yards", "Rushing Yards", "Rush + Rec Yards")
QB_MARKETS = ("Passing Yards", "Pass Attempts", "Completions", "Passing TDs")


def load(paths):
    """nflverse stats_player_week CSVs -> REG-season rows with replay-identical team totals."""
    rows = []
    for path in paths:
        with Path(path).open(encoding="utf8", newline="") as f:
            for x in csv.DictReader(f):
                if x["season_type"] != "REG":
                    continue
                n = lambda a: float(x[a] or 0)
                pos = x["position"] if x["position"] in SKILL else "OTHER"
                rows.append(dict(team=x["team"], season=int(x["season"]), week=int(x["week"]),
                                 game_id=f'{x["game_id"]}-{x["team"]}', opp=x["opponent_team"],
                                 pid=x["player_id"] or f"unresolved-{len(rows)}",
                                 name=x["player_display_name"] or x["player_name"], role=pos, snap=0.5,
                                 tgt=int(n("targets")), car=int(n("carries")), att=int(n("attempts")),
                                 rec=n("receptions"), recyd=n("receiving_yards"), rushyd=n("rushing_yards"),
                                 comp=n("completions"), passyd=n("passing_yards"), passtd=n("passing_tds")))
    tot = defaultdict(lambda: [0, 0])
    for r in rows:
        t = tot[r["game_id"]]; t[0] += r["att"]; t[1] += r["car"]
    for r in rows:
        r["t_att"], r["t_car"] = tot[r["game_id"]]
    return rows


def index(rows):
    """(season, team) -> {week: [rows]}, and season -> rows, for fast point-in-time slicing."""
    by_team, by_season = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    for r in rows:
        by_team[r["season"], r["team"]][r["week"]].append(r)
        by_season[r["season"]].append(r)
    return by_team, by_season


_CACHE = {}


def _prior(by_season, season, week):
    key = (id(by_season), season, week)
    if key not in _CACHE or _CACHE[key][3] is not by_season:  # an id can be reused after GC
        prior = [r for r in by_season[season] if r["week"] < week]
        by_pid, team_weeks, lg = defaultdict(list), defaultdict(set), defaultdict(lambda: defaultdict(float))
        for r in prior:
            by_pid[r["pid"]].append(r)
            team_weeks[r["team"]].add(r["week"])
            for f in ("rec", "tgt", "recyd", "rushyd", "car", "comp", "att", "passyd", "passtd"):
                lg[r["role"]][f] += r[f]
        _CACHE[key] = (by_pid, team_weeks, lg, by_season)
    return _CACHE[key][:3]


def rates(by_season, pid, team, target, role):
    """WL1 shrunk rates (player's prior <= 8 team games, toward the league role mean, K=20).

    Differs from WL1 only when the player has no prior same-season row: WL1 then had no role
    and returned zero rates; WL2 uses the roster role, i.e. the league role mean.
    """
    by_pid, team_weeks, lg = _prior(by_season, *target)
    me = sorted(by_pid.get(pid, []), key=lambda r: r["week"])
    tw = set(sorted(team_weeks.get(team, ()))[-8:])
    mine = [r for r in me if r["team"] == team and r["week"] in tw]
    role = (mine or me)[-1]["role"] if (mine or me) else role
    out = {}
    for name, (num, den) in RATE.items():
        L = lg[role][num] / max(lg[role][den], 1e-9)
        out[name] = (sum(r[num] for r in mine) + K * L) / (sum(r[den] for r in mine) + K)
    return out


def redistribute(players, residual, hist, roles, active, starter, totals, *, decay=DECAY):
    """Hand allocate's residual to active players, by the role of the players who produced it.

    The volume of players outside the roster proxy (and unresolved ids) is attributed to their
    role; QB-role volume goes to the starter; a role with no active peer, and the unattributed
    remainder (e.g. untargeted attempts), go to all active players pro rata. Conservation holds.
    """
    games = defaultdict(list)
    for r in hist:
        games[r["week"]].append(r)
    weeks = sorted(games, reverse=True)
    denom = dict.fromkeys(FIELDS, 0.0)
    gone = defaultdict(lambda: dict.fromkeys(FIELDS, 0.0))
    for i, w in enumerate(weeks):
        wt = decay ** i
        g = games[w]
        denom["att"] += wt * g[0]["t_att"]; denom["tgt"] += wt * g[0]["t_att"]; denom["car"] += wt * g[0]["t_car"]
        for r in g:
            if r["pid"] in roles and GSIS.fullmatch(r["pid"]):
                continue
            for k in FIELDS:
                gone[r["role"]][k] += wt * r[k]
    out = {p: dict(v) for p, v in players.items()}
    left = dict(residual)
    for k in FIELDS:
        if not left[k]:
            continue
        pots = {role: totals[k] * v[k] / denom[k] for role, v in gone.items() if denom[k] and v[k]}
        scale = min(1.0, left[k] / fsum(pots.values())) if pots else 0.0
        pots = {role: v * scale for role, v in pots.items()}
        pots["_ALL"] = max(0.0, left[k] - fsum(pots.values()))
        for role, amount in sorted(pots.items()):
            if amount <= 0:
                continue
            if k == "att" or role == "QB":
                takers = [starter] if starter in active else []
            else:
                takers = [p for p in active if (role == "_ALL" or roles[p] == role) and roles[p] != "QB"]
                if not fsum(out[p][k] for p in takers):
                    takers = [p for p in active if roles[p] != "QB"]
            base = fsum(out[p][k] for p in takers)
            if not takers:
                continue
            for p in takers:
                out[p][k] += amount * (out[p][k] / base if base else 1 / len(takers))
            left[k] -= amount
    for k, expected in totals.items():
        if not isclose(fsum(v[k] for v in out.values()) + left[k], expected, rel_tol=1e-9, abs_tol=1e-9):
            raise PoolError("CONSERVATION_FAILURE")
    return out, left


def starter_pool(players, roles, starter):
    """Give the whole QB-role pool (att, car, tgt) to the starter; other QBs get zero."""
    qbs = [p for p in players if roles[p] == "QB"]
    if starter not in players or roles[starter] != "QB":
        raise PoolError("STARTER_NOT_ON_ROSTER")
    out = {p: dict(v) for p, v in players.items()}
    for k in FIELDS:
        pool = fsum(out[p][k] for p in qbs)
        for p in qbs:
            out[p][k] = pool if p == starter else 0.0
    return out


def team_volume(by_team, team, target):
    games = by_team[target[0], team]
    past = [games[w] for w in sorted(games) if w < target[1]]
    if len(past) < 4:
        return None
    hist = [r for g in past[-8:] for r in g]
    totals = {a: sum(sum(r[a] for r in g) for g in past[-8:]) / len(past[-8:]) for a in FIELDS}
    return past, hist, totals


def gt_factor(params, team_margin, total_line):
    """NOT point-in-time: nflverse schedule spread/total are near-closing lines."""
    g = params["gt"]
    return {k: max(0.5, 1 + g[k]["a"] * team_margin + g[k]["b"] * (total_line - g["mean_total"])) for k in ("att", "car")}


def project(by_team, by_season, team, target, starter, *, outs=(), params=None, gt=None):
    """Point-in-time opportunity and stat means for every active roster player.

    starter: GSIS id of the designated starting QB (pregame input). outs: known non-QB inactives.
    gt: optional (team_margin, total_line) for the NOT-point-in-time GT variant.
    Returns {pid: dict(role, name, opp, means)} or raises PoolError.
    """
    tv = team_volume(by_team, team, target)
    if tv is None:
        raise PoolError("FEWER_THAN_4_TEAM_GAMES")
    past, hist, totals = tv
    if gt is not None:
        f = gt_factor(params, *gt)
        totals = dict(att=totals["att"] * f["att"], tgt=totals["tgt"] * f["att"], car=totals["car"] * f["car"])
    roles = {r["pid"]: r["role"] for g in past[-3:] for r in g if GSIS.fullmatch(r["pid"])}
    if starter not in roles:  # returning or new starter: put him on the roster proxy as QB
        roles[starter] = "QB"
    roles[starter] = "QB"
    # Known outs leave the roster proxy; their history then sits in the residual with the
    # season-long outs, and redistribute() hands it to active players of the same role.
    for p in set(outs) - {starter}:
        roles.pop(p, None)
    res = allocate(hist, team=team, target=target, roster_roles=roles, inactive_ids=(), totals=totals, decay=DECAY)
    active = sorted(roles)
    players = starter_pool(res["players"], roles, starter)
    players, left = redistribute(players, res["residual"], hist, roles, active, starter, totals)
    names = {r["pid"]: r["name"] for g in past for r in g}
    bias = (params or {}).get("bias", {})
    out = {}
    for p in active:
        o = players[p]
        if max(o.values()) <= 0:
            continue
        rt = rates(by_season, p, team, target, roles[p])
        m = {"Receptions": o["tgt"] * rt["catch"], "Receiving Yards": o["tgt"] * rt["ypt"],
             "Rushing Yards": o["car"] * rt["ypc"]}
        m["Rush + Rec Yards"] = m["Rushing Yards"] + m["Receiving Yards"]
        if p == starter:
            m.update({"Pass Attempts": o["att"], "Completions": o["att"] * rt["comp"],
                      "Passing Yards": o["att"] * rt["ypa"], "Passing TDs": o["att"] * rt["tdr"]})
        m = {k: v * bias.get(k, 1.0) for k, v in m.items()}
        out[p] = dict(role=roles[p], name=names.get(p, p), opp=o, means=m)
    return out, left


# --- distributions -------------------------------------------------------------

def nb_cdf(k, mu, r):
    """P(X <= k), X ~ NB(mean mu, size r); r=None means Poisson."""
    if k < 0 or mu <= 0:
        return 1.0 if mu <= 0 and k >= 0 else 0.0
    if r is None:
        term, c = math.exp(-mu), 0.0
        for i in range(int(k) + 1):
            c += term; term *= mu / (i + 1)
        return min(c, 1.0)
    p = r / (r + mu)
    c = 0.0
    lp = r * math.log(p)
    for i in range(int(k) + 1):
        c += math.exp(lp)
        lp += math.log((i + r) / (i + 1)) + math.log(1 - p)
    return min(c, 1.0)


def nb_logpmf(x, mu, r):
    if r is None:
        return x * math.log(mu) - mu - math.lgamma(x + 1)
    return (math.lgamma(x + r) - math.lgamma(r) - math.lgamma(x + 1)
            + r * math.log(r / (r + mu)) + x * math.log(mu / (r + mu)))


def gammainc(a, x):
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0:
        return 0.0
    if x < a + 1:
        s = t = 1.0 / a
        n = a
        for _ in range(500):
            n += 1; t *= x / n; s += t
            if abs(t) < abs(s) * 1e-12:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    b, c, d = x + 1 - a, 1e300, 1 / (x + 1 - a)
    h = d
    for i in range(1, 500):
        an = -i * (i - a); b += 2
        d = an * d + b; d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c; c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d; h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return 1 - math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_cdf(x, mu, shape):
    return gammainc(shape, x * shape / mu) if mu > 0 else 1.0


def shape_for(spec, mu):
    """Gamma shape, optionally mean-dependent: shape = s0 * (mu / ref) ** s1."""
    return spec["s0"] * (max(mu, 1e-6) / spec["ref"]) ** spec.get("s1", 0.0)


def p_over(market, mu, line, params):
    """P(X > line) under the fitted WL2 distribution; clipped [0.01, 0.99]."""
    d = params["dispersion"][market]
    if mu <= 0:
        p = 0.0
    elif market in COUNT:
        p = 1 - nb_cdf(math.floor(line), mu, d.get("r"))
    elif d["dist"] == "gamma":
        p = 1 - gamma_cdf(line, mu, shape_for(d, mu))
    else:
        p = 1 - ratio_cdf(d, mu, line / mu)
    return min(max(p, .01), .99)


def ratio_cdf(d, mu, z):
    """Empirical CDF of actual/mean in the fitted mean bin, linear between stored quantiles."""
    b = sum(mu >= e for e in d["edges"])
    q = d["q"][b]
    if z < q[0]:
        return 0.0
    if z >= q[-1]:
        return 1.0
    step = 1 / (len(q) - 1)
    for i in range(1, len(q)):
        if z < q[i]:
            lo, hi = q[i - 1], q[i]
            # ties (e.g. a mass of zeros) take the upper end of the tied run
            return (i - 1 + ((z - lo) / (hi - lo) if hi > lo else 1.0)) * step
    return 1.0

