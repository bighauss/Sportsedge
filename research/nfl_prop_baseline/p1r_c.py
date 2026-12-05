"""Challenger P1R-C: P1R-B plus a pregame role rule from lagged snap share (PREREG_propline_holdout.md).
PAPER / 0u / NON_COUNTED. Research only. Nothing here touches a frozen model.

Changes from P1R-B, all from nflverse snap_counts of PRIOR games only:
  1. pct = the player's real offense_pct in each history game (P1's native input; P1R used an attempts proxy
     for QBs and no filter for others). A player-game with no snap row has pct = 0 (counted).
  2. History uses only games with pct >= ROLE_MIN for every position (P1 applied this to QBs only).
  3. The pricing table is refit on TRAIN player-games whose player was ROLE_ELIGIBLE: mean pct over the
     ROLE_LAG prior games >= ROLE_MIN; per bin, only where that bin has >= MIN_BIN such rows, else P1R-B's bin. Scored rows that are not role-eligible, or that P1R-C cannot price,
     keep P1R-B's probability (ROLE_FALLBACK, counted), so every model is scored on the same rows.
"""
import csv, json, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p1_reconstructed as R  # noqa: E402
import p1r_b as RB  # noqa: E402

ROLE_MIN, ROLE_LAG = 0.5, 3          # fixed in the preregistration


def load_snaps(snap_dir, players_csv):
    """(gsis_id, season, week) -> offense_pct, joined pfr_id -> gsis_id through nflverse players.csv."""
    pfr = {}
    for r in csv.DictReader(open(players_csv)):
        if r.get("pfr_id") and r.get("gsis_id"):
            pfr.setdefault(r["pfr_id"], set()).add(r["gsis_id"])
    out = {}
    for p in sorted(Path(snap_dir).glob("snap_counts_*.csv")):
        for r in csv.DictReader(open(p)):
            ids = pfr.get(r["pfr_player_id"], set())
            if len(ids) == 1 and r["offense_pct"] not in ("", None):
                out[(next(iter(ids)), int(r["season"]), int(r["week"]))] = float(r["offense_pct"])
    return out


def apply_snaps(rows, snaps):
    """Replace R.load_stats' pct proxy with the real offense_pct; returns a census of missing snap rows."""
    c = Counter()
    for g in rows:
        v = snaps.get((g["player_id"], g["season"], g["week"]))
        c["SNAP_FOUND" if v is not None else "SNAP_MISSING_PCT_0"] += 1
        g["pct"] = v if v is not None else 0.0
    return c


def role_eligible(H, pid, before):
    """Mean offense_pct over the player's ROLE_LAG most recent games strictly before `before`."""
    prior = [g["pct"] for g in H.by.get(pid, []) if g["season"] * 100 + g["week"] < before][-ROLE_LAG:]
    return len(prior) == ROLE_LAG and sum(prior) / ROLE_LAG >= ROLE_MIN


def train_pairs_c(P, H, rows):
    out = defaultdict(list); pm = {}
    for g in rows:
        if g["season"] not in R.TRAIN:
            continue
        wk = P.key(g)
        if not role_eligible(H, g["player_id"], wk):
            continue
        if wk not in pm:
            pm[wk] = H.pos_means(wk)
        qb = g["position"] == "QB"
        p = H.project(g["player_id"], g["position"], wk, pm[wk], min_pct=ROLE_MIN)
        if p["n_games"] < 3:
            continue
        for s in R.MARKET.values():
            if (s in R.PASSING) == qb:
                out[s].append((p[s], g[s]))
    return out


def fit_c(Q, pairs, base_b):
    """Per bin, on P1R-B's edges: the role-eligible fit where that bin has >= MIN_BIN eligible TRAIN rows,
    otherwise P1R-B's own bin (never a neighbouring bin). Returns (table, {stat: [bins refit]})."""
    t = json.loads(json.dumps(base_b))
    refit = {}
    for stat, edges in base_b["edges_by_stat"].items():
        fe = Q._deser(edges)
        f = Q.fit_table({stat: pairs.get(stat, [])}, edges=fe, train_seasons=list(R.TRAIN))
        assert f["edges_by_stat"][stat] == edges
        for i, b in f["stats"][stat].items():
            t["stats"][stat][i] = b
        refit[stat] = sorted(f["stats"][stat], key=int)
    t["p1r_c"] = dict(role_min=ROLE_MIN, role_lag=ROLE_LAG, bins_refit=refit)
    return t, refit


def price_c(P, Q, H, table, pid, pos, stat, before, line, pm):
    """P1R-C probability, or (None, reason) for ROLE_FALLBACK."""
    if not role_eligible(H, pid, before):
        return None, "ROLE_FALLBACK_NOT_ELIGIBLE"
    if before not in pm:
        pm[before] = H.pos_means(before)
    p = H.project(pid, pos, before, pm[before], min_pct=ROLE_MIN)
    if p["n_games"] < 3:
        return None, "ROLE_FALLBACK_FEWER_THAN_3_ROLE_GAMES"
    pr = Q.price(table, stat, p[stat], float(line))
    if pr["p_over"] is None:
        return None, "ROLE_FALLBACK_PRICER_" + pr["flag"]
    return pr["p_over"], "P1R_C"
