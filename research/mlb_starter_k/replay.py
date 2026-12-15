"""Chronological retrospective starter-K comparison, independent of prices.

The information used here was obtained free of charge from and is copyrighted
by Retrosheet. Interested parties may contact Retrosheet at 20 Sunset Rd.,
Newark, DE 19711.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import io
from itertools import groupby
import json
from math import ceil, sqrt
from pathlib import Path
from random import Random
from statistics import mean


def read_starts(raw):
    rows = []
    seen = set()
    game_dates = {}
    game_starter_counts = Counter()
    required = {"date", "gid", "id", "p_k", "p_bfp", "gametype", "p_gs", "stattype"}
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    if (not reader.fieldnames or not required <= set(reader.fieldnames)
            or len(reader.fieldnames) != len(set(reader.fieldnames))):
        raise ValueError("INVALID_HEADER")
    for row in reader:
        if None in row or any(row[k] is None for k in required):
            raise ValueError("INVALID_START")
        if (row["gametype"], row["p_gs"], row["stattype"]) != ("regular", "1", "value"):
            continue
        date, game, pitcher = row["date"], row["gid"], row["id"]
        try:
            if any(not v.isascii() or not v.isdecimal() or len(v) > 6
                   for v in (row["p_k"], row["p_bfp"])):
                raise ValueError
            k, bf = int(row["p_k"]), int(row["p_bfp"])
            if len(date) != 8 or not date.isascii() or not date.isdecimal():
                raise ValueError
            datetime.strptime(date, "%Y%m%d")
        except (TypeError, ValueError):
            raise ValueError("INVALID_START") from None
        if (not game or not pitcher or game != game.strip() or pitcher != pitcher.strip()
                or not 0 <= k <= bf or bf <= 0):
            raise ValueError("INVALID_START")
        key = (game, pitcher)
        if key in seen:
            raise ValueError("DUPLICATE_START")
        if game_dates.setdefault(game, date) != date:
            raise ValueError("STARTER_GAME_DATE_CONFLICT")
        game_starter_counts[game] += 1
        if game_starter_counts[game] > 2:
            raise ValueError("TOO_MANY_GAME_STARTERS")
        seen.add(key)
        rows.append((int(date), game, pitcher, k, bf))
    return sorted(rows)


def _metrics(rows, arm):
    errors = [r[arm] - r[0] for r in rows]
    return {"MAE": mean(map(abs, errors)), "RMSE": sqrt(mean(e*e for e in errors)),
            "bias": mean(errors)} if errors else None


def crossed_interval(cells, *, draws=20000):
    """Pigeonhole sensitivity on observed date×pitcher cells; not a live gate."""
    dates = sorted({d for d, _ in cells})
    pitchers = sorted({p for _, p in cells})
    info = {"dates": len(dates), "pitchers": len(pitchers),
            "draws": 0, "empty_draws": 0, "interval": None}
    if len(dates) < 2 or len(pitchers) < 2:
        return info
    rng = Random(1776)
    samples = []
    for _ in range(draws):
        date_counts = Counter(rng.choices(dates, k=len(dates)))
        pitcher_counts = Counter(rng.choices(pitchers, k=len(pitchers)))
        weighted_sum, weighted_n = 0.0, 0
        for (date, pitcher), (delta_sum, n) in cells.items():
            w = date_counts[date] * pitcher_counts[pitcher]
            weighted_sum += w * delta_sum
            weighted_n += w * n
        if weighted_n:
            samples.append(weighted_sum / weighted_n)
    info.update(draws=draws, empty_draws=draws-len(samples))
    if len(samples) >= 2:
        samples.sort()
        info["interval"] = [samples[int(.025 * len(samples))],
                            samples[ceil(.975 * len(samples)) - 1]]
    return info


def compare_starts(rows, *, start_date):
    """Fit on earlier dates in one season; resample dates, not starts."""
    starts = sorted(rows)
    season = start_date // 10000
    if any(date // 10000 != season for date, *_ in starts):
        raise ValueError("PITCHING_SEASON_MISMATCH")
    seen = set()
    for _, game, pitcher, _, _ in starts:
        key = (game, pitcher)
        if key in seen:
            raise ValueError("DUPLICATE_START")
        seen.add(key)
    prior = defaultdict(list)
    target = 0
    paired = []
    daily_blocks = []
    cells = {}
    for date, group in groupby(starts, key=lambda r: r[0]):
        batch, errors = list(group), []
        if date >= start_date:
            for _, _, pitcher, k, _ in batch:
                target += 1
                past = prior[pitcher]
                if len(past) < 8:
                    continue
                base = mean(x for x, _ in past[-8:])
                rate = sum(x for x, _ in past[-20:]) / sum(y for _, y in past[-20:])
                challenge = rate * mean(y for _, y in past[-5:])
                paired.append((k, base, challenge))
                delta = abs(challenge-k) - abs(base-k)
                errors.append(delta)
                cell = (date, pitcher)
                old_delta, old_n = cells.get(cell, (0.0, 0))
                cells[cell] = (old_delta+delta, old_n+1)
        if errors:
            daily_blocks.append((sum(errors), len(errors)))
        for _, _, pitcher, k, bf in batch:
            prior[pitcher].append((k, bf))
    ci = None
    if len(daily_blocks) >= 2:
        rng = Random(1776)
        samples = []
        for _ in range(20000):
            draw = rng.choices(daily_blocks, k=len(daily_blocks))
            samples.append(sum(x for x, _ in draw) / sum(y for _, y in draw))
        samples.sort()
        ci = [samples[500], samples[19499]]
    return {
        "starts": len(starts), "target": target, "matched": len(paired),
        "held": target-len(paired), "date_clusters": len(daily_blocks),
        "baseline": _metrics(paired, 1), "challenger": _metrics(paired, 2),
        "delta_mae": sum(x for x, _ in daily_blocks)/len(paired) if paired else None,
        "paired_date_boot_95": ci,
        "paired_date_pitcher_sensitivity_95": crossed_interval(cells),
        "status": "RETROSPECTIVE_KNOWN_STARTER_RESEARCH_ONLY",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pitching_csv", type=Path)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--pitching-sha256", required=True)
    a = p.parse_args()
    raw = a.pitching_csv.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != a.pitching_sha256:
        p.error("PITCHING_SHA256_MISMATCH")
    starts = read_starts(raw)
    if not starts or any(r[0]//10000 != a.season for r in starts):
        p.error("PITCHING_SEASON_MISMATCH")
    print(json.dumps({"season": a.season, "source_sha256": sha,
                      **compare_starts(starts, start_date=a.season*10000+701)}, sort_keys=True))


if __name__ == "__main__":
    main()
