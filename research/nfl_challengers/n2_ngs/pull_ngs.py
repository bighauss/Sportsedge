#!/usr/bin/env python3
"""NGS pull — nflverse public Next Gen Stats release (owner-approved, Dec 6, 2026).
Downloads the three release parquets, verifies them, and appends one manifest line
per file to ngs_manifest.jsonl: UTC fetch time, sha256, bytes, rows, max(season, week).
Raw parquets stay local in this dir. Fails closed (exit != 0, nothing appended) on:
empty/truncated download, unreadable parquet, missing required columns, week regression
vs the previous manifest entry for that file. PAPER / 0u. No credentials.
"""
import hashlib, json, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://github.com/nflverse/nflverse-data/releases/download/nextgen_stats/"
FILES = {
    "receiving": ("ngs_receiving.parquet", {"player_gsis_id", "season", "week", "avg_separation",
                                            "avg_yac_above_expectation", "avg_intended_air_yards",
                                            "catch_percentage", "targets"}),
    "rushing": ("ngs_rushing.parquet", {"player_gsis_id", "season", "week",
                                        "rush_yards_over_expected_per_att",
                                        "percent_attempts_gte_eight_defenders", "rush_attempts"}),
    "passing": ("ngs_passing.parquet", {"player_gsis_id", "season", "week"}),
}
UA = {"User-Agent": "Mozilla/5.0 (SportsEdge research; contact owner)"}


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def fail(msg):
    print(f"PULL_FAIL_CLOSED: {msg}", file=sys.stderr)
    sys.exit(2)


def validate_parquet(path, required_cols):
    """Return (rows, max_season, max_week) or raise ValueError with a named reason.
    Fail-closed checks: size floor, readable parquet, required columns, non-empty."""
    import pandas as pd
    blob = Path(path).read_bytes()
    if len(blob) < 10_000:
        raise ValueError(f"suspiciously small ({len(blob)} bytes) — truncated or error page")
    try:
        df = pd.read_parquet(path)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"unreadable parquet ({e})") from e
    missing = set(required_cols) - set(df.columns)
    if missing:
        raise ValueError(f"schema change, missing columns {sorted(missing)}")
    if len(df) == 0:
        raise ValueError("zero rows")
    weekly = df[df["week"] > 0]
    max_season = int(df["season"].max())
    max_week = int(weekly[weekly["season"] == max_season]["week"].max()) if len(weekly) else 0
    return len(df), max_season, max_week


def main():
    import pandas as pd
    manifest_path = HERE / "ngs_manifest.jsonl"
    prev = {}
    if manifest_path.exists():
        for line in manifest_path.read_text().splitlines():
            if line.strip():
                e = json.loads(line)
                prev[e["file"]] = e
    fetched = datetime.now(timezone.utc).isoformat()
    entries = []
    for kind, (fname, required_cols) in FILES.items():
        url = BASE + fname
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                blob = resp.read()
        except Exception as e:  # noqa: BLE001
            fail(f"{fname}: download error {e}")
        tmp = HERE / (fname + ".tmp")
        tmp.write_bytes(blob)
        try:
            n_rows, max_season, max_week = validate_parquet(tmp, required_cols)
        except ValueError as e:
            tmp.unlink(missing_ok=True)
            fail(f"{fname}: {e}")
        p = prev.get(fname)
        if p and (max_season, max_week) < (p["max_season"], p["max_week"]):
            tmp.unlink(missing_ok=True)
            fail(f"{fname}: week regression {p['max_season']}w{p['max_week']} -> {max_season}w{max_week} (rewrite?)")
        tmp.replace(HERE / fname)
        entries.append(dict(file=fname, kind=kind, url=url, fetched_utc=fetched,
                            sha256=sha256(blob), bytes=len(blob), rows=int(n_rows),
                            max_season=max_season, max_week=max_week))
        print(f"{fname}: {len(blob)} bytes, {n_rows} rows, max {max_season} week {max_week}, sha256 {entries[-1]['sha256'][:12]}…")
    with manifest_path.open("a") as fh:
        for e in entries:
            fh.write(json.dumps(e) + "\n")
    print(f"manifest appended: {len(entries)} entries -> {manifest_path}")


if __name__ == "__main__":
    # No-arg contract (Rusty Bill run, Dec 6, 2026): the cron invokes this
    # script bare. Any argument -- including a --help probe -- previously
    # performed a full live pull; refuse instead, before anything is
    # downloaded or appended.
    if len(sys.argv) > 1:
        print(f"pull_ngs.py takes no arguments (got {sys.argv[1:]}); "
              "refusing to pull.", file=sys.stderr)
        sys.exit(2)
    main()
