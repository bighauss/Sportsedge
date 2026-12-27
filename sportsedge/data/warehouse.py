"""Sport-neutral point-in-time data warehouse and feature store. PAPER / 0u, research only.

Storage is research/nfl_warehouse/warehouse.py unchanged: original bytes in a private folder outside
the repo, sha256, UTC observation time, and `as_of`, which only returns a capture observed strictly
before the cutoff after re-checking its hash. This module adds what is not NFL-specific:

  SOURCES    registry of the free release files each sport uses, with licence and attribution;
  store      capture bytes under a registered source and write a provenance line beside the receipt;
  check      required columns, duplicate keys, freshness;
  Features   append-only feature values, each with the time it became available.

A file downloaded today is not a historical capture: past-season tables were revised after the games
they describe. A feature built from them carries basis RECONSTRUCTED and is refused by default.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import urllib.request

from research.nfl_warehouse import warehouse as W

Reject = W.Reject
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download/"
SDV = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
CC_BY = "CC BY 4.0"
NFLVERSE_BY = "nflverse (github.com/nflverse/nflverse-data)"
SDV_BY = "SportsDataverse (github.com/sportsdataverse/sportsdataverse-data)"


@dataclass(frozen=True)
class Source:
    id: str
    sport: str
    path: str                 # "{s}" is the season; no "{s}" means one file for all seasons
    key: tuple                # natural key: one row each
    licence: str = CC_BY
    attribution: str = NFLVERSE_BY
    base: str = NFLVERSE
    max_age_hours: int = 36   # in season; older than this is reported STALE

    def url(self, season=None):
        if ("{s}" in self.path) != (season is not None):
            raise Reject("SEASON_REQUIRED" if season is None else "SOURCE_HAS_NO_SEASON")
        return self.base + self.path.format(s=season)


def _nfl(i, path, *key, **kw):
    return Source("nfl_" + i, "NFL", path, key, **kw)


def _sdv(i, sport, path, *key):
    return Source(i, sport, path, key, attribution=SDV_BY, base=SDV)


_MBB = "espn_mens_college_basketball_"
SOURCES = {s.id: s for s in (
    _nfl("schedules", "schedules/games.csv", "game_id"),
    _nfl("pbp", "pbp/play_by_play_{s}.parquet", "game_id", "play_id"),
    _nfl("player_week", "stats_player/stats_player_week_{s}.parquet", "player_id", "season", "week", "season_type"),
    _nfl("snap_counts", "snap_counts/snap_counts_{s}.parquet", "game_id", "pfr_player_id"),
    _nfl("injuries", "injuries/injuries_{s}.parquet", "season", "game_type", "team", "week", "gsis_id"),
    _nfl("rosters_weekly", "weekly_rosters/roster_weekly_{s}.parquet", "season", "week", "team", "gsis_id"),
    _nfl("depth_charts", "depth_charts/depth_charts_{s}.parquet"),
    _nfl("pfr_def", "pfr_advstats/advstats_week_def_{s}.parquet", "game_id", "pfr_player_id"),
    _nfl("pfr_pass", "pfr_advstats/advstats_week_pass_{s}.parquet", "game_id", "pfr_player_id"),
    _nfl("players", "players/players.parquet", "gsis_id"),
    _nfl("ftn_charting", "ftn_charting/ftn_charting_{s}.parquet", "nflverse_game_id", "nflverse_play_id",
         licence="CC BY-SA 4.0", attribution="FTN Data via nflverse"),
    _sdv("cbb_schedule", "CBB", _MBB + "schedules/mbb_schedule_{s}.parquet", "id"),
    _sdv("cbb_pbp", "CBB", _MBB + "pbp/play_by_play_{s}.parquet", "id"),
    _sdv("cbb_player_box", "CBB", _MBB + "player_boxscores/player_box_{s}.parquet", "game_id", "athlete_id"),
    _sdv("cbb_team_box", "CBB", _MBB + "team_boxscores/team_box_{s}.parquet", "game_id", "team_id"),
    _sdv("cfb_drives", "CFB", "espn_cfb_drives/drives_{s}.parquet", "drive_id"),
    _sdv("cfb_player_box", "CFB", "espn_cfb_player_box/player_box_{s}.parquet", "game_id", "athlete_id", "category"),
    _sdv("cfb_linescores", "CFB", "espn_cfb_linescores/linescores_{s}.parquet", "game_id", "team_id", "period"),
    _sdv("mlb_schedule", "MLB", "mlb_schedules/mlb_schedule_{s}.parquet", "game_pk", "game_date"),
    _sdv("mlb_pbp", "MLB", "mlb_pbp/mlb_pbp_{s}.parquet", "game_pk", "at_bat_index"),
    _sdv("mlb_runners", "MLB", "mlb_runners/mlb_runners_{s}.parquet"),
    _sdv("mlb_officials", "MLB", "mlb_officials/mlb_officials_{s}.parquet", "game_pk", "official_id"),
    _sdv("mlb_statcast", "MLB", "mlb_statcast/mlb_statcast_{s}.parquet", "game_pk", "at_bat_number", "pitch_number"),
)}
# PGA has no registered source: strokes gained is paid and tour data is licensed (docs/PGA_DATA_SOURCES.md).


def _source(source_id):
    if source_id not in SOURCES:
        raise Reject("SOURCE_NOT_REGISTERED:" + str(source_id))
    return SOURCES[source_id]


def table_name(source_id, season=None):
    return source_id if season is None else f"{source_id}_{season}"


def store(root, source_id, raw, observed_utc, season=None):
    """Capture original bytes; returns the receipt plus provenance."""
    src = _source(source_id)
    if not isinstance(raw, bytes) or not raw:
        raise Reject("EMPTY_PAYLOAD")
    r = W.capture(table_name(source_id, season), raw, observed_utc, src.url(season), root)
    p = {"table": r["table"], "sha256": r["sha256"], "observed_utc": r["observed_utc"], "source_id": source_id,
         "sport": src.sport, "licence": src.licence, "attribution": src.attribution, "url": r["url"]}
    with open(Path(root) / "provenance.jsonl", "a") as f:
        f.write(json.dumps(p, sort_keys=True) + "\n")
    return {**r, **p}


def fetch(root, source_id, season=None, *, opener=urllib.request.urlopen, now=None):
    """Download one registered file and store it. Only registry URLs can be requested."""
    req = urllib.request.Request(_source(source_id).url(season), headers={"User-Agent": "sportsedge-paper-research"})
    with opener(req, timeout=300) as resp:
        raw = resp.read()
    return store(root, source_id, raw, W._stamp(now or datetime.now(timezone.utc)), season)


def as_of(root, source_id, cutoff_utc, season=None):
    """(receipt, bytes) observed strictly before the cutoff. Refuses when there is none."""
    _source(source_id)
    got = W.as_of(root, table_name(source_id, season), cutoff_utc)
    if got is None:
        raise Reject("NO_CAPTURE_BEFORE_CUTOFF:" + table_name(source_id, season))
    return got


def read_table(raw, url):
    """pandas frame of stored bytes (csv, csv.gz, parquet)."""
    import pandas as pd
    if url.endswith(".parquet"):
        return pd.read_parquet(io.BytesIO(raw))
    return pd.read_csv(io.BytesIO(raw), compression="gzip" if url.endswith(".gz") else None, low_memory=False)


def check(frame, source_id, *, observed_utc=None, now_utc=None):
    """Quality report. ok is False on a missing key column or a duplicated key; staleness is reported."""
    src = _source(source_id)
    missing = [k for k in src.key if k not in frame.columns]
    out = {"source_id": source_id, "rows": len(frame), "missing_columns": missing, "duplicate_rows": None,
           "null_key_rows": None, "age_hours": None, "freshness": "NOT_CHECKED"}
    if src.key and not missing:
        nulls = frame[list(src.key)].isna().any(axis=1)
        out["null_key_rows"] = int(nulls.sum())
        out["duplicate_rows"] = int(frame[~nulls].duplicated(list(src.key)).sum())
    if observed_utc is not None and now_utc is not None:
        age = (W._utc(now_utc) - W._utc(observed_utc)).total_seconds() / 3600
        if age < 0:
            raise Reject("OBSERVED_IN_FUTURE")
        out.update(age_hours=age, freshness="STALE" if age > src.max_age_hours else "FRESH")
    out["ok"] = len(frame) > 0 and not missing and not out["duplicate_rows"]
    return out


# -- feature store ----------------------------------------------------------------------------------
CAPTURED, RECONSTRUCTED = "CAPTURED", "RECONSTRUCTED"


@dataclass(frozen=True)
class Feature:
    """available_utc: for CAPTURED, when we observed the source; for RECONSTRUCTED, when the last game
    it uses had ended (a claim about the event, not about when the number was published)."""
    sport: str
    entity: str
    name: str
    value: float
    available_utc: str
    basis: str
    source_sha256: str
    code_version: str


class Features:
    """Append-only JSONL. A value can be superseded by a later one, never edited."""

    def __init__(self, path):
        self.path = Path(path)
        self._rows = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                self._take(Feature(**json.loads(line)))

    def _take(self, f):
        if f.basis not in (CAPTURED, RECONSTRUCTED):
            raise Reject("FEATURE_BASIS_REQUIRED")
        if isinstance(f.value, bool) or not isinstance(f.value, (int, float)) or not math.isfinite(f.value):
            raise Reject("FEATURE_VALUE_NOT_FINITE")
        if len(f.source_sha256) != 64 or not f.code_version or not f.entity or not f.name:
            raise Reject("FEATURE_PROVENANCE_REQUIRED")
        t = W._utc(f.available_utc)
        got = self._rows.setdefault((f.sport, f.entity, f.name), {})
        if (t, f.basis) in got:
            if got[(t, f.basis)] == f:
                return False
            raise Reject("FEATURE_CONFLICT_SAME_TIME")
        got[(t, f.basis)] = f
        return True

    def add(self, features):
        """Validates every row before writing any. Returns the number of new rows."""
        saved = {k: dict(v) for k, v in self._rows.items()}
        try:
            new = [f for f in features if self._take(f)]
        except (Reject, ValueError, TypeError, AttributeError):
            self._rows = saved
            raise
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as fh:
            for f in new:
                fh.write(json.dumps(asdict(f), sort_keys=True, allow_nan=False) + "\n")
        return len(new)

    def get(self, sport, entity, name, cutoff_utc, *, allow_reconstructed=False):
        """Latest value available strictly before the cutoff, or Reject with the reason."""
        cut = W._utc(cutoff_utc)
        rows = self._rows.get((sport, entity, name), {})
        before = {k: f for k, f in rows.items() if k[0] < cut}
        usable = {k: f for k, f in before.items() if allow_reconstructed or f.basis == CAPTURED}
        if not usable:
            why = "ONLY_RECONSTRUCTED" if before else "ONLY_LATER_VALUES" if rows else "NOT_STORED"
            raise Reject(f"FEATURE_{why}:{sport}|{entity}|{name}")
        return usable[max(usable, key=lambda k: (k[0], k[1] == CAPTURED))]

    def vector(self, sport, wanted, cutoff_utc, *, allow_reconstructed=False):
        """wanted: [(entity, name)]. All or nothing. Returns values and the sha256 an engine passes to
        JointDraws(inputs_sha256=...)."""
        got = [self.get(sport, e, n, cutoff_utc, allow_reconstructed=allow_reconstructed) for e, n in wanted]
        body = json.dumps([asdict(f) for f in got], sort_keys=True, allow_nan=False)
        return {"values": {(f.entity, f.name): f.value for f in got}, "basis": sorted({f.basis for f in got}),
                "latest_available_utc": max(got, key=lambda f: W._utc(f.available_utc)).available_utc if got else None,
                "inputs_sha256": hashlib.sha256(body.encode()).hexdigest()}
