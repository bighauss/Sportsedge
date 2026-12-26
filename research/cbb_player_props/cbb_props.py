"""CBB player prop challenger CP1. PAPER / 0u / NOT_ON_CARD. Research only.

Stdlib only. Walk-forward: a projection for a target cutoff is built from player-games whose tip
(UTC) is strictly before the cutoff, read from capture files whose observed_utc is also before the
freeze time (`load(..., freeze_utc)`). No injuries, lineups, closing lines or same-day stats.

Mean model (per player, per target game):
    minutes   = EW of the player's regulation-normalised minutes (min x 40 / gameMinutes), own
                prior participated games, decay lam_min
    pace      = team EW pace x opponent EW pace / league pace (each shrunk 2 pseudo-games to league)
    stat      = per-minute-per-pace rate x minutes x pace / league pace
    rate      = (EW sum stat + prior x pm) / (EW sum pace-adjusted minutes + pm), decay lam_rate,
                pm pseudo-minutes, prior = fit-season league per-minute rate
At a season change every EW weight is multiplied by `carry` (rosters/transfers turn over).
Distributions: NB with fitted size r per market (combos fitted on the summed mean as their own
market). Double-double / triple-double: joint simulation with a shared gamma minutes factor
(shape k fitted on actual/projected minutes) and conditionally independent NB stats whose
conditional size is chosen so each marginal keeps its fitted r.
"""
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

STATUS = "PAPER / 0u / NOT_ON_CARD"
BASE = ["pts", "reb", "ast", "fg3", "stl", "blk", "tov"]
COMBOS = {"pra": ("pts", "reb", "ast"), "pr": ("pts", "reb"), "pa": ("pts", "ast"), "ra": ("reb", "ast"),
          "sb": ("stl", "blk")}
MARKETS = {m: (m,) for m in BASE}
MARKETS.update(COMBOS)
BINARY = ("double_double", "triple_double")
DD_STATS = ("pts", "reb", "ast", "stl", "blk")
NO_MODEL = {
    "first_half": "NO_MODEL: CBBD /games/players has full-game boxes only; no half split in the source",
    "first_basket": "NO_MODEL: needs play-by-play order; not built in CP1",
    "fg_made": "NO_MODEL: not built in CP1", "ft_made": "NO_MODEL: not built in CP1",
}
ALIASES = {
    "points": "pts", "pts": "pts", "player points": "pts", "rebounds": "reb", "reb": "reb",
    "assists": "ast", "ast": "ast", "3pm": "fg3", "threes": "fg3", "3-pointers made": "fg3",
    "three pointers made": "fg3", "3pt made": "fg3", "steals": "stl", "blocks": "blk",
    "turnovers": "tov", "pts+reb+ast": "pra", "pra": "pra", "points + rebounds + assists": "pra",
    "pts+reb": "pr", "points + rebounds": "pr", "pts+ast": "pa", "points + assists": "pa",
    "reb+ast": "ra", "rebounds + assists": "ra", "steals + blocks": "sb", "stl+blk": "sb",
    "double-double": "double_double", "double double": "double_double",
    "triple-double": "triple_double", "triple double": "triple_double",
    "first basket": "first_basket", "field goals made": "fg_made", "free throws made": "ft_made",
}
# Owner pricing exclusions, copied from research/cbb_first_half/cbb_1h.py EXCLUDED (Illinois college
# teams and Tennessee). Applied when either side of a row is one of these.
EXCLUDED_NAMES = ("Tennessee", "Tennessee Volunteers", "Illinois", "Illinois Fighting Illini", "Illinois State",
                  "Northern Illinois", "Southern Illinois", "SIU Edwardsville", "SIUE", "Eastern Illinois",
                  "Western Illinois", "UIC", "Illinois Chicago", "Loyola Chicago", "Bradley", "DePaul",
                  "Northwestern", "Chicago State")


def tnorm(s):
    return "".join(c for c in str(s).lower() if c.isalnum())


EXCLUDED = {tnorm(x) for x in EXCLUDED_NAMES}

DEFAULT = {
    "lam_min": 0.85, "lam_rate": 0.92, "lam_team": 0.9, "carry": 0.25, "pm": 40.0,
    "prior": {"pts": 0.30, "reb": 0.14, "ast": 0.07, "fg3": 0.035, "stl": 0.025, "blk": 0.015, "tov": 0.05},
    "pace": 68.0, "min_prior": 15.0,
    "r": {m: 20.0 for m in MARKETS}, "k_min": 8.0, "sims": 4000, "seed": 20261213,
}


class NoData(Exception):
    pass


def utc(s):
    """Parse an ISO-8601 instant with an explicit offset; compare instants, not strings."""
    import datetime as dt
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("TIMESTAMP_WITHOUT_OFFSET")
    return t


