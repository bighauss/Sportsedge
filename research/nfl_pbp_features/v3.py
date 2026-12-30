#!/usr/bin/env python3
"""V3 of the NFL PBP-feature study (research, PAPER / 0u): CPOE and 4th-down terms.

Implements research/nfl_pbp_features/PREREG_V3_cpoe_fourth.md on free public nflverse
play-by-play releases (2017-2026, CC-BY 4.0) with fail-closed SHA-256 manifest checks
and strictly point-in-time rolling features (games dated strictly before target game).

R2 and models/nfl/runit_nfl.py are untouched and frozen through Week 18.

usage:
  python3 v3.py dev         DATA_DIR OUT_DEV.json
  python3 v3.py confirm     DATA_DIR OUT_DEV.json OUT_CONFIRM.json
  python3 v3.py prospective DATA_DIR OUT_DEV.json OUT_PROSPECTIVE.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as E  # noqa: E402
import features as F  # noqa: E402
import v2  # noqa: E402

V3_COLUMNS = [
    "game_id",
    "game_date",
    "posteam",
    "defteam",
    "down",
    "ydstogo",
    "play_type",
    "cpoe",
    "qb_dropback",
    "half_seconds_remaining",
    "fourth_down_converted",
    "fourth_down_failed",
    "qtr",
]

# stat -> (numerator_key, denominator_key)
V3_STAT_KEYS = {
    "cpoe_off": ("cpoe_sum", "cpoe_n"),
    "go_rate_off": ("go4_go", "go4_n"),
    "fourth_conv_off": ("conv4_made", "conv4_n"),
}
V3_COUNT_KEYS = sorted({k for pair in V3_STAT_KEYS.values() for k in pair})

# Preregistered Dev grid (PREREG_V3_cpoe_fourth.md): 3 terms x 2 windows x 2 k = 12 configs
V3_GRID = {
    "C1": {"stat": "cpoe_off", "windows": (10, 32), "ks": (150.0, 300.0)},
    "F1": {"stat": "go_rate_off", "windows": (10, 32), "ks": (15.0, 30.0)},
    "F2": {"stat": "fourth_conv_off", "windows": (10, 32), "ks": (15.0, 30.0)},
}
FOURTH_DECISION_PLAY_TYPES = {"pass", "run", "punt", "field_goal"}
TERM_RIDGE = 100.0
DEFAULT_MANIFEST = Path(__file__).with_name("MANIFEST_V3.json")


def verify_v3_manifest(data_dir, manifest=DEFAULT_MANIFEST):
    """Fail closed unless every file in MANIFEST_V3.json exists with exact sha256."""
    return F.verify_manifest(data_dir, manifest=manifest)


def load_v3_plays(paths):
    """Read only V3_COLUMNS from nflverse parquet files."""
    import pyarrow.parquet as pq

    out = []
    for p in paths:
        t = pq.read_table(p, columns=V3_COLUMNS).to_pylist()
        out.extend(r for r in t if r["posteam"] and r["defteam"])
    return out


def v3_team_game_counts(plays):
    """{(game_id, team): {"date": str, "off": counts}} for CPOE and 4th-down terms."""
    tg = {}

    def slot(gid, team, date):
        s = tg.get((gid, team))
        if s is None:
            s = tg[(gid, team)] = {"date": date, "off": dict.fromkeys(V3_COUNT_KEYS, 0.0)}
        return s

    for r in plays:
        gid, date = r["game_id"], str(r["game_date"])[:10]
        off = F.TEAM_ALIAS.get(r["posteam"], r["posteam"])
        so = slot(gid, off, date)["off"]

        # C1: mean cpoe on offense dropbacks with finite non-null cpoe
        cpoe = r.get("cpoe")
        qbd = r.get("qb_dropback", 1)
        if cpoe is not None and (qbd is None or qbd == 1):
            val = float(cpoe)
            if math.isfinite(val):
                so["cpoe_n"] += 1.0
                so["cpoe_sum"] += val

        # F1: go_rate_off on 4th down with ydstogo <= 4, excluding final 2 min of each half
        down = r.get("down")
        ydstogo = r.get("ydstogo")
        half_sec = r.get("half_seconds_remaining")
        ptype = r.get("play_type")
        if (
            down in (4, 4.0)
            and ydstogo is not None
            and float(ydstogo) <= 4.0
            and half_sec is not None
            and float(half_sec) > 120.0
            and ptype in FOURTH_DECISION_PLAY_TYPES
        ):
            so["go4_n"] += 1.0
            if ptype in ("pass", "run"):
                so["go4_go"] += 1.0

        # F2: fourth_down_converted / (fourth_down_converted + fourth_down_failed)
        conv = r.get("fourth_down_converted")
        fail = r.get("fourth_down_failed")
        is_conv = conv == 1
        is_fail = fail == 1
        if is_conv or is_fail:
            so["conv4_n"] += 1.0
            if is_conv:
                so["conv4_made"] += 1.0

    return tg


def v3_rolling_features(tg, stat, window, k):
    """{(game_id, team): {"off": {stat: rate|None}}}, strictly prior games only.

    Both the team rolling window (last `window` games with date < target date) and
    the league prior rate (all team-games with date < target date) strictly exclude
    the target game date and all future dates.
    """
    nk, dk = V3_STAT_KEYS[stat]
    by_team = defaultdict(list)
    for (gid, team), s in tg.items():
        by_team[team].append((s["date"], gid))
    for v in by_team.values():
        v.sort()

    dates = sorted({s["date"] for s in tg.values()})
    by_date = defaultdict(list)
    for s in tg.values():
        by_date[s["date"]].append(s["off"])

    league_before = {}
    run_n, run_d = 0.0, 0.0
    for d in dates:
        league_before[d] = (run_n, run_d)
        for c in by_date[d]:
            run_n += c[nk]
            run_d += c[dk]

    out = {}
    for team, games in by_team.items():
        for gdate, gid in games:
            prior = [g for g in games if g[0] < gdate][-window:]
            lg_n, lg_d = league_before[gdate]
            if lg_d <= 0.0:
                val = None
            else:
                lrate = lg_n / lg_d
                pn = sum(tg[(pg, team)]["off"][nk] for _, pg in prior)
                pd = sum(tg[(pg, team)]["off"][dk] for _, pg in prior)
                val = (pn + k * lrate) / (pd + k)
            out[(gid, team)] = {"off": {stat: val}}
    return out


def merge_v3_features(per_stat_feats):
    """Merge per-stat rolling feature dicts into one multi-stat dict for COMBINED."""
    keys = set()
    for d in per_stat_feats.values():
        keys.update(d.keys())
    out = {}
    for key in keys:
        off = {}
        for stat, d in per_stat_feats.items():
            entry = d.get(key)
            off[stat] = None if entry is None else entry["off"].get(stat)
        out[key] = {"off": off}
    return out


def _coverage(pairs, feats, stats):
    """Fraction of team-sides in `pairs` with non-None values for all `stats`."""
    total = 0
    present = 0
    for g, _ in pairs:
        for side in ("home", "away"):
            total += 1
            f = feats.get((g["game_id"], g[side + "_team"]))
            if f is not None and all(f["off"].get(st) is not None for st in stats):
                present += 1
    return present / max(1, total)


def _eval_spec(games, feats, stats, lo, hi, base_errors, filter_fn=None):
    terms = [[(st, "off", "team")] for st in stats]
    pairs = E.walk_forward(
        games,
        lambda f=feats, t=terms: v2.TermModel(E.R2_CFG, f, t, TERM_RIDGE),
        lo,
        hi,
    )
    if filter_fn is not None:
        pairs = [(g, p) for g, p in pairs if filter_fn(g)]
    cand_errors = E.errors(pairs)
    res = E.compare(base_errors, cand_errors)
    res["feature_coverage"] = _coverage(pairs, feats, stats)
    return res



def load_v3_games(data_dir, last_season, last_week_of_last=None, first_season=2016):
    """Load games from first_season..last_season so 2019 Week 1 has 3 prior seasons for R2."""
    games = v2.G.qb_change_flags(v2.G.load(Path(data_dir) / "games.csv"))
    out = [g for g in games if first_season <= g["season"] <= last_season]
    if last_week_of_last is not None:
        out = [
            g
            for g in out
            if g["season"] < last_season or (g["game_type"] == "REG" and g["week"] <= last_week_of_last)
        ]
    return out

def run_dev(data_dir, manifest=DEFAULT_MANIFEST):
    """Dev (choice): 2019-2024 games, features from 2017-2024, 12 configs + combined."""
    verify_v3_manifest(data_dir, manifest)
    games = load_v3_games(data_dir, 2024)
    plays = load_v3_plays([Path(data_dir) / f"play_by_play_{s}.parquet" for s in range(2017, 2025)])
    tg = v3_team_game_counts(plays)

    started = dt.datetime.now(dt.timezone.utc).isoformat()
    base_pairs = E.walk_forward(games, lambda: v2.G.Model(E.R2_CFG), 2019, 2024)
    base = E.errors(base_pairs)

    configs = {}
    chosen = {}
    chosen_feats = {}
    for code, spec in V3_GRID.items():
        stat = spec["stat"]
        best_key = None
        best_delta = -1e18
        best_feats = None
        for w in spec["windows"]:
            for k in spec["ks"]:
                cfg_name = f"{code}_w{w}_k{int(k)}"
                feats = v3_rolling_features(tg, stat, w, k)
                ev = _eval_spec(games, feats, [stat], 2019, 2024, base)
                configs[cfg_name] = {
                    "code": code,
                    "stat": stat,
                    "window": w,
                    "k": k,
                    **ev,
                }
                if ev["team_score"]["delta"] > best_delta:
                    best_delta = ev["team_score"]["delta"]
                    best_key = {"config": cfg_name, "stat": stat, "window": w, "k": k}
                    best_feats = feats
        chosen[code] = best_key
        chosen_feats[stat] = best_feats

    combined_feats = merge_v3_features(chosen_feats)
    combined_stats = [V3_GRID[c]["stat"] for c in ("C1", "F1", "F2")]
    combined_ev = _eval_spec(games, combined_feats, combined_stats, 2019, 2024, base)

    return {
        "split": "dev",
        "seasons": [2019, 2024],
        "feature_seasons": [2017, 2024],
        "term_ridge": TERM_RIDGE,
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "n_games_r2": len(base),
        "configs": configs,
        "chosen": chosen,
        "combined_dev": combined_ev,
    }


def run_confirm(data_dir, chosen, manifest=DEFAULT_MANIFEST):
    """Confirmation (primary, one run): 2025 REG + 2026 REG weeks 1-15."""
    verify_v3_manifest(data_dir, manifest)
    games = load_v3_games(data_dir, 2026, 15)
    plays = load_v3_plays([Path(data_dir) / f"play_by_play_{s}.parquet" for s in range(2017, 2027)])
    tg = v3_team_game_counts(plays)

    def is_confirm_game(g):
        return (g["season"] == 2025 and g["game_type"] == "REG") or (
            g["season"] == 2026 and g["game_type"] == "REG" and g["week"] <= 15
        )

    started = dt.datetime.now(dt.timezone.utc).isoformat()
    base_pairs = [
        (g, p)
        for g, p in E.walk_forward(games, lambda: v2.G.Model(E.R2_CFG), 2025, 2026)
        if is_confirm_game(g)
    ]
    base = E.errors(base_pairs)

    specs = {}
    chosen_feats = {}
    for code in ("C1", "F1", "F2"):
        c = chosen[code]
        stat, w, k = c["stat"], int(c["window"]), float(c["k"])
        feats = v3_rolling_features(tg, stat, w, k)
        chosen_feats[stat] = feats
        ev = _eval_spec(games, feats, [stat], 2025, 2026, base, filter_fn=is_confirm_game)
        specs[code] = {"stat": stat, "window": w, "k": k, **ev}

    combined_feats = merge_v3_features(chosen_feats)
    combined_stats = [chosen[c]["stat"] for c in ("C1", "F1", "F2")]
    specs["COMBINED"] = {
        "stats": combined_stats,
        "chosen": chosen,
        **_eval_spec(games, combined_feats, combined_stats, 2025, 2026, base, filter_fn=is_confirm_game),
    }

    adj = E.holm({k: v["team_score"]["p"] for k, v in specs.items()})
    for k, v in specs.items():
        t = v["team_score"]
        v["holm_p_team_score"] = adj[k]
        v["adopt_candidate"] = bool(t["delta"] > 0 and t["ci95"][0] > 0 and adj[k] < 0.05)

    return {
        "split": "confirmation",
        "scope": "2025 REG + 2026 REG weeks 1-15",
        "feature_seasons": [2017, 2026],
        "term_ridge": TERM_RIDGE,
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "n_games_r2": len(base),
        "chosen": chosen,
        "specs": specs,
    }


def run_prospective(data_dir, chosen, manifest=DEFAULT_MANIFEST):
    """Prospective (secondary, reported, never used to adopt): 2026 REG weeks >= 16 + postseason."""
    verify_v3_manifest(data_dir, manifest)
    games = load_v3_games(data_dir, 2026, None)
    plays = load_v3_plays([Path(data_dir) / f"play_by_play_{s}.parquet" for s in range(2017, 2027)])
    tg = v3_team_game_counts(plays)

    def is_prospective_game(g):
        return g["season"] == 2026 and (g["game_type"] != "REG" or g["week"] >= 16)

    started = dt.datetime.now(dt.timezone.utc).isoformat()
    base_pairs = [
        (g, p)
        for g, p in E.walk_forward(games, lambda: v2.G.Model(E.R2_CFG), 2026, 2026)
        if is_prospective_game(g)
    ]
    base = E.errors(base_pairs)
    weeks_present = sorted({(g["game_type"], g["week"]) for g, _ in base_pairs})

    specs = {}
    chosen_feats = {}
    for code in ("C1", "F1", "F2"):
        c = chosen[code]
        stat, w, k = c["stat"], int(c["window"]), float(c["k"])
        feats = v3_rolling_features(tg, stat, w, k)
        chosen_feats[stat] = feats
        ev = _eval_spec(games, feats, [stat], 2026, 2026, base, filter_fn=is_prospective_game)
        ev["adopt_candidate"] = False
        specs[code] = {"stat": stat, "window": w, "k": k, **ev}

    combined_feats = merge_v3_features(chosen_feats)
    combined_stats = [chosen[c]["stat"] for c in ("C1", "F1", "F2")]
    comb = _eval_spec(games, combined_feats, combined_stats, 2026, 2026, base, filter_fn=is_prospective_game)
    comb["adopt_candidate"] = False
    specs["COMBINED"] = {"stats": combined_stats, "chosen": chosen, **comb}

    return {
        "split": "prospective_secondary_only",
        "scope": "2026 REG weeks >= 16 and 2026-27 postseason (reported only; never used to adopt)",
        "weeks_present": [f"{gt}-W{wk}" for gt, wk in weeks_present],
        "term_ridge": TERM_RIDGE,
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "n_games_r2": len(base),
        "chosen": chosen,
        "specs": specs,
    }


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_dev = sub.add_parser("dev")
    p_dev.add_argument("data_dir")
    p_dev.add_argument("out")

    p_conf = sub.add_parser("confirm")
    p_conf.add_argument("data_dir")
    p_conf.add_argument("dev_json")
    p_conf.add_argument("out")

    p_pros = sub.add_parser("prospective")
    p_pros.add_argument("data_dir")
    p_pros.add_argument("dev_json")
    p_pros.add_argument("out")

    a = ap.parse_args()
    if a.cmd == "dev":
        res = run_dev(a.data_dir)
    elif a.cmd == "confirm":
        chosen = json.loads(Path(a.dev_json).read_text())["chosen"]
        res = run_confirm(a.data_dir, chosen)
    else:
        chosen = json.loads(Path(a.dev_json).read_text())["chosen"]
        res = run_prospective(a.data_dir, chosen)

    Path(a.out).write_text(json.dumps(res, indent=2) + "\n")
    print(f"Wrote {a.out} (n_games_r2={res['n_games_r2']})")


if __name__ == "__main__":
    main()
