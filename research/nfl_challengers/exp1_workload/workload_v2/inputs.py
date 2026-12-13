"""Per-team-game input construction (PIT) for the challenger.

Builds, for one team in one game, everything the simulator needs:
the player universe with depth ranks and starter probabilities, and
each player's usage history split by CONTEMPORANEITY CONTEXT — the
repair for audit defect D1:

  * base window  — games played alongside the current configuration
    (for a non-RB1: games in which the current depth-chart RB1 was
    active; for the RB1 himself: his current uninterrupted stint).
    Spot-start games are EXCLUDED by construction, not down-weighted.
  * spot window  — games the player played while the current RB1 was
    inactive. These inform ONLY the "r1_out" role state.

Starter probabilities replicate the incumbent roles.py DESIGN tables
(_skill_pi / _qb_pi) so incumbent and challenger consume the same role
inputs; the design values are labeled as such in roles.py and are not
fitted parameters. One documented deviation: the schedule-QB listing
bump in _qb_pi is NOT applied — in a backtest the games.csv QB listing
records who actually started, so using it would leak the realized
starter into the input. Depth chart + injury report only.
"""
from __future__ import annotations

import numpy as np

from .data import PRIMARY_STAT, STARTER_MIN

WINDOW_GAMES = 8          # team games of history per player window
RECENCY_BASE = 0.88       # design value (incumbent roles.py), labeled
LEAD_GAP = {"RB": 0.12, "WR": 0.05, "TE": 0.08, "QB": 0.30}
LIMITED_SHARE = 0.12      # top player below this share = out/limited


def realized_state(data, season, week, team, group, top_pid):
    """The realized role state of a PAST team game, from realized
    shares of team volume: 'out' if the (current) top player was
    inactive/limited, 'lead' if his share beat the runner-up's by
    the group gap, else 'committee'. Used to class-match windows."""
    stat = PRIMARY_STAT[group]
    rows = data.team_week_rows(season, week, team)
    tot = data.team_stat_total.get((team, season, week, stat), 0.0)
    if tot <= 0:
        return "out"
    shares = {}
    for r in rows.itertuples(index=False):
        if r.position == group or (group == "RB" and r.position == "FB"):
            shares[r.player_id] = getattr(r, stat) / tot
    top_share = shares.get(top_pid, 0.0)
    second = max((s for pid, s in shares.items() if pid != top_pid),
                 default=0.0)
    if top_share < LIMITED_SHARE:
        return "out"
    if top_share - second >= LEAD_GAP[group]:
        return "lead"
    return "committee"


# ------------------------------------------------------- starter pi
def skill_pi(rank, slot_first, designation):
    """Incumbent _skill_pi design table (RB/WR/TE)."""
    if designation == "Out":
        return 0.0
    if rank is None:
        return None
    if slot_first:
        return 0.85
    if rank == 2:
        return 0.45
    if rank == 3:
        return 0.20
    return 0.05


def qb_pi(rank, designation, group_designations):
    """Incumbent _qb_pi design table minus the schedule-listing bump
    (see module docstring). group_designations: {pid: designation} for
    the QB group; rank1_out etc. derived from ranks."""
    if designation == "Out":
        return 0.0
    if rank is None:
        return None
    if rank == 1:
        return {"Questionable": 0.80, "Doubtful": 0.45}.get(designation,
                                                           0.95)
    r1_desig = group_designations.get(1)
    r2_out = group_designations.get(2) == "Out"
    if rank == 2:
        if r1_desig == "Out":
            return 0.85
        if r1_desig == "Doubtful":
            return 0.45
        if r1_desig == "Questionable":
            return 0.15
        return 0.04
    if rank == 3:
        if r1_desig == "Out" and r2_out:
            return 0.70
        if r1_desig == "Out":
            return 0.10
        return 0.01
    return 0.005


def role_state_of(pi):
    if pi is None:
        return "unknown"
    if pi >= 0.65:
        return "starter"
    if pi >= 0.30:
        return "uncertain"
    if pi >= 0.08:
        return "backup"
    return "deep"


# ------------------------------------------------------------ windows
def _player_team_games(data, pid, team, season, week):
    """Player's stat rows on `team` before the target game,
    chronological."""
    out = [r for r in data.player_games_before(pid, season, week)
           if r.team == team]
    return out


