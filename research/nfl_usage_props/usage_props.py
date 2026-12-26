"""NFL player usage + prop projection challenger (U1). PAPER / 0u, not on any card.

Stdlib only. Walk-forward: a projection for (season, week) is built from player-games whose
(season, week) key is strictly smaller than the target key. Same-week stats, closing lines and
later injury reports are never read (injuries/depth charts are not used at all).

Mean model (per player, per target week):
    targets   = EW target share  x EW team pass attempts     receptions = targets x catch rate
    rec yds   = targets x yds/target                          carries   = EW carry share x EW team carries
    rush yds  = carries x yds/carry                           pass att  = EW attempt share x EW team pass att
    comp/yds/TD/INT = pass att x shrunk per-attempt rates
    rush TD   = b_rz_r x (EW red-zone carry share x EW team RZ carries)  + b_r x carries
    rec TD    = b_rz_c x (EW red-zone target share x EW team RZ targets) + b_c x targets
EW = exponential weighting over the player's (or team's) own prior games, decay fitted on 2019-2024.
Rates are shrunk to position priors with fixed pseudo-counts. Snap share is computed and reported
but not used in any mean (no tested gain).
Distributions: counts NB (fitted r; r>=1e6 is Poisson); yards = atom at <=0 with logistic(log mean)
mass plus gamma(shape k) on the positive part, mean-matched.
"""
import csv
import io
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nfl_warehouse"))
import warehouse as WH  # noqa: E402

STATUS = "PAPER / 0u / NOT_ON_CARD"
STATS = ["att", "cmp", "pyd", "ptd", "int", "car", "ryd", "rtd", "tgt", "rec", "ycd", "ctd"]
SRC = {"att": "attempts", "cmp": "completions", "pyd": "passing_yards", "ptd": "passing_tds",
       "int": "passing_interceptions", "car": "carries", "ryd": "rushing_yards", "rtd": "rushing_tds",
       "tgt": "targets", "rec": "receptions", "ycd": "receiving_yards", "ctd": "receiving_tds"}
# market -> (kind, mean expression). kind: count | yards | td
MARKETS = {
    "pass_yds": ("yards", ("pyd",)), "pass_tds": ("count", ("ptd",)), "pass_att": ("count", ("att",)),
    "pass_cmp": ("count", ("cmp",)), "pass_int": ("count", ("int",)),
    "rush_yds": ("yards", ("ryd",)), "rush_att": ("count", ("car",)), "rush_tds": ("count", ("rtd",)),
    "rec_yds": ("yards", ("ycd",)), "receptions": ("count", ("rec",)), "rec_tds": ("count", ("ctd",)),
    "rush_rec_yds": ("yards", ("ryd", "ycd")), "pass_rush_yds": ("yards", ("pyd", "ryd")),
    "anytime_td": ("td", ("rtd", "ctd")), "td_2plus": ("td", ("rtd", "ctd")),
}
# Passing means are prior attempt-share x team attempts. A QB who just took over
# (or a cameo) lands near 1 attempt and must not be priced. Receiving and rushing
# markets are not in this set. This is a refusal, not a new weight.
PASS_MARKETS = {"pass_yds", "pass_tds", "pass_att", "pass_cmp", "pass_int", "pass_rush_yds"}
MIN_PASS_ATTEMPTS = 15.0
NO_MODEL = {"longest_rush": "NO_MODEL: not built in U1 (per-play pbp would allow it; no fitted max-of-plays model)",
            "longest_reception": "NO_MODEL: not built in U1 (per-play pbp would allow it; no fitted max-of-plays model)"}
