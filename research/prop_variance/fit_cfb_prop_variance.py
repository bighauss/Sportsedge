#!/usr/bin/env python3
"""Walk-forward CFB player-prop variance calibration (CFB-specific; no NFL coefficients).

Source: public sportsdataverse/cfbfastR-data `player_stats/csv/player_stats_<season>.csv`
(play-level player attributions). Aggregated here to player-game totals:
  pass_yds/attempts: completion_yds by passer; attempts = completions + incompletions +
                     interceptions thrown (sacks excluded)
  rush_yds/carries:  rush_yds by rusher
  rec_yds/receptions/targets: reception_yds by receiver; targets = receptions + target rows
Rows are de-duplicated by (play_id, role). PBP-derived totals can differ from official box
scores (missing or penalty-nullified plays), so treat this as research data.

Question: are the pinned CFB PROP_SD_FRAC normal distributions calibrated around a
pre-game point forecast? Forecast = EWMA(alpha 0.35) of the player's PRIOR observed games
only (strict season/week/game order), after >= 3 of them. Fit on TRAIN seasons only and
score on untouched HOLDOUT seasons. Proxy lines f*(1+d) rounded to .5; these are NOT
sportsbook lines, so this measures distribution calibration, not edge. Non-participation
is unobserved. PAPER research only.
"""
from __future__ import annotations
import argparse, bisect, csv, json, math, os, sys
from collections import defaultdict
from statistics import NormalDist

ALPHA, MIN_PRIOR = 0.35, 3
ELIG = {"pass_yds": ("attempts", 15), "rush_yds": ("carries", 5),
        "rec_yds": ("targets", 3), "receptions": ("targets", 3)}
# Pinned CFB model constants (models/cfb/sportsedge_cfb_model.py PROP_SD_FRAC), not refit here.
CFB_PINNED_FRAC = {"rush_yds": 0.45, "rec_yds": 0.50, "pass_yds": 0.28, "receptions": 0.40}
DELTAS = (-0.25, -0.10, 0.0, 0.10, 0.25)


def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def aggregate(path):
    """Return {(season, week, game_id, player_id): totals dict} from one play-level CSV."""
    g = defaultdict(lambda: defaultdict(float))
    seen = set()
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            s, w, gid, pid = num(r.get("season")), num(r.get("week")), r.get("game_id"), r.get("play_id")
            if s is None or w is None or not gid or not pid:
                continue
            base = (int(s), int(w), gid)

            def add(role, who, **vals):
                p = r.get(who + "_player_id")
                if not p or p == "NA" or (pid, role, p) in seen:
                    return
                seen.add((pid, role, p))
                t = g[base + (p,)]
                for k, v in vals.items():
                    t[k] += v
            cy = num(r.get("completion_yds"))
            if cy is not None:
                add("cmp", "completion", pass_yds=cy, attempts=1)
            add("inc", "incompletion", attempts=1)
            add("int", "interception_thrown", attempts=1)
            ry = num(r.get("rush_yds"))
            if ry is not None:
                add("rush", "rush", rush_yds=ry, carries=1)
            rec = num(r.get("reception_yds"))
            if rec is not None:
                add("rec", "reception", rec_yds=rec, receptions=1, targets=1)
            add("tgt", "target", targets=1)
    return g


def forecasts(games, include_week=False, diagnostics=None):
    """games: {(season, week, game_id, player): totals}. Yield (season, stat, f, y)."""
    by = defaultdict(list)
    for (s, w, gid, p), t in games.items():
        by[p].append((s, w, gid, t))
    out = []
    dropped_players = 0
    dropped_games = defaultdict(int)
    colliding_weeks = defaultdict(int)
    for p, rows in by.items():
        rows.sort(key=lambda x: (x[0], x[1], x[2]))
        keys = [(s, w) for s, w, _, _ in rows]
        if len(keys) != len(set(keys)):
            dropped_players += 1
            counts = defaultdict(int)
            for s, w, _, _ in rows:
                dropped_games[s] += 1
                counts[(s, w)] += 1
            for (s, w), count in counts.items():
                if count > 1:
                    colliding_weeks[f"{s}:{w}"] += 1
            continue  # refuse ambiguous chronology; do not guess
        for stat, (opp, mn) in ELIG.items():
            ew, ew_opp, n = None, None, 0
            for s, w, gid, t in rows:
                y, o = t.get(stat, 0.0), t.get(opp, 0.0)
                if n >= MIN_PRIOR and ew is not None and ew > 0 and ew_opp >= mn:
                    out.append((s, stat, ew, y, w) if include_week else (s, stat, ew, y))
                # Update only after scoring; retain observed role collapse.
                ew = y if ew is None else ALPHA * y + (1 - ALPHA) * ew
                ew_opp = o if ew_opp is None else ALPHA * o + (1 - ALPHA) * ew_opp
                n += 1
    if diagnostics is not None:
        diagnostics.update({"dropped_players": dropped_players,
                            "dropped_player_games": sum(dropped_games.values()),
                            "dropped_player_games_by_season": dict(sorted(dropped_games.items())),
                            "colliding_player_weeks": dict(sorted(colliding_weeks.items())),
                            "players_total": len(by),
                            "season_type_resolution": "UNVERIFIED_NO_SCHEDULE_JOIN"})
    return out


