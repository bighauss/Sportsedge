"""D2: NFL drive-by-drive Monte Carlo game simulation challenger. PAPER / 0u.

Every table is read through research/nfl_warehouse/warehouse.as_of. The walk-forward
Engine only learns from games whose game_date is strictly before the target game_date.
No sportsbook prices are read or produced here; `price()` returns model probabilities only.
"""
import csv
import hashlib
import io
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nfl_warehouse"))
import warehouse as WH  # noqa: E402

CATS = ["TD", "FG", "PUNT", "TO", "DOWNS", "EOH", "SAFETY", "OPPTD"]
RESULT_MAP = {"Touchdown": "TD", "Field goal": "FG", "Missed field goal": "FG", "Punt": "PUNT",
              "Turnover": "TO", "Turnover on downs": "DOWNS", "End of half": "EOH",
              "Safety": "SAFETY", "Opp touchdown": "OPPTD"}
NORMAL_CATS = [c for c in CATS if c != "EOH"]
STATES = ("normal", "lead", "trail", "eoh")
EOH_SECONDS = 120
PACE_MARGIN = 9
DEFAULT = {"shrink_m": 100.0, "season_decay": 0.5, "pool_k": 150.0, "eoh_seconds": EOH_SECONDS,
           "recent_window": 1500, "clock_scale": 1.0}


class NoData(Exception):
    pass


# ---------------------------------------------------------------- parsing
def _num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def drive_state(half_left, off_minus_def, second_half):
    if half_left <= EOH_SECONDS:
        return "eoh"
    if second_half and off_minus_def >= PACE_MARGIN:
        return "lead"
    if second_half and off_minus_def <= -PACE_MARGIN:
        return "trail"
    return "normal"


def parse_pbp(raw, season_types=("REG",)):
    """bytes of one pbp csv -> {game_id: game dict with ordered drive records}."""
    r = csv.reader(io.StringIO(raw.decode()))
    h = next(r)
    ix = {c: i for i, c in enumerate(h)}
    need = ["game_id", "home_team", "away_team", "season_type", "game_date", "qtr", "posteam",
            "fixed_drive", "fixed_drive_result", "game_seconds_remaining", "total_home_score",
            "total_away_score", "play_type", "yards_gained", "first_down", "kick_distance",
            "field_goal_result"]
    miss = [c for c in need if c not in ix]
    if miss:
        raise NoData("NO_DATA: pbp missing columns " + ",".join(miss))
    rows = defaultdict(list)
    meta = {}
    for row in r:
        if row[ix["season_type"]] not in season_types:
            continue
        g = row[ix["game_id"]]
        rows[g].append(row)
        meta.setdefault(g, (row[ix["home_team"]], row[ix["away_team"]], row[ix["game_date"]]))
    out = {}
    for g, rs in rows.items():
        home, away, date = meta[g]
        out[g] = _game_from_rows(g, home, away, date, rs, ix)
    return out


