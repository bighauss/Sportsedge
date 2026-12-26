#!/usr/bin/env python3
"""Point-in-time team analytics from nflverse play-by-play (research, PAPER / 0u).

Per team-game counts -> rolling, shrunk rates that use ONLY games whose date is
strictly before the target game's date. See PREREG.md for definitions.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

TEAM_ALIAS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
COLUMNS = ["game_id", "game_date", "posteam", "defteam", "down", "pass", "rush", "play_type",
           "success", "yards_gained", "xpass", "yardline_100", "fixed_drive", "fixed_drive_result", "ydstogo", "score_differential", "qtr"]
WINDOW = 10
# stat -> (numerator key, denominator key, shrinkage k)
STATS = {
    "ed_sr": ("ed_succ", "ed_n", 100.0),
    "proe": ("proe_sum", "proe_n", 100.0),
    "expl_rush": ("rush_expl", "rush_n", 100.0),
    "expl_pass": ("pass_expl", "db_n", 100.0),
    "rz_td": ("rz_td", "rz_trips", 15.0),
}
# family -> list of (stat, side, whose): side "off" = team's offense, "def" = allowed by defense;
# whose "team" = scoring team, "opp" = its opponent.
FAMILIES = {
    "EDSR": [("ed_sr", "off", "team"), ("ed_sr", "def", "opp")],
    "PROE": [("proe", "off", "team")],
    "EXPL": [("expl_rush", "off", "team"), ("expl_pass", "off", "team"),
             ("expl_rush", "def", "opp"), ("expl_pass", "def", "opp")],
    "RZ": [("rz_td", "off", "team"), ("rz_td", "def", "opp")],
}
# V2 diagnostics: nflverse-model-free variants (no EPA / xpass inputs).
STATS_MODEL_FREE = {
    "ed_sr_yds": ("edy_succ", "edy_n", 100.0),   # 1st down >= 40% of ydstogo, 2nd down >= 60%
    "npr": ("npr_pass", "npr_n", 100.0),         # neutral pass rate: downs 1-2, |score diff| <= 7, qtr <= 3
}
ALL_STATS = {**STATS, **STATS_MODEL_FREE}
COUNT_KEYS = sorted({k for n, d, _ in ALL_STATS.values() for k in (n, d)})


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verify_manifest(data_dir, manifest=Path(__file__).with_name("MANIFEST.json")):
    """Raise unless every pinned file exists in data_dir with the pinned sha256."""
    m = json.loads(Path(manifest).read_text())
    for f in m["files"]:
        p = Path(data_dir) / f["file"]
        got = sha256(p) if p.exists() else None
        if got != f["sha256"]:
            raise ValueError(f"HASH_MISMATCH {f['file']}: {got} != {f['sha256']}")
    return m


def load_plays(paths):
    """Return list of play dicts (only needed columns) from nflverse parquet files."""
    import pyarrow.parquet as pq
    out = []
    for p in paths:
        t = pq.read_table(p, columns=COLUMNS).to_pylist()
        out.extend(r for r in t if r["posteam"] and r["defteam"])
    return out


def team_game_counts(plays):
    """{(game_id, team): {"date": str, "off": counts, "def": counts}} from raw plays."""
    tg = {}
    drives = defaultdict(lambda: {"min_yl": 999, "td": False})

    def slot(gid, team, date):
        s = tg.get((gid, team))
        if s is None:
            s = tg[(gid, team)] = {"date": date, "off": dict.fromkeys(COUNT_KEYS, 0.0),
                                   "def": dict.fromkeys(COUNT_KEYS, 0.0)}
        return s

    for r in plays:
        gid, date = r["game_id"], str(r["game_date"])[:10]
        off, de = TEAM_ALIAS.get(r["posteam"], r["posteam"]), TEAM_ALIAS.get(r["defteam"], r["defteam"])
        so, sd = slot(gid, off, date)["off"], slot(gid, de, date)["def"]
        scrim = r["play_type"] in ("pass", "run")
        inc = []
        if scrim and r["down"] in (1, 2, 1.0, 2.0) and r["success"] is not None:
            inc += [("ed_n", 1.0), ("ed_succ", float(r["success"]))]
        if scrim and r["xpass"] is not None and r["pass"] is not None:
            inc += [("proe_n", 1.0), ("proe_sum", float(r["pass"]) - float(r["xpass"]))]
        yds = r["yards_gained"]
        if scrim and r["down"] in (1, 2) and yds is not None and r.get("ydstogo") is not None:
            need = (0.4 if r["down"] == 1 else 0.6) * r["ydstogo"]
            inc += [("edy_n", 1.0), ("edy_succ", float(yds >= need))]
        sdiff, qtr = r.get("score_differential"), r.get("qtr")
        if (scrim and r["down"] in (1, 2) and r["pass"] is not None and sdiff is not None
                and qtr is not None and abs(sdiff) <= 7 and qtr <= 3):
            inc += [("npr_n", 1.0), ("npr_pass", float(r["pass"]))]
        if scrim and yds is not None:
            if r["rush"] == 1 and r["pass"] == 0:
                inc += [("rush_n", 1.0), ("rush_expl", float(yds >= 10))]
            elif r["pass"] == 1:
                inc += [("db_n", 1.0), ("pass_expl", float(yds >= 20))]
        for k, v in inc:
            so[k] += v
            sd[k] += v
        if r["fixed_drive"] is not None and r["yardline_100"] is not None:
            d = drives[(gid, off, de, r["fixed_drive"])]
            d["min_yl"] = min(d["min_yl"], r["yardline_100"])
            d["td"] = d["td"] or r["fixed_drive_result"] == "Touchdown"
    for (gid, off, de, _), d in drives.items():
        if d["min_yl"] <= 20:
            for team, side in ((off, "off"), (de, "def")):
                s = tg[(gid, team)][side]
                s["rz_trips"] += 1.0
                s["rz_td"] += float(d["td"])
    return tg


def rolling_features(tg, window=WINDOW, k_scale=1.0, stats=STATS):
    """{(game_id, team): {"off": {stat: rate|None}, "def": {...}}}, strictly prior games only.

    League prior pools every team-game with date < target date (offense side; offense and
    defense pools are identical league-wide)."""
    by_team = defaultdict(list)
    for (gid, team), s in tg.items():
        by_team[team].append((s["date"], gid))
    for v in by_team.values():
        v.sort()
    dates = sorted({s["date"] for s in tg.values()})
    league_before, run = {}, dict.fromkeys(COUNT_KEYS, 0.0)
    by_date = defaultdict(list)
    for s in tg.values():
        by_date[s["date"]].append(s["off"])
    for d in dates:
        league_before[d] = dict(run)
        for c in by_date[d]:
            for k in COUNT_KEYS:
                run[k] += c[k]
    out = {}
    for team, games in by_team.items():
        for gdate, gid in games:
            prior = [g for g in games if g[0] < gdate][-window:]
            lg = league_before[gdate]
            feat = {}
            for side in ("off", "def"):
                pooled = dict.fromkeys(COUNT_KEYS, 0.0)
                for _, pg in prior:
                    for k in COUNT_KEYS:
                        pooled[k] += tg[(pg, team)][side][k]
                vals = {}
                for stat, (nk, dk, k) in stats.items():
                    k = k * k_scale
                    if lg[dk] <= 0:
                        vals[stat] = None
                        continue
                    lrate = lg[nk] / lg[dk]
                    vals[stat] = (pooled[nk] + k * lrate) / (pooled[dk] + k)
                feat[side] = vals
            out[(gid, team)] = feat
    return out


def covariates(feats, game_id, team, opp, families):
    """Raw covariate vector (None = missing) for team scoring against opp."""
    out = []
    for fam in families:
        for stat, side, whose in FAMILIES[fam]:
            f = feats.get((game_id, team if whose == "team" else opp))
            out.append(None if f is None else f[side][stat])
    return out