def fit_power(train):
    xs, ys = [], []
    for f, y in train:
        r2 = (y - f) ** 2
        if f > 0 and r2 > 0:
            xs.append(math.log(f)); ys.append(math.log(r2))
    n = len(xs); mx, my = sum(xs) / n, sum(ys) / n
    b2 = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    a2 = math.exp(my - b2 * mx + 1.2704)  # undo E[log chi2_1] bias
    return math.sqrt(a2), b2 / 2


def ratio_bins(train, edges=(0, 10, 25, 50, 100, 200, 1e9)):
    bins = defaultdict(list)
    for f, y in train:
        for lo, hi in zip(edges, edges[1:]):
            if lo <= f < hi:
                bins[(lo, hi)].append(y / f); break
    return {k: sorted(v) for k, v in bins.items() if len(v) >= 200}


def p_over_ratio(bins, f, line):
    for (lo, hi), v in bins.items():
        if lo <= f < hi:
            return (len(v) - bisect.bisect_right(v, line / f) + 0.5) / (len(v) + 1)
    return None


def common_ratio_support(test, bins):
    """Use the identical forecast sample for all paired distribution metrics."""
    return [(f, y) for f, y in test if any(lo <= f < hi for lo, hi in bins)]


def paired_week_bootstrap(rows, bins, frac, draws=2000, seed=20261130, power=None):
    """Paired challenger-minus-fixed loss; resample whole season/week clusters.

    All proxy thresholds for a player-game stay together, as do other
    player-games in the same week. Conditional on the fixed historical fit;
    this does not model training uncertainty or cross-week dependence.
    """
    import random
    clusters = defaultdict(lambda: [0, 0.0, 0.0])
    for season, week, f, y in rows:
        for d in DELTAS:
            line = math.floor(f * (1 + d)) + 0.5
            if line <= 0:
                continue
            p = p_over_ratio(bins, f, line)
            if p is None:
                continue
            sd = frac * f if power is None else power[0] * f ** power[1]
            q = 1 - NormalDist(f, max(1.0, sd)).cdf(line)
            p, q = [min(max(v, 1e-6), 1 - 1e-6) for v in (p, q)]
            o = int(y > line)
            cell = clusters[(season, week)]
            cell[0] += 1
            cell[1] += (p - o)**2 - (q - o)**2
            cell[2] += -math.log(p if o else 1-p) + math.log(q if o else 1-q)
    cells = [clusters[k] for k in sorted(clusters)]
    n = sum(c[0] for c in cells)
    result = {"clusters": len(cells), "n": n, "unit": "SEASON_WEEK",
              "direction": "EMPIRICAL_MINUS_FIXED" if power is None else "EMPIRICAL_MINUS_POWER_NORMAL", "draws": draws, "seed": seed}
    if len(cells) < 2 or draws < 2:
        return {**result, "state": "INSUFFICIENT_CLUSTERS"}
    rng = random.Random(seed)
    br, ll = [], []
    for _ in range(draws):
        sample = rng.choices(cells, k=len(cells))
        count = sum(c[0] for c in sample)
        br.append(sum(c[1] for c in sample) / count)
        ll.append(sum(c[2] for c in sample) / count)
    def summary(values, col):
        values.sort()
        return {"delta": sum(c[col] for c in cells) / n,
                "ci95": [values[int(.025*(draws-1))], values[int(.975*(draws-1))]]}
    return {**result, "state": "RESEARCH_ONLY", "brier": summary(br, 1),
            "logloss": summary(ll, 2)}