def _game_from_rows(g, home, away, date, rs, ix):
    drives, order = defaultdict(list), []
    for row in rs:
        d = row[ix["fixed_drive"]]
        if d == "":
            continue
        if d not in drives:
            order.append(d)
        drives[d].append(row)
    recs, prev = [], (0, 0)
    starts = []
    for d in order:
        dr = drives[d]
        pos = Counter(x[ix["posteam"]] for x in dr if x[ix["posteam"]]).most_common(1)
        if not pos:
            continue
        off = pos[0][0]
        last = dr[-1]
        end = (int(_num(last[ix["total_home_score"]])), int(_num(last[ix["total_away_score"]])))
        dh, da = end[0] - prev[0], end[1] - prev[1]
        first = dr[0]
        q0, qe = int(_num(first[ix["qtr"]])), int(_num(last[ix["qtr"]]))
        gsr = _num(first[ix["game_seconds_remaining"]])
        is_home = off == home
        diff0 = (prev[0] - prev[1]) * (1 if is_home else -1)
        half_left = gsr - 1800 if q0 <= 2 else (gsr if q0 <= 4 else 600)
        cat = RESULT_MAP.get(first[ix["fixed_drive_result"]], None)
        if cat is None:
            prev = end
            continue
        py = sum(_num(x[ix["yards_gained"]]) for x in dr if x[ix["play_type"]] == "pass")
        ry = sum(_num(x[ix["yards_gained"]]) for x in dr if x[ix["play_type"]] == "run")
        fd = sum(_num(x[ix["first_down"]]) for x in dr if x[ix["play_type"]] in ("pass", "run", "no_play"))
        fgs = [x for x in dr if x[ix["play_type"]] == "field_goal"]
        fg_dist = int(_num(fgs[-1][ix["kick_distance"]])) if fgs else 0
        fg_made = int(bool(fgs) and fgs[-1][ix["field_goal_result"]] == "made")
        punt = int(any(x[ix["play_type"]] == "punt" for x in dr))
        recs.append({"off": off, "cat": cat, "q_start": q0, "q_end": qe, "half_left": half_left,
                     "source_drive": (g, off, d),
                     "state": drive_state(half_left, diff0, q0 in (3, 4)),
                     "off_pts": dh if is_home else da, "def_pts": da if is_home else dh,
                     "pass_yds": py, "rush_yds": ry, "first_downs": fd, "fg_dist": fg_dist,
                     "fg_made": fg_made, "punt": punt, "gsr": gsr})
        starts.append(gsr)
        prev = end
    for i, rec in enumerate(recs):
        nxt = recs[i + 1] if i + 1 < len(recs) else None
        if nxt is not None and _period_half(nxt["q_start"]) == _period_half(rec["q_start"]):
            rec["elapsed"] = max(0.0, rec["gsr"] - nxt["gsr"])
        else:
            rec["elapsed"] = max(0.0, rec["half_left"])
    return {"game_id": g, "home": home, "away": away, "date": date, "season": int(g[:4]),
            "drives": recs, "neutral": False}


def _period_half(q):
    return 1 if q <= 2 else (2 if q <= 4 else 3)


def actual_outcome(game):
    """Observed per-game outcome in the same record layout as a simulation."""
    o = blank_outcome()
    t = {game["home"]: 0, game["away"]: 1}
    first = None
    for d in game["drives"]:
        k = t.get(d["off"])
        if k is None:
            continue
        q = min(d["q_end"], 5) - 1
        o["pts"][k][q] += d["off_pts"]
        o["pts"][1 - k][q] += d["def_pts"]
        _count_tds(o, k, d["off_pts"], d["def_pts"])
        _add_stats(o, k, d["cat"], d["pass_yds"], d["rush_yds"], d["first_downs"], d["punt"],
                   d["fg_dist"] if d["cat"] == "FG" else 0, d["fg_made"])
        if first is None and (d["off_pts"] > 0 or d["def_pts"] > 0):
            first = _first_event(k, d["cat"], d["off_pts"], d["def_pts"])
        if d["off_pts"] or d["def_pts"]:
            o["path"].append((sum(o["pts"][0]), sum(o["pts"][1])))
    o["first"] = first
    o["ot"] = any(d["q_start"] == 5 for d in game["drives"])
    return o


# ---------------------------------------------------------------- outcome record
def blank_outcome():
    return {"pts": [[0] * 5, [0] * 5], "pass_yds": [0, 0], "rush_yds": [0, 0], "first_downs": [0, 0],
            "turnovers": [0, 0], "fga": [0, 0], "fgm": [0, 0], "fg_long": [0, 0], "punts": [0, 0],
            "path": [], "first": None, "ot": False, "tds": [0, 0], "opp_tds": [0, 0], "first_td": None}


