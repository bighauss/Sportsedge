"""Private NFL advanced-input coverage, not pricing, enrollment or validation.

Use only an independently receipt-bound warehouse and already verified player GSIS
IDs. No market prices, per-player records or feature values appear in the report.
"""
from collections import Counter, defaultdict
import csv
from datetime import timedelta
import gzip
import io
import math
import re

from research.nfl_usage_props.usage_props import market_of
from . import warehouse as wh

NGS = {
    "ngs_receiving": ("targets", "avg_separation", "avg_yac_above_expectation",
                      "avg_intended_air_yards", "catch_percentage"),
    "ngs_rushing": ("rush_attempts", "rush_yards_over_expected_per_att",
                    "percent_attempts_gte_eight_defenders"),
}
FAMILY = {"rec_yds": "ngs_receiving", "receptions": "ngs_receiving",
          "rush_yds": "ngs_rushing"}
GSIS = re.compile(r"[0-9]{2}-[0-9]{7}")
GAME_ID = re.compile(r"(\d{4})_(\d{2})_[A-Z]{2,3}_[A-Z]{2,3}")


def _rows(raw, fields, *, zipped=False):
    if zipped:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(20_000_001)
        if len(raw) > 20_000_000:
            raise ValueError("FEED_SIZE_LIMIT")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    head = reader.fieldnames or []
    if len(head) != len(set(head)) or not set(fields) <= set(head):
        raise ValueError("FEED_SCHEMA")
    return reader


def _regular_week(row, season, week):
    return int(row["season"]) == season and 1 <= int(row["week"]) < week


def _ngs(raw, fields, season, week):
    qualified = defaultdict(set)
    seen = set()
    for row in _rows(raw, ("season", "week", "season_type", "player_gsis_id", *fields), zipped=True):
        if row["season_type"] != "REG" or not _regular_week(row, season, week):
            continue
        pid, prior_week = row["player_gsis_id"], int(row["week"])
        if not pid or not GSIS.fullmatch(pid):
            continue
        key = pid, prior_week
        if key in seen:
            raise ValueError("NGS_AMBIGUOUS_PLAYER_WEEK")
        seen.add(key)
        try:
            vals = [float(row[k]) for k in fields]
        except (ValueError, TypeError):
            continue
        if vals[0] > 0 and all(math.isfinite(v) for v in vals):
            qualified[pid].add(prior_week)
    return qualified


def _ftn(raw, season, week):
    prior = set()
    for row in _rows(raw, ("season", "week", "nflverse_game_id", "nflverse_play_id")):
        if not _regular_week(row, season, week):
            continue
        game = GAME_ID.fullmatch(row["nflverse_game_id"] or "")
        play = row["nflverse_play_id"] or ""
        if (not game or tuple(map(int, game.groups())) != (season, int(row["week"]))
                or not play.isascii() or not play.isdigit() or int(play) < 1):
            raise ValueError("FTN_IDENTITY")
        key = row["nflverse_game_id"], int(play)
        if key in prior:
            raise ValueError("FTN_DUPLICATED_PLAY")
        prior.add(key)
    return {"prior_charted_play_rows": len(prior),
            "prior_charted_games": len({g for g, _ in prior})}


def coverage(directory, candidates, *, season, target_week, freeze_utc, capture_utc,
             receipt_utc, prediction_utc, kickoff_utc):
    """Read retained source bytes and emit counts for one verified pregame fixture.

    Clock ordering mirrors N2 intake; this call does not enroll any row.
    FTN counts are charting coverage, not authenticated PBP joins or features.
    """
    if (type(season) is not int or not 2000 <= season <= 2100
            or type(target_week) is not int or not 1 <= target_week <= 22):
        raise ValueError("INVALID_NFL_TARGET")
    clocks = [wh._utc(t) for t in (freeze_utc, capture_utc, receipt_utc, prediction_utc, kickoff_utc)]
    if any(a >= b for a, b in zip(clocks, clocks[1:])):
        raise ValueError("PREGAME_CLOCK_ORDER")

    feeds, eligible = {}, {}
    ftn = f"ftn_charting_{season}"
    for table in (*NGS, ftn):
        try:
            found = wh.as_of(directory, table, freeze_utc)
            if found is None:
                feeds[table] = {"state": "NO_PRE_FREEZE_SOURCE"}
                continue
            receipt, raw = found
            if receipt.get("url") != wh.catalog([season])[table]:
                raise ValueError("UNADMITTED_FEED_URL")
            seen = wh._utc(receipt["observed_utc"])
            # Older warehouse receipts rounded down to whole seconds. Those
            # cannot prove order against a cutoff in that same second.
            if seen.microsecond == 0 and clocks[0] - seen < timedelta(seconds=1):
                raise ValueError("SOURCE_CLOCK_PRECISION_UNPROVEN")
            if table in NGS:
                eligible[table] = _ngs(raw, NGS[table], season, target_week)
                counts = {"qualified_player_week_rows": sum(map(len, eligible[table].values()))}
                state = "NGS_CANDIDATE_INPUT_ONLY"
            else:
                counts = _ftn(raw, season, target_week)
                state = "FTN_COVERAGE_ONLY_NO_PINNED_FIT"
            feeds[table] = {"state": state if any(counts.values()) else "NO_PRIOR_WEEK_ROWS",
                            "observed_utc": receipt["observed_utc"], "source_sha256": receipt["sha256"], **counts}
        except (wh.Reject, csv.Error, OSError, ValueError, KeyError, TypeError):
            feeds[table] = {"state": "SOURCE_REFUSED"}

    tallies = Counter()
    for row in candidates:
        market = row.get("market") if isinstance(row, dict) else None
        if not isinstance(market, str) or not market.strip():
            tallies["MALFORMED_CANDIDATE"] += 1
            continue
        table = FAMILY.get(market_of(market))
        pid = row.get("player_gsis_id")
        if not table:
            state = "OUTSIDE_N2_NGS_PREREG"
        elif not isinstance(pid, str) or not GSIS.fullmatch(pid):
            state = "NO_VERIFIED_PLAYER_ID"
        elif table not in eligible:
            state = feeds[table]["state"]
        elif pid not in eligible[table]:
            state = "NGS_NOT_QUALIFIED"
        else:
            state = "NGS_CANDIDATE_INPUT_ONLY"
        tallies[state] += 1
    return {"status": "PAPER_0U_INPUT_COVERAGE_ONLY", "feeds": feeds,
            "candidate_counts": dict(tallies), "priced": 0, "enrolled": 0}