# ---------------------------------------------------------------- data
def load(capture_dir, freeze_utc):
    """Rows from capture files whose receipt observed_utc < freeze_utc and whose bytes match the
    receipt sha256. Returns (rows, census). Conflicting duplicate team boxes are dropped."""
    d = Path(capture_dir)
    census = Counter()
    boxes = {}
    freeze = utc(freeze_utc)
    for line in (d / "receipts.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if utc(rec["observed_utc"]) >= freeze:
            census["FILE_OBSERVED_AFTER_FREEZE"] += 1
            continue
        raw = (d / rec["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != rec["sha256"] or len(raw) != rec["bytes"]:
            census["FILE_HASH_MISMATCH"] += 1
            continue
        for b in json.loads(raw):
            k = (b.get("gameId"), b.get("teamId"))
            blob = json.dumps(b, sort_keys=True)
            if k in boxes and boxes[k] is not None and boxes[k][0] != blob:
                boxes[k] = None
                census["CONFLICTING_DUPLICATE_BOX"] += 1
            elif k not in boxes:
                boxes[k] = (blob, b)
    rows = []
    for k, v in boxes.items():
        if v is None:
            continue
        rows += parse_box(v[1], census)
    return rows, dict(census)


def parse_box(b, census):
    out = []
    try:
        gm = float(b.get("gameMinutes") or 40)
        pace = b.get("gamePace")
        base = {"game_id": int(b["gameId"]), "team_id": int(b["teamId"]), "team": b.get("team", ""),
                "opp_id": int(b["opponentId"]), "opp": b.get("opponent", ""), "start": b["startDate"],
                "season": int(b["season"]), "gm": gm if gm >= 40 else 40.0,
                "pace": float(pace) if isinstance(pace, (int, float)) and 30 < pace < 120 else None}
    except (KeyError, TypeError, ValueError):
        census["BOX_SCHEMA_INVALID"] += 1
        return out
    for p in b.get("players") or []:
        try:
            mins = p.get("minutes")
            if not isinstance(mins, (int, float)) or mins <= 0 or mins > base["gm"] + 1:
                census["PLAYER_NO_MINUTES"] += 1
                continue
            st = {"pts": p["points"], "reb": p["rebounds"]["total"], "ast": p["assists"],
                  "fg3": p["threePointFieldGoals"]["made"], "stl": p["steals"], "blk": p["blocks"],
                  "tov": p["turnovers"]}
            if any(type(v) is not int or v < 0 for v in st.values()):
                raise TypeError
        except (KeyError, TypeError):
            census["PLAYER_STAT_MISSING"] += 1
            continue
        r = dict(base, pid=int(p["athleteId"]), name=p.get("name", ""), min=float(mins), **st)
        out.append(r)
    return out


def by_day(rows):
    """Group rows by tip date bucket (UTC date of start - 10h, i.e. a US evening slate), sorted."""
    g = defaultdict(list)
    for r in rows:
        g[slate_day(r["start"])].append(r)
    return [(d, g[d]) for d in sorted(g)]


def slate_day(start):
    import datetime as dt
    t = dt.datetime.fromisoformat(start.replace("Z", "+00:00")) - dt.timedelta(hours=10)
    return t.date().isoformat()


# ---------------------------------------------------------------- engine
class Engine:
    """Walk-forward state. `project` uses only rows passed to `update` earlier."""

    def __init__(self, params):
        self.p = params
        self.pl = {}   # pid -> dict(wm, sm, wr, sr{stat}, n_season, season, team_id, name, team)
        self.tm = {}   # team_id -> [w, s, season]
        self.season = None

    def _new_season(self, season):
        c = self.p["carry"]
        for s in self.pl.values():
            s["wm"] *= c; s["sm"] *= c; s["wr"] *= c
            for k in BASE:
                s["sr"][k] *= c
            s["n_season"] = 0
        for t in self.tm.values():
            t[0] *= c; t[1] *= c
        self.season = season

    def team_pace(self, tid):
        t = self.tm.get(tid)
        L = self.p["pace"]
        if not t:
            return L
        return (t[1] + 2 * L) / (t[0] + 2)

    def update(self, day_rows):
        if day_rows and day_rows[0]["season"] != self.season:
            self._new_season(day_rows[0]["season"])
        p, L = self.p, self.p["pace"]
        seen = set()
        for r in day_rows:
            if r["pace"] is not None and (r["game_id"], r["team_id"]) not in seen:
                seen.add((r["game_id"], r["team_id"]))
                t = self.tm.setdefault(r["team_id"], [0.0, 0.0])
                lt = p["lam_team"]
                t[0] = lt * t[0] + 1; t[1] = lt * t[1] + r["pace"]
        for r in day_rows:
            s = self.pl.get(r["pid"])
            if s is None:
                s = self.pl[r["pid"]] = {"wm": 0.0, "sm": 0.0, "wr": 0.0, "sr": {k: 0.0 for k in BASE},
                                         "n_season": 0}
            nmin = r["min"] * 40.0 / r["gm"]
            lm, lr = p["lam_min"], p["lam_rate"]
            s["wm"] = lm * s["wm"] + 1; s["sm"] = lm * s["sm"] + nmin
            adj = r["min"] * ((r["pace"] or L) / L)
            s["wr"] = lr * s["wr"] + adj
            for k in BASE:
                s["sr"][k] = lr * s["sr"][k] + r[k]
            s["n_season"] += 1
            s.update(team_id=r["team_id"], team=r["team"], name=r["name"])
            if "last_start" not in s or utc(r["start"]) > utc(s["last_start"]):
                s["last_start"] = r["start"]

    def project(self, pid, opp_id, min_games=3):
        s = self.pl.get(pid)
        if s is None or s["n_season"] < min_games:
            raise NoData("FEWER_THAN_3_PRIOR_GAMES_THIS_SEASON")
        p, L = self.p, self.p["pace"]
        mins = (s["sm"] + 0.5 * p["min_prior"]) / (s["wm"] + 0.5)
        pace = self.team_pace(s["team_id"]) * self.team_pace(opp_id) / L
        mu = {}
        for k in BASE:
            rate = (s["sr"][k] + p["prior"][k] * p["pm"]) / (s["wr"] + p["pm"])
            mu[k] = rate * mins * pace / L
        for c, parts in COMBOS.items():
            mu[c] = sum(mu[x] for x in parts)
        return {"min": mins, "pace": pace, "mu": mu}


# ---------------------------------------------------------------- distributions
def nb_pmf_list(mu, r, n):
    """P(X=0..n) for NB(mean mu, size r); r >= 1e6 -> Poisson."""
    mu = max(mu, 1e-9)
    out = []
    if r >= 1e6:
        p = math.exp(-mu); out.append(p)
        for x in range(1, n + 1):
            p *= mu / x; out.append(p)
        return out
    q = r / (r + mu)
    p = q ** r; out.append(p)
    for x in range(1, n + 1):
        p *= (x - 1 + r) / x * (1 - q); out.append(p)
    return out


def nb_cdf(x, mu, r):
    if x < 0:
        return 0.0
    return min(1.0, sum(nb_pmf_list(mu, r, int(x))))


def nb_logpmf(x, mu, r):
    mu = max(mu, 1e-9)
    if r >= 1e6:
        return x * math.log(mu) - mu - math.lgamma(x + 1)
    return (math.lgamma(x + r) - math.lgamma(r) - math.lgamma(x + 1)
            + r * math.log(r / (r + mu)) + x * math.log(mu / (r + mu)))


def p_over(line, mu, r):
    """(p_over, p_under, p_push) for a count line (half or whole)."""
    if line != int(line):
        under = nb_cdf(math.floor(line), mu, r)
        return 1 - under, under, 0.0
    li = int(line)
    under = nb_cdf(li - 1, mu, r)
    push = nb_cdf(li, mu, r) - under
    return 1 - under - push, under, push


def _gamma(rng, shape, mean):
    return rng.gammavariate(shape, mean / shape) if shape < 1e6 else mean


def _poisson(rng, lam):
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p < L:
            return k
        k += 1


def joint_binary(mu, params, sims=None, seed=None):
    """P(double-double), P(triple-double) by joint simulation with a shared minutes factor."""
    sims = sims or params["sims"]
    rng = random.Random(params["seed"] if seed is None else seed)
    k = params["k_min"]
    rc = {}
    for s in DD_STATS:
        inv = 1.0 / params["r"][s] - 1.0 / k
        rc[s] = (1 + 1.0 / k) / inv if inv > 1e-9 else 1e9
    dd = td = 0
    for _ in range(sims):
        m = rng.gammavariate(k, 1.0 / k)
        tens = 0
        for s in DD_STATS:
            lam = _gamma(rng, rc[s], mu[s] * m)
            if _poisson(rng, lam) >= 10:
                tens += 1
        dd += tens >= 2
        td += tens >= 3
    return dd / sims, td / sims


def market_of(name):
    n = " ".join(str(name).strip().lower().replace("_", " ").split())
    if n.startswith("1h ") or n.startswith("first half") or "1st half" in n:
        return "first_half"
    m = ALIASES.get(n) or ALIASES.get(n.replace("player ", ""))
    if m is None and n.replace(" ", "_") in MARKETS:
        m = n.replace(" ", "_")
    if m is None and n.replace(" ", "_") in BINARY:
        m = n.replace(" ", "_")
    return m


def excluded(*teams):
    return any(tnorm(t) in EXCLUDED for t in teams if t)