ALIASES = {  # capture/DK names (P2S-1 format) -> market
    "pass yds": "pass_yds", "passing yards": "pass_yds", "pass tds": "pass_tds", "passing tds": "pass_tds",
    "passing touchdowns": "pass_tds", "pass attempts": "pass_att", "passing attempts": "pass_att",
    "pass completions": "pass_cmp", "passing completions": "pass_cmp", "interceptions": "pass_int",
    "interceptions thrown": "pass_int", "rush yds": "rush_yds", "rushing yards": "rush_yds",
    "rush attempts": "rush_att", "rushing attempts": "rush_att", "rush tds": "rush_tds",
    "rushing touchdowns": "rush_tds", "rec yds": "rec_yds", "receiving yards": "rec_yds",
    "receptions": "receptions", "rec tds": "rec_tds", "receiving touchdowns": "rec_tds",
    "rush+rec yds": "rush_rec_yds", "rushing + receiving yards": "rush_rec_yds", "rush + rec yds": "rush_rec_yds",
    "pass+rush yds": "pass_rush_yds", "passing + rushing yards": "pass_rush_yds",
    "anytime td": "anytime_td", "anytime touchdown": "anytime_td", "anytime td scorer": "anytime_td",
    "2+ tds": "td_2plus", "2+ touchdowns": "td_2plus", "longest rush": "longest_rush",
    "longest reception": "longest_reception",
}
TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "LV": "LV", "OAK": "LV", "SD": "LAC", "STL": "LA"}

DEFAULT = {
    "lam_player": 0.85, "lam_team": 0.9,
    "pseudo": {"tgt": 30.0, "car": 40.0, "att": 100.0},
    "prior": {"catch": 0.65, "ypt": 7.5, "ypc": 4.2, "cmp": 0.64, "ypa": 6.9, "ptd": 0.045, "int": 0.024},
    "team_prior": {"att": 34.0, "car": 26.0, "rz_car": 4.0, "rz_tgt": 4.5},
    "td": {"b_rz_r": 0.12, "b_r": 0.004, "b_rz_c": 0.14, "b_c": 0.02},
    "r": {m: 1e6 for m, (k, _) in MARKETS.items() if k in ("count", "td")},
    "zero": {m: [3.0, -1.0] for m, (k, _) in MARKETS.items() if k == "yards"},  # p0 = 1/(1+exp(a+b*ln mu))
    "shape": {m: 2.0 for m, (k, _) in MARKETS.items() if k == "yards"},
}


class NoData(Exception):
    pass


def key(season, week):
    return int(season) * 100 + int(week)


def _f(v):
    try:
        return float(v) if v not in ("", "NA", None) else 0.0
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- data
def parse_stats(raw):
    out = []
    for r in csv.DictReader(io.StringIO(raw.decode())):
        if r.get("season_type") not in ("REG", "POST"):
            continue
        d = {"pid": r["player_id"], "name": r.get("player_display_name") or r.get("player_name", ""),
             "pos": r.get("position", ""), "team": r["team"], "season": int(r["season"]),
             "week": int(r["week"]), "stype": r["season_type"], "game_id": r.get("game_id", "")}
        for s, c in SRC.items():
            d[s] = _f(r.get(c))
        out.append(d)
    return out


def parse_pbp_rz(raw):
    """Red-zone (yardline_100 <= 20) carries/targets per (game_id, player) and (game_id, team)."""
    rd = csv.reader(io.StringIO(raw.decode()))
    h = {c: i for i, c in enumerate(next(rd))}
    gi, pt, yl, ra, rp, rc = (h[c] for c in ("game_id", "posteam", "yardline_100", "rush_attempt",
                                               "rusher_player_id", "receiver_player_id"))
    pa = h["pass_attempt"]
    ply, team = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in rd:
        try:
            if r[yl] in ("", "NA") or float(r[yl]) > 20:
                continue
        except ValueError:
            continue
        g = r[gi]
        if r[ra] == "1" and r[rp] not in ("", "NA"):
            ply[(g, r[rp])][0] += 1; team[(g, r[pt])][0] += 1
        elif r[pa] == "1" and r[rc] not in ("", "NA"):
            ply[(g, r[rc])][1] += 1; team[(g, r[pt])][1] += 1
    return dict(ply), dict(team)


def parse_snaps(snap_raw, roster_raw):
    pfr = {}
    for r in csv.DictReader(io.StringIO(roster_raw.decode())):
        if r.get("pfr_id") and r.get("gsis_id"):
            pfr[r["pfr_id"]] = r["gsis_id"]
    out = {}
    for r in csv.DictReader(io.StringIO(snap_raw.decode())):
        g = pfr.get(r.get("pfr_player_id", ""))
        if g:
            out[(r["game_id"], g)] = _f(r.get("offense_pct"))
    return out


