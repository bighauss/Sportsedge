"""CBB player-prop engine from point-in-time ESPN participation. PAPER / 0u / NON_COUNTED. Research only.

Owner priority #57 c7439380846; source spec #57 c7438441397 (Stream 2). Preregistration: PREREGISTRATION.md
in this folder. Nothing here is adopted; nothing selects a delivered pick.

Source: ESPN men's college basketball player box scores (per-player MIN/PTS/REB/AST/3PM, starter and DNP flags,
stable athlete_id), via the free sportsdataverse ESPN mirror; sha256 of the file is recorded on every output.
POINT-IN-TIME: a slate dated D (Central) uses only box rows with game_date < D. Same-day games are never read.

Projection (constants fixed in PREREGISTRATION.md before any capture was graded):
  minutes  = W_LAST5 * mean(last 5 games played) + (1 - W_LAST5) * season mean, players with >= MIN_GAMES played.
             A player absent from (or DNP in) his team's most recent game is AVAILABILITY_UNCERTAIN: not priced
             (no free CBB injury feed exists; this is the named missing input).
  rate     = per-minute season rate, shrunk to the league per-minute rate with K_MIN[stat] minutes of prior.
  mean     = minutes * rate                                             -> arm U (unreconciled)
  reconcile (arm R, only with a pre-tip Torvik snapshot): points scaled so the team's projected-player sum equals
             the consumer r1 team projection; rebounds/assists/3PM scaled by r1 game possessions / the team's adj
             tempo. Without a snapshot arm R is NOT_AVAILABLE_NO_PIT_SNAPSHOT (stated on every row).
  P(stat >= k) from a negative binomial with variance PHI[stat] * mean (Poisson if PHI <= 1).
DK CBB prop ladders are milestones ("15+"): the event is stat >= ceil(line).
"""
import hashlib, math, re, sys, unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "engine", ROOT / "research" / "torvik_pace_forward"):
    sys.path.insert(0, str(p))
from sportsedge_v5 import implied, payout  # noqa: E402 (frozen, read-only)

BASE = ("points", "rebounds", "assists", "three_point_field_goals_made")
# Selected on the Nov 15-29 development window ONLY (18-variant grid, results/dev_grid_20261129.json),
# frozen before any prop capture was priced. Minutes are NOT rescaled to 200: it raised MAE on every stat.
W_LAST5, MIN_GAMES = 0.6, 3
K_MIN = {"points": 50.0, "rebounds": 50.0, "assists": 50.0, "three_point_field_goals_made": 0.0}
MARKETS = {"points": ("points",), "rebounds": ("rebounds",), "assists": ("assists",),
           "3-pointersmade": ("three_point_field_goals_made",), "threes": ("three_point_field_goals_made",),
           "pts+reb": ("points", "rebounds"), "pts+ast": ("points", "assists"), "reb+ast": ("rebounds", "assists"),
           "pts+reb+ast": ("points", "rebounds", "assists")}
# Frozen from the November walk-forward (walkforward.py, window ending 2026-11-29); see PREREGISTRATION.md.


def market_key(m):
    return MARKETS.get(re.sub(r"\s+", "", (m or "").lower()))