def score(pairs):
    eps, n = 1e-6, len(pairs)
    br = sum((p - o) ** 2 for p, o in pairs) / n
    ll = -sum(o * math.log(max(p, eps)) + (1 - o) * math.log(max(1 - p, eps)) for p, o in pairs) / n
    rel = defaultdict(lambda: [0, 0.0, 0])
    for p, o in pairs:
        k = min(int(p * 10), 9); rel[k][0] += 1; rel[k][1] += p; rel[k][2] += o
    ece = sum(abs(s - h) for c, s, h in rel.values()) / n
    return {"n": n, "brier": round(br, 5), "logloss": round(ll, 5), "ece": round(ece, 4)}


def evaluate(test, sd_fn=None, bins=None):
    pairs, by_d = [], defaultdict(lambda: [0, 0.0, 0])
    for f, y in test:
        for d in DELTAS:
            line = math.floor(f * (1 + d)) + 0.5
            if line <= 0:
                continue
            p = p_over_ratio(bins, f, line) if bins is not None else 1 - NormalDist(f, max(1.0, sd_fn(f))).cdf(line)
            if p is None:
                continue
            p = min(max(p, 1e-6), 1 - 1e-6); o = 1 if y > line else 0
            pairs.append((p, o)); b = by_d[d]; b[0] += 1; b[1] += p; b[2] += o
    out = score(pairs)
    out["p_over_bias_by_line"] = {f"{1 + d:.2f}f": round((s - h) / c, 4) for d, (c, s, h) in sorted(by_d.items())}
    return out


# Git blob IDs retrieved from the exact source commit, not calculated from
# a subsequently downloaded file. SHA-256 of the verified bytes is also reported.
SCHEDULE_SOURCE_COMMIT = "caa610405ae5f30dd31f826de996d1adb36bbf92"
SCHEDULE_BLOBS = {
    2014: "a038573b225147d8dcb8002686d52ffbab2aa354",
    2015: "a39f53238c411f80447f1b03aa6eec045eacd2d1",
    2016: "e9fb04de764c84070d606250db38a1cb3d4988b2",
    2017: "ef94de72c76c64b0a4a782ad29cf35d3b68c3e97",
    2018: "e4fde7bba55bc62e50503ce8c330594ead07e482",
    2019: "bb70aab3343cf646d888716fe79990f6495a2322",
    2020: "4cbeebe51fd5f1850a286bd2af0735c24b8c485d",
    2021: "599be79b44cb58aa2f4bc5aebb12c8c669441ace",
    2022: "c9a29feb7537877224fe29cf0216af76787f872b",
    2023: "219370abc93233b237f528b998fc08ea1008f875",
    2024: "c89eb934c4ebbf8958f6385d4771870d7add6fba",
    2025: "d26f9b9c6bcb747df7bbdd4945851de7f215eb08",
}