def attach(rows, rz_ply=None, rz_team=None, snaps=None):
    rz_ply, rz_team, snaps = rz_ply or {}, rz_team or {}, snaps or {}
    for d in rows:
        p = rz_ply.get((d["game_id"], d["pid"]), (0, 0))
        t = rz_team.get((d["game_id"], d["team"]), (0, 0))
        d["rz_car"], d["rz_tgt"] = p
        d["t_rz_car"], d["t_rz_tgt"] = t
        d["snap"] = snaps.get((d["game_id"], d["pid"]))
    tot = defaultdict(lambda: [0.0, 0.0])
    for d in rows:
        t = tot[(d["game_id"], d["team"], key(d["season"], d["week"]))]
        t[0] += d["att"]; t[1] += d["car"]
    for d in rows:
        d["t_att"], d["t_car"] = tot[(d["game_id"], d["team"], key(d["season"], d["week"]))]
    return rows


def load_warehouse(wh, freeze_utc, seasons, pbp=True):
    """Every table read through warehouse.as_of (capture observed strictly before freeze_utc)."""
    rows = []
    for s in seasons:
        got = WH.as_of(wh, f"stats_player_week_{s}", freeze_utc)
        if got is None:
            raise NoData(f"NO_DATA: stats_player_week_{s} has no capture before {freeze_utc}")
        part = parse_stats(got[1])
        rz_p = rz_t = snaps = None
        if pbp:
            g = WH.as_of(wh, f"pbp_{s}", freeze_utc)
            if g is None:
                raise NoData(f"NO_DATA: pbp_{s} has no capture before {freeze_utc}")
            rz_p, rz_t = parse_pbp_rz(g[1])
        sn, ro = WH.as_of(wh, f"snap_counts_{s}", freeze_utc), WH.as_of(wh, f"rosters_weekly_{s}", freeze_utc)
        if sn and ro:
            snaps = parse_snaps(sn[1], ro[1])
        rows += attach(part, rz_p, rz_t, snaps)
    return rows


def load_schedule(wh, freeze_utc):
    got = WH.as_of(wh, "schedules", freeze_utc)
    if got is None:
        raise NoData("NO_DATA: schedules")
    return list(csv.DictReader(io.StringIO(got[1].decode())))


