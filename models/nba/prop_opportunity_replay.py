"""Retrospective NBA player-prop comparisons from offline player-game CSVs."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import nullcontext
import csv
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from models.nba.sportsedge_nba_model import am_to_dec, p_over, prop_mean, prop_sd


STATS = ("PTS", "REB", "AST", "3PM", "PRA")
TRACKING = {"REB": "rebound_chances", "AST": "potential_assists"}
BOX_COLUMNS = {
    "game_id", "game_date", "season_type", "player_id", "did_not_play", "minutes",
    "pts", "trb", "ast", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta",
}
QUOTE_COLUMNS = {
    "game_id", "player_id", "stat", "book", "line", "over_price", "under_price",
    "snapshot_utc", "tipoff_utc",
}
EASTERN = ZoneInfo("America/New_York")
PRIOR_DAYS = 2


def _count(value):
    count = int(value)
    if count < 0:
        raise ValueError("negative count")
    return count


def _read_rows(reader, required):
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError(f"missing columns: {sorted(required - set(reader.fieldnames or ()))}")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("duplicate input columns")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"column count mismatch at line {reader.line_num}")
        yield row


def _identity(row):
    key = (row["game_id"].strip(), row["player_id"].strip())
    if not all(key):
        raise ValueError("missing game or player ID")
    return key


def _boxes(reader):
    games, seen, game_dates = defaultdict(list), set(), {}
    for row in _read_rows(reader, BOX_COLUMNS):
        if row["season_type"] != "Regular Season":
            continue
        day = date.fromisoformat(row["game_date"])
        season = day.year if day.month >= 9 else day.year - 1
        key = _identity(row)
        if key in seen or game_dates.setdefault(key[0], day) != day:
            raise ValueError(f"duplicate player-game or conflicting game date: {key}")
        seen.add(key)
        dnp = row["did_not_play"].lower()
        if dnp == "true":
            continue
        if dnp != "false":
            raise ValueError(f"unknown participation: {key}")
        minutes = float(row["minutes"])
        if not 0 <= minutes <= 75:
            raise ValueError(f"invalid minutes: {key}")
        pts, reb, ast, fgm, fga, threes, three_a, ftm, fta = (
            _count(row[k]) for k in ("pts", "trb", "ast", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta")
        )
        two_m, two_a = fgm - threes, fga - three_a
        if not (0 <= two_m <= two_a and threes <= three_a and ftm <= fta
                and pts == 2 * two_m + 3 * threes + ftm):
            raise ValueError(f"inconsistent shooting counts: {key}")
        outcomes = dict(zip(STATS, (pts, reb, ast, threes, pts + reb + ast)))
        attempts = {"two": (two_m, two_a), "three": (threes, three_a), "free": (ftm, fta)}
        for stat, column in TRACKING.items():
            if row.get(column, "").strip():
                attempts[stat] = (outcomes[stat], _count(row[column]))
        games[day].append((key, season, minutes, outcomes, attempts))
    if not games:
        raise ValueError("no regular-season appearances")
    for rows in games.values():
        rows.sort(key=lambda row: row[0])
    return games, game_dates


def _utc(value):
    if not value.endswith("Z"):
        raise ValueError("expected UTC timestamp ending in Z")
    stamp = datetime.fromisoformat(value[:-1] + "+00:00")
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("expected UTC timestamp")
    return stamp.astimezone(timezone.utc)


def _quotes(reader, game_dates):
    quotes = {}
    for row in _read_rows(reader, QUOTE_COLUMNS):
        game, player = _identity(row)
        stat = row["stat"]
        key = (game, player, stat)
        line = float(row["line"])
        over, under = int(row["over_price"]), int(row["under_price"])
        captured, tip = _utc(row["snapshot_utc"]), _utc(row["tipoff_utc"])
        game_day = game_dates.get(game)
        if (row["book"] != "DraftKings" or stat not in STATS
                or not (0 < line < 500 and (2 * line).is_integer())
                or min(abs(over), abs(under)) < 100 or max(abs(over), abs(under)) > 100_000
                or not captured < tip or captured.astimezone(EASTERN).date() != tip.astimezone(EASTERN).date()
                or (game_day is not None and game_day != tip.astimezone(EASTERN).date())):
            raise ValueError(f"invalid DraftKings paired quote: {key}")
        if key in quotes:
            raise ValueError(f"duplicate DraftKings paired quote: {key}")
        over_implied, under_implied = (1 / am_to_dec(price) for price in (over, under))
        quotes[key] = (line, over_implied / (over_implied + under_implied))
    return quotes


def _predictions(history):
    last10 = history[-10:]
    last5 = last10[-5:]
    prior_minutes = sum(g[2] for g in last10)
    if len(last5) < 5 or prior_minutes == 0:
        return {}
    minutes = sum(g[2] for g in last5) / len(last5)
    counts = {stat: sum(g[3][stat] for g in last10) for stat in STATS}
    neutral = {
        "opp": "", "pos": "", "usage": 1, "use": 1, "pace_f": 1, "min": minutes,
        "pts_pm": counts["PTS"] / prior_minutes, "reb_pm": counts["REB"] / prior_minutes,
        "ast_pm": counts["AST"] / prior_minutes, "fg3m_pm": counts["3PM"] / prior_minutes,
    }
    components = {}
    for component in ("two", "three", "free", *TRACKING):
        recent = [g for g in last10 if component in g[4]]
        previous = [g for g in history if component in g[4]]
        if len(recent) < 5 or not sum(g[2] for g in recent):
            continue
        attempts = sum(g[4][component][1] for g in previous)
        if attempts == 0:
            if component not in TRACKING:
                components[component] = 0.0
            continue
        per_minute = sum(g[4][component][1] for g in recent) / sum(g[2] for g in recent)
        conversion = sum(g[4][component][0] for g in previous) / attempts
        components[component] = conversion * per_minute * minutes
    opportunity = {
        "PTS": 2 * components["two"] + 3 * components["three"] + components["free"],
        "3PM": components["three"],
    }
    opportunity.update({stat: components[stat] for stat in TRACKING if stat in components})
    if all(stat in opportunity for stat in ("PTS", "REB", "AST")):
        opportunity["PRA"] = sum(opportunity[s] for s in ("PTS", "REB", "AST"))
    return {
        stat: {
            "season_average": sum(g[3][stat] for g in history) / len(history),
            "last_five": sum(g[3][stat] for g in last5) / len(last5),
            "boxscore_rate": prop_mean(neutral, stat, {}),
            "opportunity": pred,
        }
        for stat, pred in opportunity.items()
    }


def _summarize(stats):
    return {
        name: {
            "n": int(s["n"]),
            **{key: round(math.sqrt(value / s["n"]) if key == "rmse" else value / s["n"], 6)
               for key, value in sorted(s.items()) if key != "n"},
        }
        for name, s in sorted(stats.items())
    }


def replay(box_reader, quote_reader=None):
    games, game_dates = _boxes(box_reader)
    quotes = _quotes(quote_reader, game_dates) if quote_reader is not None else {}
    pending, history = deque(), defaultdict(list)
    scores, market_scores = defaultdict(lambda: defaultdict(Counter)), defaultdict(lambda: defaultdict(Counter))
    reliability = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    coverage, matched, pushes, quote_rows_used = Counter(), Counter(), Counter(), set()
    for day, rows in sorted(games.items()):
        while pending and (day - pending[0][0]).days >= PRIOR_DAYS:
            _, old_rows = pending.popleft()
            for old in old_rows:
                history[old[1], old[0][1]].append(old)
        for key, season, _, actual, _ in rows:
            prior = history[season, key[1]]
            forecasts = _predictions(prior)
            for stat in STATS:
                group = (season, stat)
                coverage[group, "appearances"] += 1
                if len(prior) >= 5:
                    coverage[group, "five_prior_appearances"] += 1
                if stat not in forecasts:
                    continue
                coverage[group, "paired_rows"] += 1
                y = actual[stat]
                for name, value in forecasts[stat].items():
                    error = value - y
                    scores[group][name].update({"n": 1, "mae": abs(error), "rmse": error**2, "bias": error})
                quote_key = (*key, stat)
                if quote_key not in quotes:
                    continue
                quote_rows_used.add(quote_key)
                matched[group] += 1
                line, market_p = quotes[quote_key]
                if y == line:
                    pushes[group] += 1
                    continue
                over_won = int(y > line)
                probabilities = {"draftkings_no_vig": market_p}
                for name, value in forecasts[stat].items():
                    over_p, push_p = p_over(value, prop_sd(stat, value), line)
                    probabilities[name] = over_p / (1 - push_p)
                for name, p in probabilities.items():
                    p = min(1 - 1e-12, max(1e-12, p))
                    realized_p = p if over_won else 1 - p
                    market_scores[group][name].update({
                        "n": 1, "brier": (p - over_won)**2,
                        "log_loss": -math.log(realized_p), "calibration_bias": p - over_won,
                    })
                    reliability[group][name][min(int(p * 5), 4)].update({
                        "n": 1, "mean_p": p, "event_rate": over_won,
                    })
        pending.append((day, rows))
    report = []
    for season in sorted({season for (season, _), _ in coverage}):
        for stat in STATS:
            group = (season, stat)
            cohort = coverage[group, "paired_rows"]
            report.append({
                "season_start": season, "stat": stat, "appearances": coverage[group, "appearances"],
                "five_prior_appearances": coverage[group, "five_prior_appearances"], "paired_rows": cohort,
                "status": "SCORED" if cohort else "NO_PAIRED_FORECASTS",
                "forecast_scores": _summarize(scores[group]), "market_pairs": matched[group],
                "pushes_excluded_from_probability_scores": pushes[group],
                "market_status": (
                    "SCORED" if market_scores[group] else "NO_DK_INPUT" if quote_reader is None
                    else "NO_NON_PUSH_DK_MATCHES"
                ),
                "market_scores": _summarize(market_scores[group]),
                "reliability_bins_by_model": {
                    model: _summarize(bins) for model, bins in sorted(reliability[group].items())
                },
            })
    return {
        "status": "PAPER_0U", "source_authenticated": False, "availability_verified": False,
        "prior_date_separation_days": PRIOR_DAYS, "quote_pairs_input": len(quotes),
        "quote_pairs_without_paired_forecasts": len(quotes) - len(quote_rows_used), "results": report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boxscores", type=Path)
    parser.add_argument("--draftkings", type=Path)
    args = parser.parse_args()
    quote_context = args.draftkings.open(newline="", encoding="utf-8") if args.draftkings else nullcontext()
    with args.boxscores.open(newline="", encoding="utf-8") as boxes, quote_context as quotes:
        report = replay(csv.DictReader(boxes), csv.DictReader(quotes) if quotes is not None else None)
    report["input_sha256"] = {
        kind: sha256(path.read_bytes()).hexdigest()
        for kind, path in (("boxscores", args.boxscores), ("draftkings", args.draftkings)) if path is not None
    }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
