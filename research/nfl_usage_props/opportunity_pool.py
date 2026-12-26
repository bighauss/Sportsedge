"""Research-only U1 opportunity pooling. Not connected to card pricing.

The caller must authenticate the complete pregame club roster and inactives for
one fixture, and use receipt-bound prior box scores. No price input, adjustment
to the frozen U1 model, or automatic clearance of a QB/injury hold.
"""
from collections import defaultdict
from math import fsum, isclose, isfinite
import re

FIELDS = {"att": "t_att", "tgt": "t_att", "car": "t_car"}
ROLES = {"QB", "RB", "FB", "WR", "TE", "OTHER"}
GSIS = re.compile(r"[0-9]{2}-[0-9]{7}")


class PoolError(ValueError):
    pass


def volume(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0:
        raise PoolError("VOLUME_UNVERIFIED")
    return float(v)


def prior_shares(rows, *, team, target, decay):
    # One clock per team game. A player's absent weeks contribute zero to
    # that player's numerator, while still counting in the full team's pool.
    games = {}
    week_game = {}
    for r in rows:
        if r["team"] != team or (week := (int(r["season"]), int(r["week"]))) >= target:
            continue
        gid, pid = r["game_id"], r["pid"]
        if not gid or week_game.setdefault(week, gid) != gid:
            raise PoolError("TEAM_GAME_ID_UNVERIFIED")
        cap = {k: volume(r[key]) for k, key in FIELDS.items()}
        g = games.setdefault(gid, {"week": week, "cap": cap, "players": {}})
        if g["week"] != week or g["cap"] != cap:
            raise PoolError("TEAM_TOTAL_MISMATCH")
        if pid in g["players"]:
            raise PoolError("DUPLICATE_PLAYER_GAME")
        g["players"][pid] = {k: volume(r[k]) for k in FIELDS}
    if not games:
        raise PoolError("NO_TEAM_HISTORY")
    denom = dict.fromkeys(FIELDS, 0.0)
    nums = defaultdict(lambda: dict.fromkeys(FIELDS, 0.0))
    for i, game in enumerate(sorted(games.values(), key=lambda g: g["week"], reverse=True)):
        weight = decay ** i
        for k, total in game["cap"].items():
            supplied = fsum(player[k] for player in game["players"].values())
            if supplied > total and not isclose(supplied, total, rel_tol=1e-10, abs_tol=1e-10):
                raise PoolError("TEAM_TOTAL_EXCEEDED")
            denom[k] += weight * total
        for pid, opportunity in game["players"].items():
            if not isinstance(pid, str) or not GSIS.fullmatch(pid):
                continue  # these opportunities stay in the residual
            for k in FIELDS:
                nums[pid][k] += weight * opportunity[k]
    return denom, nums, len(games)


def allocate(rows, *, team, target, roster_roles, inactive_ids, totals, decay):
    """Project car/att/tgt from one team pool and move only known inactive volume.

    totals are pregame team attempts, target opportunities and carries; target
    volume may be below attempts. Each returned player is roster-bound. Zero
    history is not a pricing signal: callers must also check supported_fields.
    """
    if not roster_roles or any(not isinstance(pid, str) or not GSIS.fullmatch(pid) or role not in ROLES
                               for pid, role in roster_roles.items()):
        raise PoolError("ROSTER_ID_UNVERIFIED")
    absent = set(inactive_ids)
    if absent - roster_roles.keys():
        raise PoolError("ROSTER_ID_UNVERIFIED")
    if any(roster_roles[p] == "QB" for p in absent):
        raise PoolError("QB_HOLD")
    if not isinstance(decay, (int, float)) or isinstance(decay, bool) or not 0 < decay <= 1:
        raise PoolError("DECAY_INVALID")
    if set(totals) != set(FIELDS):
        raise PoolError("TEAM_VOLUME_INCOMPLETE")
    totals = {k: volume(v) for k, v in totals.items()}
    if totals["tgt"] > totals["att"]:
        raise PoolError("TARGETS_EXCEED_ATTEMPTS")
    denom, nums, n_games = prior_shares(rows, team=team, target=target, decay=decay)
    if any(not denom[k] and totals[k] for k in FIELDS):
        raise PoolError("NO_OPPORTUNITY_HISTORY")
    players = {p: {k: (totals[k] * nums[p][k] / denom[k] if denom[k] else 0.0) for k in FIELDS}
               for p in sorted(roster_roles)}
    supported = {p: tuple(k for k in FIELDS if nums[p][k] > 0)
                 for p in players if p not in absent}
    residual = {k: totals[k] - fsum(v[k] for v in players.values()) for k in FIELDS}
    if any(v < -1e-8 for v in residual.values()):
        raise PoolError("TEAM_TOTAL_EXCEEDED")
    # A small negative residual can arise solely from division roundoff.
    residual = {k: max(0.0, v) for k, v in residual.items()}
    for role in sorted({roster_roles[p] for p in absent}):
        departing = sorted(p for p in absent if roster_roles[p] == role)
        active = sorted(p for p in players if p not in absent and roster_roles[p] == role)
        for k in FIELDS:
            shift = fsum(players[p][k] for p in departing)
            if not shift:
                continue
            if k == "att":
                raise PoolError("QB_HOLD")
            support = fsum(nums[p][k] for p in active)
            if not support or role == "OTHER":
                raise PoolError("NO_ELIGIBLE_ROLE_PEER")
            for p in active:
                players[p][k] += shift * nums[p][k] / support
            for p in departing:
                players[p][k] = 0.0
    for k, expected in totals.items():
        if not isclose(fsum(p[k] for p in players.values()) + residual[k], expected,
                       rel_tol=1e-10, abs_tol=1e-10):
            raise PoolError("CONSERVATION_FAILURE")
    return {"players": players, "residual": residual, "supported_fields": supported, "team_games": n_games}