# ---------------------------------------------------------------- walk-forward engine
class Engine:
    PSUM = ["tgt", "t_att", "car", "t_car", "att", "rz_car", "t_rz_car", "rz_tgt", "t_rz_tgt",
            "rec", "ycd", "ryd", "cmp", "pyd", "ptd", "int", "snap", "snap_w", "n",
            "rtd", "ctd", "x_rtd", "x_ctd"]
    TSUM = ["att", "car", "rz_car", "rz_tgt", "n"]

    def __init__(self, params=None):
        self.p = params or DEFAULT
        self.pl = defaultdict(lambda: dict.fromkeys(self.PSUM, 0.0))
        self.tm = defaultdict(lambda: dict.fromkeys(self.TSUM, 0.0))
        self.meta, self.last_key = {}, -1

    def update(self, week_rows):
        """Fold in one week's player-games. Weeks must arrive in strictly increasing key order."""
        if not week_rows:
            return
        k = key(week_rows[0]["season"], week_rows[0]["week"])
        if k <= self.last_key or any(key(r["season"], r["week"]) != k for r in week_rows):
            raise ValueError("TIME_ORDER: weeks must be folded once, strictly increasing")
        self.last_key = k
        lp, lt = self.p["lam_player"], self.p["lam_team"]
        seen = {}
        for r in week_rows:
            seen.setdefault((r["game_id"], r["team"]), r)
        for (_, team), r in seen.items():
            s = self.tm[team]
            for c, v in (("att", r["t_att"]), ("car", r["t_car"]), ("rz_car", r["t_rz_car"]),
                         ("rz_tgt", r["t_rz_tgt"]), ("n", 1.0)):
                s[c] = lt * s[c] + v
        for r in week_rows:
            s = self.pl[r["pid"]]
            snap = r.get("snap")
            vals = {c: r.get(c, 0.0) for c in self.PSUM}
            vals["n"] = 1.0
            td = self.p["td"]   # usage-implied TDs of this game, for the optional player TD-skill term
            vals["x_rtd"] = td["b_rz_r"] * vals["rz_car"] + td["b_r"] * vals["car"]
            vals["x_ctd"] = td["b_rz_c"] * vals["rz_tgt"] + td["b_c"] * vals["tgt"]
            vals["snap"], vals["snap_w"] = (snap, 1.0) if snap is not None else (0.0, 0.0)
            for c in self.PSUM:
                s[c] = lp * s[c] + vals[c]
            self.meta[r["pid"]] = {"name": r["name"], "pos": r["pos"], "team": r["team"], "last_key": k}

    def team_means(self, team):
        s, pr = self.tm.get(team), self.p["team_prior"]
        if not s or s["n"] <= 0:
            return dict(pr)
        return {c: (s[c] + pr[c]) / (s["n"] + 1.0) for c in ("att", "car", "rz_car", "rz_tgt")}

    def project(self, pid, team=None):
        s = self.pl.get(pid)
        if not s or s["n"] <= 0:
            return None
        team = team or self.meta[pid]["team"]
        T, ps, pr, td = self.team_means(team), self.p["pseudo"], self.p["prior"], self.p["td"]
        sh = lambda a, b: a / b if b > 0 else 0.0  # noqa: E731
        rate = lambda num, den, prior, m: (s[num] + m * prior) / (s[den] + m)  # noqa: E731
        tgt = sh(s["tgt"], s["t_att"]) * T["att"]
        car = sh(s["car"], s["t_car"]) * T["car"]
        att = sh(s["att"], s["t_att"]) * T["att"]
        rz_car = sh(s["rz_car"], s["t_rz_car"]) * T["rz_car"]
        rz_tgt = sh(s["rz_tgt"], s["t_rz_tgt"]) * T["rz_tgt"]
        m = {"tgt": tgt, "car": car, "att": att,
             "rec": tgt * rate("rec", "tgt", pr["catch"], ps["tgt"]),
             "ycd": tgt * rate("ycd", "tgt", pr["ypt"], ps["tgt"]),
             "ryd": car * rate("ryd", "car", pr["ypc"], ps["car"]),
             "cmp": att * rate("cmp", "att", pr["cmp"], ps["att"]),
             "pyd": att * rate("pyd", "att", pr["ypa"], ps["att"]),
             "ptd": att * rate("ptd", "att", pr["ptd"], ps["att"]),
             "int": att * rate("int", "att", pr["int"], ps["att"]),
             "rtd": td["b_rz_r"] * rz_car + td["b_r"] * car,
             "ctd": td["b_rz_c"] * rz_tgt + td["b_c"] * tgt}
        sk = self.p.get("td_skill")
        if sk:   # shrunk player TD efficiency: (observed + k) / (usage-implied + k), prior weeks only
            m["rtd"] *= (s["rtd"] + sk["k_r"]) / (s["x_rtd"] + sk["k_r"])
            m["ctd"] *= (s["ctd"] + sk["k_c"]) / (s["x_ctd"] + sk["k_c"])
        feats = {"tgt_share": sh(s["tgt"], s["t_att"]), "carry_share": sh(s["car"], s["t_car"]),
                 "att_share": sh(s["att"], s["t_att"]), "rz_carry_share": sh(s["rz_car"], s["t_rz_car"]),
                 "rz_tgt_share": sh(s["rz_tgt"], s["t_rz_tgt"]),
                 "snap_share": sh(s["snap"], s["snap_w"]) if s["snap_w"] > 0 else None,
                 "team_pass_att": T["att"], "team_carries": T["car"], "team_plays": T["att"] + T["car"],
                 "rz_car_exp": rz_car, "rz_tgt_exp": rz_tgt, "ew_games": s["n"],
                 "td_ew": (s["rtd"], s["x_rtd"], s["ctd"], s["x_ctd"])}
        return m, feats


def by_week(rows):
    g = defaultdict(list)
    for r in rows:
        g[key(r["season"], r["week"])].append(r)
    return [g[k] for k in sorted(g)]