def build_team_inputs(data, season, week, team, group):
    """Assemble the simulator inputs for one (team, group, game).

    Returns dict with:
      players: list of dicts {pid, name, position, rank (chart),
        eff_rank (1..n after tie-breaking by trailing share),
        slot_first, designation, pi, role_state,
        base_counts, base_team_volume, base_games,
        spot_counts, spot_team_volume, spot_games,
        trend_share (or None), trend_flag}
      volume_mean: trailing team volume mean (last WINDOW_GAMES team
        games, PIT) for the group's primary stat
      top_pid: pid of the eff_rank-1 player
    """
    stat = PRIMARY_STAT[group]
    chart = data.depth_group(team, season, week, group)
    team_game_keys = data.team_games_before(team, season, week)
    recent_team_keys = team_game_keys[-WINDOW_GAMES:]

    # trailing shares for tie-breaking / universe discovery
    trail_share, trail_vol = {}, {}
    for (s, w) in recent_team_keys:
        rows = data.team_week_rows(s, w, team)
        tot = data.team_stat_total.get((team, s, w, stat), 0.0)
        for r in rows.itertuples(index=False):
            if r.position != group and not (group == "RB"
                                            and r.position == "FB"):
                continue
            v = getattr(r, stat)
            trail_vol[r.player_id] = trail_vol.get(r.player_id, 0.0) + v
            if tot > 0:
                trail_share[r.player_id] = (trail_share.get(r.player_id, 0.0)
                                            + v / tot)

    universe = set(chart)
    universe |= {pid for pid, v in trail_vol.items() if v > 0}
    # position lookup
    pos_of, name_of = {}, {}
    for pid in universe:
        rows = data.by_player.get(pid, [])
        if rows:
            pos_of[pid] = rows[-1].position
            name_of[pid] = rows[-1].player_name
    universe = {pid for pid in universe
                if pos_of.get(pid) in (group, "FB" if group == "RB"
                                       else group)}

    # effective rank: chart rank, ties broken by trailing share desc
    def sort_key(pid):
        info = chart.get(pid)
        rank = info["rank"] if info else 9
        return (rank, -trail_share.get(pid, 0.0), pid)

    ordered = sorted(universe, key=sort_key)
    eff_rank = {pid: i + 1 for i, pid in enumerate(ordered)}
    top_pid = ordered[0] if ordered else None

    # QB group designations by rank (for qb_pi)
    rank_desig = {}
    for pid in ordered:
        info = chart.get(pid)
        if info:
            rank_desig[info["rank"]] = data.designation_of(pid, season, week)

    # COMMON window game set for every player in the group: the
    # team's last WINDOW_GAMES games. A player with no stat row in
    # one of those games contributes 0 volume against the FULL team
    # total. This is load-bearing: with per-player game subsets, each
    # player's state-matched share is conditioned on a different
    # denominator set and the shares can sum above 1 on perfectly
    # clean data (the halt then fires spuriously). On a common set,
    # state-matched empirical shares sum to <= 1 by construction and
    # the over-claim halt means what it says.
    # Base (lead/committee) windows use the stint-trimmed key set;
    # the spot window keeps the FULL recent set — the starter's
    # absence games are exactly the D1 spot evidence, however stale,
    # and trimming them would leave the "starter out" state with no
    # evidence at all (the Seattle fixture: Wilson's seven spot
    # starts all predate Charbonnet's return).
    base_keys = list(recent_team_keys)
    trend_flag = False
    if top_pid is not None and base_keys:
        # Stint rule: if the top player missed a team game inside
        # the window and later returned, games up to the last missed
        # game are a stale configuration — drop them for everyone.
        appeared = []
        for k in base_keys:
            r = data.player_row(top_pid, k[0], k[1])
            appeared.append(r is not None and r.team == team)
        missed = [k for k, a in zip(base_keys, appeared) if not a]
        if missed and any(appeared[base_keys.index(missed[-1]):]):
            last_missed = max(missed)
            trimmed = [k for k in base_keys if k > last_missed]
            if trimmed:
                base_keys = trimmed
                trend_flag = True
    base_key_set = set(base_keys)
    state_of = {k: realized_state(data, k[0], k[1], team, group, top_pid)
                for k in recent_team_keys}

    players = []
    for pid in ordered:
        info = chart.get(pid)
        rank = info["rank"] if info else None
        slot_first = bool(info["slot_first"]) if info else False
        desig = data.designation_of(pid, season, week)
        if group == "QB":
            pi = qb_pi(rank, desig, rank_desig)
        else:
            pi = skill_pi(rank, slot_first, desig)
        if pi is None:
            # participation fallback (incumbent _participation_pi shape)
            past = _player_team_games(data, pid, team, season, week)
            if past:
                last = past[-1]
                sh = data.share.get((pid, int(last.season),
                                     int(last.week)), 0.0)
                pi = 0.80 if sh >= STARTER_MIN[group] else (
                    0.40 if sh >= 0.05 else 0.05)
            else:
                pi = 0.05

        # Class-matched windows over the COMMON game set: each past
        # game is labeled by the realized role state of THAT game
        # (relative to the current top player) and lands in exactly
        # one window.
        win = {st: [0.0, 0.0, 0] for st in ("lead", "committee", "out")}
        lead_series = []
        for (s, w) in recent_team_keys:
            st = state_of[(s, w)]
            if st != "out" and (s, w) not in base_key_set:
                continue        # stale-configuration game (stint rule)
            row = data.player_row(pid, s, w)
            vol = (float(getattr(row, stat))
                   if row is not None and row.team == team else 0.0)
            tv = data.team_stat_total.get((team, s, w, stat), 0.0)
            ago = data.weeks_between(team, s, w, season, week)
            wt = RECENCY_BASE ** ago
            if pid == top_pid and st == "out":
                continue        # his absence games inform nothing
            win[st][0] += wt * vol
            win[st][1] += wt * tv
            win[st][2] += 1
            if st == "lead" and tv > 0:
                lead_series.append(vol / tv)

        # Ramp/trend projection on the top player's lead-state series
        trend_share = None
        if pid == top_pid and len(lead_series) >= 3:
            x = np.arange(len(lead_series), dtype=float)
            y = np.array(lead_series)
            slope = float(np.polyfit(x, y, 1)[0])
            if slope > 0.015:
                trend_share = float(np.clip(y[-1] + slope, 0.05, 0.80))
                trend_flag = True

        lead_c, lead_tv, lead_g = win["lead"]
        comm_c, comm_tv, comm_g = win["committee"]
        spot_c, spot_tv, spot_g = win["out"]
        spot_share = (spot_c / spot_tv) if spot_tv > 0 else 0.0
        players.append({
            "pid": pid, "name": name_of.get(pid, pid),
            "position": pos_of.get(pid, group),
            "rank": rank, "eff_rank": eff_rank[pid],
            "slot_first": slot_first, "designation": desig,
            "pi": float(pi), "role_state": role_state_of(pi),
            "lead_counts": float(lead_c), "lead_team_volume": float(lead_tv),
            "lead_games": int(lead_g),
            "comm_counts": float(comm_c), "comm_team_volume": float(comm_tv),
            "comm_games": int(comm_g),
            "base_counts": float(lead_c + comm_c),
            "base_team_volume": float(lead_tv + comm_tv),
            "base_games": int(lead_g + comm_g),
            "spot_counts": float(spot_c), "spot_team_volume": float(spot_tv),
            "spot_games": int(spot_g),
            "proven_spot": bool(spot_g >= 3 and spot_share >= 0.30),
            "trend_share": trend_share,
            "trend_flag": bool(trend_flag and pid == top_pid),
        })

    vols = [data.team_stat_total.get((team, s, w, stat), 0.0)
            for (s, w) in recent_team_keys]
    volume_mean = float(np.mean(vols)) if vols else 0.0
    prev_state = None
    if team_game_keys and top_pid is not None:
        ls, lw = team_game_keys[-1]
        prev_state = realized_state(data, ls, lw, team, group, top_pid)
    return {"team": team, "group": group, "stat": stat,
            "season": season, "week": week, "players": players,
            "volume_mean": volume_mean, "top_pid": top_pid,
            "prev_state": prev_state}