def load_schedule(folder, seasons, expected_blobs=None, rejected=None):
    """Verify bytes, schema, identities and UTC timestamps; never use score fields."""
    import hashlib
    import io
    from datetime import datetime, timezone
    from pathlib import Path
    expected = SCHEDULE_BLOBS if expected_blobs is None else expected_blobs
    schedule, hashes = {}, {}
    for season in seasons:
        raw = (Path(folder) / f"cfb_schedules_{season}.csv").read_bytes()
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        if expected.get(season) != blob:
            raise ValueError(f"SCHEDULE_BLOB_MISMATCH:{season}")
        hashes[str(season)] = {"git_blob": blob, "sha256": hashlib.sha256(raw).hexdigest()}
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        required = {"game_id", "season", "season_type", "start_date", "completed", "start_time_tbd"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"SCHEDULE_SCHEMA_MISMATCH:{season}")
        for row in reader:
            if row["season"] != str(season):
                raise ValueError(f"SCHEDULE_SEASON_MISMATCH:{season}")
            gid = row["game_id"].strip()
            typ = row["season_type"].strip().lower()
            key = (season, gid)
            reason = None
            if not gid or typ not in ("regular", "postseason"):
                reason = "INVALID_ID_OR_SEASON_TYPE"
            elif row["completed"].strip().lower() != "true":
                reason = "NOT_CONFIRMED_COMPLETED"
            elif row["start_time_tbd"].strip().lower() != "false":
                reason = "KICKOFF_TBD_OR_UNKNOWN"
            if reason:
                if rejected is not None:
                    rejected[key] = reason
                continue
            try:
                dt = datetime.fromisoformat(row["start_date"].replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    raise ValueError("NAIVE_KICKOFF")
                dt = dt.astimezone(timezone.utc)
            except (TypeError, ValueError):
                if rejected is not None:
                    rejected[key] = "INVALID_KICKOFF_TIMESTAMP"
                continue
            value = (dt, typ)
            if key in schedule and schedule[key] != value:
                raise ValueError(f"SCHEDULE_CONFLICT:{season}:{gid}")
            schedule[key] = value
    return schedule, hashes


def schedule_forecasts(games, schedule, diagnostics, rejected=None):
    """Use only joined kickoff chronology; 24h lag is a conservative proxy,
    not proof of boxscore publication. Abort metrics on any unjoined game.
    Same-player games within 24h are scored only after prior history becomes
    unambiguous; no current/future game can erase an earlier forecast.
    """
    from datetime import timedelta
    by = defaultdict(list)
    missing = defaultdict(int)
    missing_games = defaultdict(int)
    composition = defaultdict(int)
    for (s, w, gid, p), totals in games.items():
        entry = schedule.get((s, gid))
        if entry is None:
            missing[str(s)] += 1
            missing_games[(s, gid)] += 1
            continue
        kickoff, typ = entry
        by[p].append((kickoff, s, gid, totals))
        composition[f"{s}:{typ}"] += 1
    diagnostics.update({"unjoined_player_games": sum(missing.values()),
                        "unjoined_by_season": dict(missing),
                        "unjoined_games": [{"season": s, "game_id": gid, "player_games": count,
                                            "reason": (rejected or {}).get((s, gid), "GAME_ID_ABSENT")}
                                           for (s, gid), count in sorted(missing_games.items())],
                        "joined_player_games": sum(composition.values()),
                        "joined_by_season_type": dict(composition),
                        "ordering": "UTC_KICKOFF_24H_PRIOR_LAG",
                        "publication_time_verified": False})
    if missing:
        raise ValueError("UNJOINED_PLAYER_GAMES:" + json.dumps(diagnostics, sort_keys=True))
    out = []
    dropped = 0
    for rows in by.values():
        rows.sort(key=lambda row: row[0])
        # If a player's chronology becomes ambiguous, truncate only at the
        # collision, retaining predictions already made before it.
        cutoff = next((i for i in range(1, len(rows))
                       if rows[i][0] - rows[i-1][0] < timedelta(hours=24)), len(rows))
        # Do not remove the preceding forecast; it was made before ambiguity.
        dropped += len(rows) - cutoff
        for stat, (opp, mn) in ELIG.items():
            ew = ew_opp = None
            n = 0
            for kickoff, s, gid, totals in rows[:cutoff]:
                y, o = totals.get(stat, 0.0), totals.get(opp, 0.0)
                iso = kickoff.isocalendar()
                calendar_week = iso.year * 100 + iso.week
                if n >= MIN_PRIOR and ew is not None and ew > 0 and ew_opp >= mn:
                    out.append((s, stat, ew, y, calendar_week))
                ew = y if ew is None else ALPHA * y + (1 - ALPHA) * ew
                ew_opp = o if ew_opp is None else ALPHA * o + (1 - ALPHA) * ew_opp
                n += 1
    diagnostics["truncated_player_games"] = dropped
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", help="folder with player_stats_<season>.csv")
    ap.add_argument("--train", default="2014-2021")
    ap.add_argument("--holdout", default="2022-2025")
    ap.add_argument("--out")
    ap.add_argument("--schedule-dir", help="pinned cfb_schedules_<season>.csv directory")
    a = ap.parse_args(argv)
    t0, t1 = map(int, a.train.split("-")); h0, h1 = map(int, a.holdout.split("-"))
    if not t0 <= t1 < h0 <= h1:
        ap.error('training seasons must strictly precede holdout seasons')
    # A missing or empty season must not silently shorten the advertised
    # training/holdout interval or interrupt the prior-opportunity history.
    paths = {s: os.path.join(a.dir, f"player_stats_{s}.csv")
             for s in range(t0, h1 + 1)}
    missing = [s for s, p in paths.items() if not os.path.isfile(p)]
    if missing:
        ap.error(f"missing required player-stat seasons: {missing}")
    games, coverage = {}, {}
    for s, p in paths.items():
        season_games = aggregate(p)
        if not season_games:
            ap.error(f"no usable player-games for required season {s}")
        if any(key[0] != s for key in season_games):
            ap.error(f"player-stat season mismatch in {p}")
        coverage[str(s)] = len(season_games)
        games.update(season_games)
    chronology = {}
    if not a.schedule_dir:
        ap.error("verified schedule directory required for chronology-correct replay")
    try:
        rejected = {}
        schedule, hashes = load_schedule(a.schedule_dir, paths, rejected=rejected)
        chronology["source_commit"] = SCHEDULE_SOURCE_COMMIT
        chronology["schedule_hashes"] = hashes
        fc = schedule_forecasts(games, schedule, chronology, rejected=rejected)
    except (OSError, ValueError) as error:
        ap.error(str(error))
    rep = {"schema": "sportsedge-cfb-prop-variance-v3-schedule-chronology", "alpha": ALPHA, "min_prior": MIN_PRIOR, "eligibility": "PRIOR_OPPORTUNITY_EWMA",
           "train": [t0, t1], "holdout": [h0, h1], "line_source": "PROXY_LINES_NOT_SPORTSBOOK",
           "status": "PAPER_RESEARCH_ONLY", "player_games": len(games),
           "observed_player_games_by_season": coverage, "stats": {}}
    rep["chronology"] = chronology
    for stat in ELIG:
        train = [(f, y) for s, st, f, y, w in fc if st == stat and t0 <= s <= t1]
        test = [(f, y) for s, st, f, y, w in fc if st == stat and h0 <= s <= h1]
        if len(train) < 500 or len(test) < 200:
            rep["stats"][stat] = {"state": "INSUFFICIENT_SAMPLE", "train": len(train), "test": len(test)}
            continue
        a_, b_ = fit_power(train)
        mf = sum(f for f, _ in test) / len(test)
        rmse = math.sqrt(sum((y - f) ** 2 for f, y in test) / len(test))
        frac = CFB_PINNED_FRAC[stat]
        bins = ratio_bins(train)
        shared = common_ratio_support(test, bins)
        excluded = [f for f, _ in test if not any(lo <= f < hi for lo, hi in bins)]
        paired = {"holdout_n": len(shared), "excluded_n": len(excluded),
                  "excluded_forecast_range": [min(excluded), max(excluded)] if excluded else None}
        if shared:
            paired["week_bootstrap"] = paired_week_bootstrap([(s, w, f, y) for s, st, f, y, w in fc if st == stat and h0 <= s <= h1], bins, frac)
            paired["power_normal_week_bootstrap"] = paired_week_bootstrap([(s, w, f, y) for s, st, f, y, w in fc if st == stat and h0 <= s <= h1], bins, frac, power=(a_, b_))
            cluster_counts = defaultdict(int)
            for season, st, f, y, week in fc:
                if st == stat and h0 <= season <= h1 and any(lo <= f < hi for lo, hi in bins):
                    cluster_counts[f"{season}:{week}"] += 1
            paired["cluster_player_games"] = dict(sorted(cluster_counts.items()))
            paired.update({
                "pinned_fixed_frac_normal": evaluate(shared, lambda f: frac * f),
                "train_power_law_normal": evaluate(shared, lambda f: a_ * f ** b_),
                "train_empirical_ratio": evaluate(shared, bins=bins),
            })
        rep["stats"][stat] = {
            "train_n": len(train), "holdout_n": len(test), "common_support": paired, "holdout_mean_forecast": round(mf, 2),
            "holdout_mae": round(sum(abs(y - f) for f, y in test) / len(test), 2),
            "holdout_rmse": round(rmse, 2),
            "holdout_signed_bias_y_minus_f": round(sum(y - f for f, y in test) / len(test), 2),
            "holdout_median_ratio": round(sorted(y / f for f, y in test)[len(test) // 2], 3),
            "pinned_frac": frac, "implied_frac_at_mean": round(rmse / mf, 3),
            "power_fit_train": {"a": round(a_, 4), "b": round(b_, 4)},
            "pinned_fixed_frac_normal": evaluate(test, lambda f: frac * f),
            "train_power_law_normal": evaluate(test, lambda f: a_ * f ** b_),
            "train_empirical_ratio": evaluate(test, bins=ratio_bins(train)),
        }
    js = json.dumps(rep, indent=1)
    if a.out:
        open(a.out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