def _count_tds(o, k, off_pts, def_pts):
    """TDs credited to the scoring team; opp_tds = defensive/return TDs (scored by the non-offense)."""
    if off_pts >= 6:
        o["tds"][k] += 1
        if o["first_td"] is None:
            o["first_td"] = k
    if def_pts >= 6:
        if o["first_td"] is None:
            o["first_td"] = 1 - k
        o["tds"][1 - k] += 1
        o["opp_tds"][1 - k] += 1


def _add_stats(o, k, cat, py, ry, fd, punt, fg_dist, fg_made):
    o["pass_yds"][k] += py
    o["rush_yds"][k] += ry
    o["first_downs"][k] += fd
    o["punts"][k] += punt
    if cat in ("TO", "OPPTD"):
        o["turnovers"][k] += 1
    if cat == "FG" and fg_dist:
        o["fga"][k] += 1
        if fg_made:
            o["fgm"][k] += 1
            o["fg_long"][k] = max(o["fg_long"][k], fg_dist)


def _first_event(k, cat, off_pts, def_pts):
    if off_pts > 0:
        return (k, "TD" if off_pts >= 6 else ("FG" if off_pts == 3 else "SAFETY"))
    return (1 - k, "SAFETY" if def_pts == 2 else "TD")


# ---------------------------------------------------------------- walk-forward engine
class Engine:
    """Accumulates drives of finished games; context() uses only what was added before."""

    def __init__(self, params=None):
        self.p = dict(DEFAULT, **(params or {}))
        self.off = defaultdict(lambda: defaultdict(Counter))   # season -> team -> cat counts (normal state)
        self.dfn = defaultdict(lambda: defaultdict(Counter))
        self.lg = defaultdict(lambda: defaultdict(Counter))    # season -> state -> cat counts
        self.home_c = Counter()
        self.away_c = Counter()
        self.pool = defaultdict(list)                          # cat -> drive records (normal state)
        self.team_pool = defaultdict(lambda: defaultdict(list))
        self.eoh_pool = defaultdict(list)                      # cat -> drive records (end-of-half state)
        self.el_pool = defaultdict(list)                       # (cat, state) -> elapsed seconds
        self.fg_bins = defaultdict(lambda: [0, 0])             # 5-yd bin -> [made, att]
        self.last_date = ""
        self.n_games = 0

    def add_game(self, game):
        if game["date"] < self.last_date:
            raise ValueError("games must be added in date order")
        self.last_date = game["date"]
        s = game["season"]
        for d in game["drives"]:
            st, c = d["state"], d["cat"]
            self.lg[s][st][c] += 1
            self.el_pool[(c, st)].append(d["elapsed"])
            if c == "FG" and d["fg_dist"]:
                b = self.fg_bins[d["fg_dist"] // 5]
                b[0] += d["fg_made"]
                b[1] += 1
            if st == "eoh":
                self.eoh_pool[c].append(d)
                continue
            o = d["off"]
            dfn = game["away"] if o == game["home"] else game["home"]
            self.off[s][o][c] += 1
            self.dfn[s][dfn][c] += 1
            if not game["neutral"]:
                (self.home_c if o == game["home"] else self.away_c)[c] += 1
            self.pool[c].append(d)
            self.team_pool[o][c].append(d)
        self.n_games += 1

    def _w(self, season, src):
        out = Counter()
        for s, cnt in src.items():
            if s > season:
                continue
            w = self.p["season_decay"] ** (season - s)
            for c, v in cnt.items():
                out[c] += w * v
        return out

    def rates(self, home, away, neutral, season):
        """Normal-state drive-outcome probabilities for (home offense, away offense)."""
        lg = self._w(season, {s: self.lg[s]["normal"] + self.lg[s]["lead"] + self.lg[s]["trail"]
                              for s in self.lg})
        n = sum(lg[c] for c in NORMAL_CATS)
        if n <= 0:
            raise NoData("NO_DATA: engine has no prior drives")
        base = {c: (lg[c] + 0.5) / (n + 0.5 * len(NORMAL_CATS)) for c in NORMAL_CATS}
        m = self.p["shrink_m"]
        nh, na = sum(self.home_c.values()) or 1, sum(self.away_c.values()) or 1
        hf = {c: ((self.home_c[c] + 1) / nh) / ((self.home_c[c] + self.away_c[c] + 2) / (nh + na))
              for c in NORMAL_CATS}
        af = {c: ((self.away_c[c] + 1) / na) / ((self.home_c[c] + self.away_c[c] + 2) / (nh + na))
              for c in NORMAL_CATS}

        def team_rate(src, team):
            cnt = self._w(season, {s: src[s][team] for s in src if team in src[s]})
            tn = sum(cnt[c] for c in NORMAL_CATS)
            return {c: (cnt[c] + m * base[c]) / (tn + m) for c in NORMAL_CATS}

        out = {}
        for o, d, f in ((home, away, hf), (away, home, af)):
            ro, rd = team_rate(self.off, o), team_rate(self.dfn, d)
            raw = {c: ro[c] * rd[c] / base[c] * (1.0 if neutral else f[c]) for c in NORMAL_CATS}
            z = sum(raw.values())
            out[o] = {c: raw[c] / z for c in NORMAL_CATS}
        return out, base

    def context(self, home, away, neutral, season):
        rates, base = self.rates(home, away, neutral, season)
        win = int(self.p["recent_window"])
        lgs = {st: self._w(season, {s: self.lg[s][st] for s in self.lg}) for st in STATES}
        mult = {}
        for st in ("normal", "lead", "trail"):
            tot = sum(lgs[st][c] for c in NORMAL_CATS)
            mult[st] = {c: ((lgs[st][c] + 1) / (tot + len(NORMAL_CATS))) / base[c] for c in NORMAL_CATS}
        eoh = lgs["eoh"]
        etot = sum(eoh[c] for c in CATS)
        eoh_p = {c: (eoh[c] + 0.5) / (etot + 0.5 * len(CATS)) for c in CATS}
        table = {}
        for team in (home, away):
            for st in ("normal", "lead", "trail"):
                raw = {c: rates[team][c] * mult[st][c] for c in NORMAL_CATS}
                z = sum(raw.values())
                table[(team, st)] = _cum([(c, raw[c] / z) for c in NORMAL_CATS])
            table[(team, "eoh")] = _cum(list(eoh_p.items()))
        k = self.p["pool_k"]
        pools = {}
        for team in (home, away):
            for c in CATS:
                tp = self.team_pool[team][c][-win // 10:]
                lp = (self.pool[c] or self.pool["PUNT"])[-win:]
                pools[(team, c)] = (tp, lp, len(tp) / (len(tp) + k))
                pools[(team, c, "eoh")] = ([], self.eoh_pool[c][-win:] or lp, 0.0)
        el = {key: v[-win:] for key, v in self.el_pool.items() if v}
        fgp = {}
        for b in range(0, 15):
            made, att = self.fg_bins.get(b, [0, 0])
            prior = 1.0 / (1.0 + math.exp(-(6.3 - 0.115 * (b * 5 + 2))))  # weak prior, 2 pseudo-kicks
            fgp[b] = (made + 2 * prior) / (att + 2)
        return {"clock_scale": float(self.p.get("clock_scale", 1.0)), "home": home, "away": away, "table": table, "pools": pools, "elapsed": el,
                "fg_make": fgp, "rates": rates}


def _cum(items):
    acc, out = 0.0, []
    for c, p in items:
        acc += p
        out.append((acc, c))
    return out


def _draw(cum, u):
    for acc, c in cum:
        if u <= acc:
            return c
    return cum[-1][1]


# ---------------------------------------------------------------- simulation
def ot_rule(season):
    """Regular-season OT: 10-minute period, ties allowed. 2019-2024 modified sudden death
    (opening-possession TD ends it); from 2025 both teams get a possession."""
    return "both_possess" if season >= 2025 else "modified_sudden_death"


def game_seed(game_id, seed):
    return int(hashlib.sha256(f"{seed}:{game_id}".encode()).hexdigest()[:16], 16)


def simulate(ctx, n, seed, rule, *, trace_sources=False):
    """Optional shadow provenance; no new draws or probability changes."""
    rng = random.Random(seed)
    return [_sim_one(ctx, rng, rule, trace_sources=trace_sources) for _ in range(n)]


def _drive(ctx, rng, o, k, team, state, t_left):
    cat = _draw(ctx["table"][(team, state)], rng.random())
    tp, lp, w = ctx["pools"].get((team, cat, "eoh"), ctx["pools"][(team, cat)]) if state == "eoh" \
        else ctx["pools"][(team, cat)]
    src = tp if (tp and rng.random() < w) else lp
    rec = src[rng.randrange(len(src))] if src else None
    els = ctx["elapsed"].get((cat, state)) or ctx["elapsed"].get((cat, "normal")) or [150.0]
    raw_elapsed = els[rng.randrange(len(els))] * ctx.get("clock_scale", 1.0)
    el = min(raw_elapsed, t_left)
    off_pts = def_pts = 0
    fg_dist, fg_made = 0, 0
    if cat == "FG":
        fg_dist = rec["fg_dist"] if rec and rec["fg_dist"] else 40
        fg_made = int(rng.random() < ctx["fg_make"].get(min(fg_dist // 5, 14), 0.5))
        off_pts = 3 * fg_made
    elif cat == "SAFETY":
        def_pts = 2
    elif cat == "EOH":
        pass
    elif rec is not None:
        off_pts, def_pts = rec["off_pts"], rec["def_pts"]
        if cat == "TD" and off_pts < 6:
            off_pts = 7
        if cat == "OPPTD" and def_pts < 6:
            def_pts = 7
    if "drive_source_trace" in o:
        o["drive_source_trace"].append({
            "source": rec.get("source_drive") if rec else None,
            "team_index": k, "clock_clipped": raw_elapsed > t_left,
            "clock_available": t_left, "effective_elapsed": min(max(el, 1.0), t_left),
            "category": cat, "offense_points": off_pts, "opponent_points": def_pts,
        })
    py = rec["pass_yds"] if rec else 0
    ry = rec["rush_yds"] if rec else 0
    fd = rec["first_downs"] if rec else 0
    _add_stats(o, k, cat, py, ry, fd, int(cat == "PUNT"), fg_dist, fg_made)
    return cat, off_pts, def_pts, el


def _sim_one(ctx, rng, rule, *, trace_sources=False):
    o = blank_outcome()
    if trace_sources:
        o["drive_source_trace"] = []
    teams = (ctx["home"], ctx["away"])
    recv = 0 if rng.random() < 0.5 else 1

    def score(k, q, off_pts, def_pts, cat):
        if off_pts or def_pts:
            if o["first"] is None:
                o["first"] = _first_event(k, cat, off_pts, def_pts)
            o["pts"][k][q] += off_pts
            o["pts"][1 - k][q] += def_pts
            _count_tds(o, k, off_pts, def_pts)
            o["path"].append((sum(o["pts"][0]), sum(o["pts"][1])))

    def nxt(k, cat, def_pts):
        return k if (def_pts > 0 and cat != "SAFETY") else 1 - k

    for half in (0, 1):
        t, k = 1800.0, (recv if half == 0 else 1 - recv)
        while t > 0:
            diff = sum(o["pts"][k]) - sum(o["pts"][1 - k])
            st = drive_state(t, diff, half == 1)
            cat, op, dp, el = _drive(ctx, rng, o, k, teams[k], st, t)
            el = max(el, 1.0)
            end_elapsed = 1800 - t + el
            q = half * 2 + (1 if end_elapsed > 900 else 0)
            score(k, q, op, dp, cat)
            t -= el
            k = nxt(k, cat, dp)
    if sum(o["pts"][0]) == sum(o["pts"][1]):
        o["ot"] = True
        t, k, poss = 600.0, (0 if rng.random() < 0.5 else 1), 0
        while t > 0:
            st = "eoh" if t <= EOH_SECONDS else "normal"
            cat, op, dp, el = _drive(ctx, rng, o, k, teams[k], st, t)
            score(k, 4, op, dp, cat)
            t -= max(el, 1.0)
            h, a = sum(o["pts"][0]), sum(o["pts"][1])
            if dp > 0:
                break
            if poss == 0 and rule == "modified_sudden_death" and op >= 6:
                break
            if poss >= 1 and h != a:
                break
            poss += 1
            k = nxt(k, cat, dp)
    return o


# ---------------------------------------------------------------- pricing
def period_points(o, k, period, ot_in_2h=True):
    p = o["pts"][k]
    if period == "FG":
        return sum(p)
    if period == "REG":
        return sum(p[:4])
    if period == "1H":
        return p[0] + p[1]
    if period == "2H":
        return p[2] + p[3] + (p[4] if ot_in_2h else 0)
    if period == "Q4":   # DK football: OT counts toward the 4th quarter and 2nd half
        return p[3] + (p[4] if ot_in_2h else 0)
    if period in ("Q1", "Q2", "Q3"):
        return p[int(period[1]) - 1]
    raise KeyError(period)


def _ou(vals, line):
    n = len(vals)
    over = sum(1 for v in vals if v > line) / n
    push = sum(1 for v in vals if v == line) / n
    return {"over": over, "under": 1 - over - push, "push": push}


NO_MODEL = {
    "player": "NO_MODEL: D2 is a team/game simulator; player props belong to U1/P2S",
    "period_scoring_specials": "NO_MODEL: not implemented in D2",
}

PERIODS = ("FG", "REG", "1H", "2H", "Q1", "Q2", "Q3", "Q4")


def price(sims, market, **kw):
    """Model probability for one market at a supplied line. sims: list of outcomes (home index 0).

    Returns a dict of probabilities, or {"status": "NO_MODEL", "reason": ...}.
    `side` is "home" or "away"; spread lines are from that side's perspective (e.g. -2.5)."""
    if not sims:
        return {"status": "NO_DATA", "reason": "NO_DATA: no simulations"}
    if market in NO_MODEL:
        return {"status": "NO_MODEL", "reason": NO_MODEL[market]}
    per = kw.get("period", "FG")
    if per not in PERIODS:
        return {"status": "NO_MODEL", "reason": f"NO_MODEL: unknown period {per}"}
    ot2 = kw.get("ot_in_2h", True)
    k = {"home": 0, "away": 1, "game": 0}.get(kw.get("side", "home"))
    if k is None:
        return {"status": "NO_MODEL", "reason": "NO_MODEL: side must be home or away"}
    n = len(sims)

    def m(o):
        return period_points(o, k, per, ot2) - period_points(o, 1 - k, per, ot2)

    if market == "spread":
        line = kw["line"]
        cover = sum(1 for o in sims if m(o) + line > 0) / n
        push = sum(1 for o in sims if m(o) + line == 0) / n
        return {"cover": cover, "push": push, "lose": 1 - cover - push}
    if market == "moneyline":
        w = sum(1 for o in sims if m(o) > 0) / n
        t = sum(1 for o in sims if m(o) == 0) / n
        return {"win": w, "tie": t, "lose": 1 - w - t}
    if market == "three_way":
        w = sum(1 for o in sims if m(o) > 0) / n
        t = sum(1 for o in sims if m(o) == 0) / n
        return {"win": w, "draw": t, "lose": 1 - w - t}
    if market == "total":
        return _ou([period_points(o, 0, per, ot2) + period_points(o, 1, per, ot2) for o in sims], kw["line"])
    if market == "team_total":
        return _ou([period_points(o, k, per, ot2) for o in sims], kw["line"])
    if market == "winning_margin":
        lo, hi = kw["lo"], kw["hi"]
        return {"p": sum(1 for o in sims if lo <= m(o) <= hi) / n}
    if market == "odd_even":
        odd = sum(1 for o in sims if (sum(o["pts"][0]) + sum(o["pts"][1])) % 2) / n
        return {"odd": odd, "even": 1 - odd}
    if market == "reach_x":
        x, both = kw["points"], kw.get("mode") == "both"
        f = (lambda h, a: h >= x and a >= x) if both else (lambda h, a: h >= x or a >= x)
        y = sum(1 for o in sims if f(sum(o["pts"][0]), sum(o["pts"][1]))) / n
        return {"yes": y, "no": 1 - y}
    if market == "halftime_fulltime":
        def res(h, a):
            return "home" if h > a else ("away" if a > h else "tie")
        c = Counter(f"{res(period_points(o, 0, '1H'), period_points(o, 1, '1H'))}/"
                    f"{res(sum(o['pts'][0]), sum(o['pts'][1]))}" for o in sims)
        return {f"{x}/{y}": c[f"{x}/{y}"] / n for x in ("home", "tie", "away") for y in ("home", "tie", "away")}
    if market == "both_halves":
        def hm(o, h):
            return period_points(o, k, h, ot2) - period_points(o, 1 - k, h, ot2)
        if kw.get("mode") == "cover":
            l1, l2 = kw["h1_line"], kw["h2_line"]
            y = sum(1 for o in sims if hm(o, "1H") + l1 > 0 and hm(o, "2H") + l2 > 0) / n
        else:
            y = sum(1 for o in sims if hm(o, "1H") > 0 and hm(o, "2H") > 0) / n
        return {"yes": y, "no": 1 - y}
    if market == "exact_score":
        y = sum(1 for o in sims if sum(o["pts"][0]) == kw["home"] and sum(o["pts"][1]) == kw["away"]) / n
        return {"yes": y, "no": 1 - y}
    if market == "highest_scoring_half":
        h1 = [period_points(o, 0, "1H") + period_points(o, 1, "1H") for o in sims]
        h2 = [period_points(o, 0, "2H", ot2) + period_points(o, 1, "2H", ot2) for o in sims]
        a = sum(1 for x, y in zip(h1, h2) if x > y) / n
        b = sum(1 for x, y in zip(h1, h2) if y > x) / n
        return {"1H": a, "2H": b, "tie": 1 - a - b}
    if market == "highest_scoring_quarter":
        c = Counter()
        for o in sims:
            qs = [o["pts"][0][i] + o["pts"][1][i] for i in range(4)]
            mx = max(qs)
            c["tie" if qs.count(mx) > 1 else f"Q{qs.index(mx) + 1}"] += 1
        return {x: c[x] / n for x in ("Q1", "Q2", "Q3", "Q4", "tie")}
    if market == "overtime":
        y = sum(1 for o in sims if o["ot"]) / n
        return {"yes": y, "no": 1 - y}
    if market == "race_to":
        x = kw["points"]
        c = Counter()
        for o in sims:
            who = "neither"
            for h, a in o["path"]:
                if h >= x or a >= x:
                    who = "home" if h >= x else "away"
                    break
            c[who] += 1
        return {w: c[w] / n for w in ("home", "away", "neither")}
    if market == "first_score_team":
        c = Counter(("home", "away")[o["first"][0]] if o["first"] else "none" for o in sims)
        return {w: c[w] / n for w in ("home", "away", "none")}
    if market == "first_td_team":
        c = Counter(("home", "away")[o["first_td"]] if o.get("first_td") is not None else "none" for o in sims)
        return {w: c[w] / n for w in ("home", "away", "none")}
    if market == "first_score_method":
        c = Counter(o["first"][1] if o["first"] else "none" for o in sims)
        return {w: c[w] / n for w in ("TD", "FG", "SAFETY", "none")}
    stat = {"team_yards": lambda o, j: o["pass_yds"][j] + o["rush_yds"][j],
            "team_pass_yards": lambda o, j: o["pass_yds"][j],
            "team_rush_yards": lambda o, j: o["rush_yds"][j],
            "turnovers": lambda o, j: o["turnovers"][j],
            "fg_made": lambda o, j: o["fgm"][j],
            "longest_fg": lambda o, j: o["fg_long"][j],
            "punts": lambda o, j: o["punts"][j],
            "first_downs": lambda o, j: o["first_downs"][j],
            "team_touchdowns": lambda o, j: o["tds"][j],
            "defensive_touchdowns": lambda o, j: o["opp_tds"][j]}.get(market)
    if stat is not None:
        if per != "FG":
            return {"status": "NO_MODEL", "reason": f"NO_MODEL: {market} priced full game only"}
        if kw.get("side") == "game" or kw.get("game"):
            if market == "longest_fg":
                vals = [max(stat(o, 0), stat(o, 1)) for o in sims]
            else:
                vals = [stat(o, 0) + stat(o, 1) for o in sims]
        else:
            vals = [stat(o, k) for o in sims]
        return _ou(vals, kw["line"])
    return {"status": "NO_MODEL", "reason": f"NO_MODEL: market {market} not supported by D2"}


# registry (section, family) -> D2 market key or NO_MODEL reason key
REGISTRY_MAP = {
    ("game", "Moneyline"): "moneyline", ("game", "Point spread"): "spread",
    ("game", "Alternate spreads"): "spread", ("game", "Game total"): "total",
    ("game", "Alternate game totals"): "total", ("game", "Team totals"): "team_total",
    ("game", "Alternate team totals"): "team_total", ("game", "Winning margin"): "winning_margin",
    ("game", "Exact score"): "exact_score", ("game", "Regulation three-way result"): "three_way",
    ("game", "Odd/even scoring"): "odd_even", ("game", "Highest-scoring half"): "highest_scoring_half",
    ("game", "Highest-scoring quarter"): "highest_scoring_quarter", ("game", "Overtime yes/no"): "overtime",
    ("game", "Either team to reach X points"): "reach_x", ("game", "Both teams to reach X points"): "reach_x",
    ("game", "Race to X points"): "race_to", ("game", "Halftime/full-time result"): "halftime_fulltime",
    ("game", "Team to win both halves"): "both_halves", ("game", "Spread coverage in both halves"): "both_halves",
    ("period (halves, quarters)", "Moneyline"): "moneyline",
    ("period (halves, quarters)", "Three-way winner"): "three_way",
    ("period (halves, quarters)", "Spread"): "spread", ("period (halves, quarters)", "Alternate spread"): "spread",
    ("period (halves, quarters)", "Total"): "total", ("period (halves, quarters)", "Alternate total"): "total",
    ("period (halves, quarters)", "Team totals"): "team_total",
    ("period (halves, quarters)", "Alternate team totals"): "team_total",
    ("period (halves, quarters)", "Winning margin"): "winning_margin",
    ("period (halves, quarters)", "Scoring specials"): "period_scoring_specials",
    ("period (halves, quarters)", "Player period props"): "player",
}


# ---------------------------------------------------------------- warehouse loading
def load_games(wh, freeze_utc, seasons):
    sch = WH.as_of(wh, "schedules", freeze_utc)
    if sch is None:
        raise NoData("NO_DATA: schedules")
    srows = {r["game_id"]: r for r in csv.DictReader(io.StringIO(sch[1].decode()))}
    games = {}
    for s in seasons:
        got = WH.as_of(wh, f"pbp_{s}", freeze_utc)
        if got is None:
            raise NoData(f"NO_DATA: pbp_{s} has no capture before {freeze_utc}")
        for g, gm in parse_pbp(got[1]).items():
            sr = srows.get(g)
            gm["neutral"] = bool(sr and sr.get("location") == "Neutral")
            gm["final"] = (int(sr["home_score"]), int(sr["away_score"])) if sr and sr.get("home_score") else None
            games[g] = gm
    return sorted(games.values(), key=lambda x: (x["date"], x["game_id"]))