def walk(rows, params, on_week):
    """on_week(week_rows, engine) is called BEFORE the week is folded in (engine = strictly prior data)."""
    e = Engine(params)
    for wk in by_week(rows):
        on_week(wk, e)
        e.update(wk)
    return e


# ---------------------------------------------------------------- distributions
def nb_pmf(y, mu, r):
    if mu <= 0:
        return 1.0 if y == 0 else 0.0
    if r >= 1e5:
        return math.exp(y * math.log(mu) - mu - math.lgamma(y + 1))
    return math.exp(math.lgamma(y + r) - math.lgamma(r) - math.lgamma(y + 1)
                    + r * math.log(r / (r + mu)) + y * math.log(mu / (r + mu)))


def nb_cdf(y, mu, r):
    if y < 0:
        return 0.0
    return min(1.0, sum(nb_pmf(i, mu, r) for i in range(int(math.floor(y)) + 1)))


def gammainc(a, x):
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0:
        return 0.0
    lg = a * math.log(x) - x - math.lgamma(a)
    if x < a + 1:
        s = t = 1.0 / a
        n = a
        for _ in range(500):
            n += 1; t *= x / n; s += t
            if abs(t) < abs(s) * 1e-12:
                break
        return min(1.0, s * math.exp(lg))
    b, c, d = x + 1 - a, 1e300, 1.0 / (x + 1 - a)
    h = d
    for i in range(1, 500):
        an = -i * (i - a); b += 2
        d = an * d + b; d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c; c = 1e-300 if abs(c) < 1e-300 else c
        d = 1.0 / d; h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return max(0.0, 1.0 - math.exp(lg) * h)


def p_zero(mu, ab):
    if mu <= 0:
        return 1.0
    z = ab[0] + ab[1] * math.log(mu)
    return min(0.99, 1.0 / (1.0 + math.exp(max(-50, min(50, z)))))


def yard_cdf(y, mu, ab, k):
    """P(Y <= y): atom p0 at <=0, gamma(k, mean mu/(1-p0)) above."""
    p0 = p_zero(mu, ab)
    if y < 0:
        return 0.0
    if p0 >= 1:
        return 1.0
    theta = mu / (1 - p0) / k
    return p0 + (1 - p0) * gammainc(k, y / theta)


def mean_of(market, means):
    return sum(means[c] for c in MARKETS[market][1])


def yard_integer_cdf(n, mu, ab, k):
    """CDF at integer n. Round positive gamma yards to nearest positive integer.

    The fitted nonpositive mass is pooled; it cannot distinguish zero from
    negative yards. Refuse negative cutoffs rather than assert impossible losses.
    """
    if n < 0:
        raise NoData("SIGNED_YARD_TAIL")
    if n == 0:
        return p_zero(mu, ab)
    return yard_cdf(n + 0.5, mu, ab, k)


def prob_over(market, means, line, params=None):
    """(P(over), P(push)) for 'over line'. Over = strictly greater. Counts/TDs and positive yards push on integer lines."""
    p = params or DEFAULT
    if market in NO_MODEL:
        raise KeyError(NO_MODEL[market])
    kind, _ = MARKETS[market]
    mu, line = mean_of(market, means), float(line)
    if not math.isfinite(line):
        raise ValueError("BAD_LINE")
    if market == "td_2plus":
        line = max(line, 1.5)
    if market == "anytime_td":
        line = max(line, 0.5)
    if kind == "yards":
        if line <= 0:
            raise NoData("SIGNED_YARD_TAIL")
        n = math.floor(line)
        ab, k = p["zero"][market], p["shape"][market]
        le = yard_integer_cdf(n, mu, ab, k)
        push = le - yard_integer_cdf(n - 1, mu, ab, k) if line == n else 0.0
        return max(0.0, 1.0 - le), max(0.0, push)
    r = p["r"][market]
    le = nb_cdf(math.floor(line), mu, r)
    push = nb_pmf(int(line), mu, r) if line == int(line) and line >= 0 else 0.0
    return max(0.0, 1.0 - le), push


def market_of(name):
    n = str(name).strip().lower()
    return n if n in MARKETS or n in NO_MODEL else ALIASES.get(n)