def pname(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()  # "Amaël" -> "Amael"
    s = re.sub(r"[^a-z ]", "", s.lower().replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def _prefix_match(a, b):
    a, b = pname(a).split(), pname(b).split()
    if len(a) < 2 or len(b) < 2 or a[-1] != b[-1] or min(len(a[0]), len(b[0])) < 3:
        return False
    return a[0].startswith(b[0]) or b[0].startswith(a[0])


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def history(box, before):
    """Box rows strictly before slate date `before` (datetime.date)."""
    return box[box.game_date < before]


def league_rates(h):
    played = h[(~h.did_not_play.astype(bool)) & (h.minutes > 0)]
    m = played.minutes.sum()
    return {s: played[s].sum() / m for s in BASE}


def team_state(h, team_id, league):
    """Per-player PIT state for one team: projected minutes and per-minute rates (before reconciliation)."""
    t = h[h.team_id == team_id]
    if t.empty:
        return None, "TEAM_NO_PIT_HISTORY"
    last_gid = t.sort_values("game_date_time").game_id.iloc[-1]
    in_last = t[t.game_id == last_gid]
    available = set(in_last[(~in_last.did_not_play.astype(bool)) & (in_last.minutes > 0)].athlete_id)
    out = {}
    for aid, g in t.groupby("athlete_id"):
        g = g.sort_values("game_date_time")
        played = g[(~g.did_not_play.astype(bool)) & (g.minutes > 0)]
        rec = dict(athlete_id=int(aid), name=g.athlete_display_name.iloc[-1], games=len(played))
        if len(played) < MIN_GAMES:
            rec.update(minutes=0.0, status="FEWER_THAN_MIN_GAMES")
        elif aid not in available:
            rec.update(minutes=0.0, status="AVAILABILITY_UNCERTAIN_NOT_IN_LAST_TEAM_GAME")
        else:
            rec.update(minutes=W_LAST5 * played.minutes.tail(5).mean() + (1 - W_LAST5) * played.minutes.mean(),
                       status="OK")
        mins = played.minutes.sum()
        rec["rate"] = {s: (played[s].sum() + K_MIN[s] * league[s]) / (mins + K_MIN[s]) if mins + K_MIN[s] > 0
                       else league[s] for s in BASE}
        rec["mean"] = {s: rec["minutes"] * rec["rate"][s] for s in BASE}
        out[int(aid)] = rec
    if not any(r["status"] == "OK" for r in out.values()):
        return None, "TEAM_NO_AVAILABLE_ROTATION"
    return out, None


def reconcile(players, team_pts, pace_ratio):
    """Arm R: adds `mean_r` to every player (arm U `mean` is never changed). Returns the points scale factor."""
    s = sum(r["mean"]["points"] for r in players.values() if r["status"] == "OK")
    k = team_pts / s
    for r in players.values():
        r["mean_r"] = {st: r["mean"][st] * (k if st == "points" else pace_ratio) for st in BASE}
    return k


def _nb_sf(mu, phi, k):
    """P(X >= k), X ~ NB(mean mu, var phi*mu); Poisson if phi <= 1."""
    if k <= 0:
        return 1.0
    if mu <= 0:
        return 0.0
    if phi <= 1.0 + 1e-9:
        logp = lambda x: -mu + x * math.log(mu) - math.lgamma(x + 1)
    else:
        r, q = mu / (phi - 1.0), 1.0 / phi
        logp = lambda x: (math.lgamma(x + r) - math.lgamma(r) - math.lgamma(x + 1) + r * math.log(q)
                          + x * math.log(1 - q))
    return max(0.0, min(1.0, 1.0 - sum(math.exp(logp(x)) for x in range(int(k)))))


def prob_at_least(mean_by_stat, stats, k, phi):
    mu = sum(mean_by_stat[s] for s in stats)
    key = "+".join(stats)
    return _nb_sf(mu, phi.get(key, phi.get(stats[0])), k), mu


def milestone(line):
    """DK milestone ladder: '15+' or '15' -> 15; a half line 14.5 -> 15 (over = at least 15)."""
    x = float(str(line).replace("+", "").strip())
    return int(math.ceil(x - 1e-9)) if x != int(x) else int(x)


def price_row(r, players_by_team, game_teams, phi, recon):
    """One captured prop row -> priced record (or a NO_MODEL / NO_PRICE reason). Never imputes."""
    stats = market_key(r["market"])
    base = dict(player=r["player"], team=r["team"], game=r["game"], market=r["market"], line=r["line"],
                over_price=r["over_price"], under_price=r["under_price"], capture_time_ct=r["capture_time_ct"])
    if stats is None:
        return dict(base, status="NO_MODEL", reason="MARKET_NOT_MODELLED")
    try:
        k = milestone(r["line"])
        op = float(r["over_price"]) if r["over_price"].strip() else None
    except ValueError:
        return dict(base, status="NO_PRICE", reason="UNPARSEABLE_LINE_OR_PRICE")
    cands = [(tid, p) for tid in game_teams if players_by_team.get(tid)
             for p in players_by_team[tid].values() if pname(p["name"]) == pname(r["player"])]
    if not cands:  # "Dezdrick Lindsay" vs ESPN "Dez Lindsay": same last name, first-name prefix, unique in the game
        cands = [(tid, p) for tid in game_teams if players_by_team.get(tid)
                 for p in players_by_team[tid].values() if _prefix_match(p["name"], r["player"])]
    if len(cands) != 1:
        return dict(base, status="NO_MODEL", reason="PLAYER_NOT_MATCHED" if not cands else "PLAYER_AMBIGUOUS")
    tid, p = cands[0]
    base.update(athlete_id=p["athlete_id"], espn_team_id=int(tid), games_pit=p["games"],
                points_scale_r=recon.get(tid))
    if p["status"] != "OK":
        return dict(base, status="NO_MODEL", reason=p["status"])
    prob, mu = prob_at_least(p["mean"], stats, k, phi)
    base.update(milestone=k, proj_minutes=round(p["minutes"], 2), proj_mean=round(mu, 3), p_model=round(prob, 5))
    if "mean_r" in p:
        pr, mur = prob_at_least(p["mean_r"], stats, k, phi)
        base.update(proj_mean_r=round(mur, 3), p_model_r=round(pr, 5))
    else:
        base.update(p_model_r=None, arm_r="NOT_AVAILABLE_NO_PIT_SNAPSHOT")
    if op is None:
        return dict(base, status="NO_PRICE", reason="NO_OVER_PRICE")
    two = bool(r["under_price"].strip())
    base.update(p_market_vig=round(implied(op), 5), ev_model=round(prob * payout(op) - (1 - prob), 5),
                market_basis="TWO_SIDED" if two else "ONE_SIDED_VIG_INCLUDED_NO_DEVIG")
    return dict(base, status="PRICED")
