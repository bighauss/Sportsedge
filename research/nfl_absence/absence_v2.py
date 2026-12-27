"""FIX 3 challenger - SHADOW - UNVALIDATED. Frozen absence-to-points rule v2. PAPER / 0u.

Rule: #687 comment 8121933807, replacing only v1's replacement definition (v1: 8121743795, withdrawn before any outcome); pins: 8121792083 (defensive share = player snaps / all defenders' snaps added together;
TEAM's last 8 games; only games for the current team count). Implemented literally: no constants, nothing fitted.
"""
from collections import defaultdict

WINDOW = 8
TEAM = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA"}
OFFENSE, DEFENSE = ("RB", "WR", "TE"), ("DL", "LB", "DB", "S")


def group(position, depth_position=None):
    """The rule's groups; None means unmodelled (QB, OL, K, P, LS)."""
    if depth_position in ("S", "FS", "SS"):
        return "S"
    if "FB" in (position, depth_position):
        return "RB"                       # fullbacks are in the RB group (8121974823)
    return position if position in OFFENSE + DEFENSE else None


def shares(games, table, team):
    """{player: share of the team total} over the team's last WINDOW games. `games`: earlier game ids, oldest first."""
    tot = defaultdict(float)
    for g in games[-WINDOW:]:
        for p, v in table.get((g, team), {}).items():
            tot[p] += v
    z = sum(tot.values())
    return {p: v / z for p, v in tot.items()} if z else {}


def adjust(team, opp, outs, active, groups, games, yards, snaps, points):
    """outs / active: player ids for `team`. Returns ({team: points change}, per-player breakdown, unmodelled ids)."""
    off, dfn = shares(games, yards, team), shares(games, snaps, team)
    change, rows, unmodelled = {team: 0.0, opp: 0.0}, [], []
    for p in outs:
        k = groups.get(p)
        if k not in OFFENSE + DEFENSE:
            unmodelled.append(p)
            continue
        s, hit, sign = (off, team, -1) if k in OFFENSE else (dfn, opp, 1)
        order = sorted((q for q in {p, *active} - (set(outs) - {p}) if groups.get(q) == k), key=lambda q: (-s.get(q, 0.0), q))
        rep = next(iter(order[order.index(p) + 1:]), None)      # the next man down; other Outs are not active
        so, sr = s.get(p, 0.0), s.get(rep, 0.0)
        delta = sign * (so - sr) * points[hit]
        change[hit] += delta
        rows.append(dict(team=team, player=p, group=k, share_out=so, replacement=rep, share_rep=sr, affects=hit, delta=delta))
    return change, rows, unmodelled


def tables(pbp, snp, ros):
    """Per (game, team): player yards (rushing + receiving) and defensive snaps, plus each team's games in date order."""
    fix = lambda s: s.replace(TEAM)
    pbp = pbp[pbp.two_point_attempt != 1].assign(posteam=fix(pbp.posteam))
    yards = defaultdict(lambda: defaultdict(float))
    for pid, yds in (("rusher_player_id", "rushing_yards"), ("receiver_player_id", "receiving_yards")):
        x = pbp.dropna(subset=[pid, yds]).groupby(["game_id", "posteam", pid])[yds].sum()
        for (g, t, p), v in x.items():
            yards[g, t][p] += v
    ids = ros.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    snp = snp[snp.defense_snaps > 0]
    snp = snp.assign(team=fix(snp.team), pid=snp.pfr_player_id.map(ids).fillna(snp.pfr_player_id))
    snaps = {k: dict(zip(x.pid, x.defense_snaps)) for k, x in snp.groupby(["game_id", "team"])}
    order = defaultdict(list)
    for g in pbp.drop_duplicates("game_id").sort_values(["game_date", "game_id"]).itertuples():
        for t in (g.home_team, g.away_team):
            order[TEAM.get(t, t)].append(g.game_id)
    return yards, snaps, order
