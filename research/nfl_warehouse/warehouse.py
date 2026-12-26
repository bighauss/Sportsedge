"""NFL point-in-time warehouse: captures of nflverse public release tables. PAPER / 0u.

Each capture keeps the original bytes (0600 file, 0700 folder, outside the repo), sha256, size, row count
and header for CSVs, and the UTC observation time. Unchanged bytes are recorded as an observation only.
`as_of(dir, table, t)` returns the latest capture observed strictly before t, after re-checking its hash:
this is the only read path a historical fit may use, so no table can leak data published after a prediction.
nflverse files carry no publish timestamp; our observation time is the upper bound on availability.

python research/nfl_warehouse/warehouse.py --seasons 2019-2026 --out DIR [--tables a,b]
"""
import argparse, csv, hashlib, io, json, os, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
SEASONAL = {"injuries": "injuries/injuries_{s}.csv", "snap_counts": "snap_counts/snap_counts_{s}.csv",
            "depth_charts": "depth_charts/depth_charts_{s}.csv", "ftn_charting": "ftn_charting/ftn_charting_{s}.csv",
            "pfr_pass": "pfr_advstats/advstats_week_pass_{s}.csv", "pfr_rush": "pfr_advstats/advstats_week_rush_{s}.csv",
            "pfr_rec": "pfr_advstats/advstats_week_rec_{s}.csv", "pfr_def": "pfr_advstats/advstats_week_def_{s}.csv",
            "pbp": "pbp/play_by_play_{s}.csv", "stats_player_week": "stats_player/stats_player_week_{s}.csv",
            "stats_team_week": "stats_team/stats_team_week_{s}.csv", "rosters_weekly": "weekly_rosters/roster_weekly_{s}.csv"}
SINGLE = {"officials": "officials/officials.csv", "schedules": "schedules/games.csv",
          "ngs_passing": "nextgen_stats/ngs_passing.csv.gz", "ngs_rushing": "nextgen_stats/ngs_rushing.csv.gz",
          "ngs_receiving": "nextgen_stats/ngs_receiving.csv.gz", "contracts": "contracts/historical_contracts.parquet"}


class Reject(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _utc(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise Reject("NAIVE_TIME:" + s)
    return t.astimezone(timezone.utc)


def _stamp(t):
    # Observation time is an availability upper bound. Never round it down.
    return t.isoformat().replace("+00:00", "Z")


def catalog(seasons):
    out = {k: BASE + v for k, v in SINGLE.items()}
    for s in seasons:
        out.update({f"{k}_{s}": BASE + v.format(s=s) for k, v in SEASONAL.items()})
    return out


def receipts(out_dir):
    log = Path(out_dir) / "receipts.jsonl"
    return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []


def _header(raw, url):
    if not url.endswith(".csv"):
        return None, None
    text = raw.decode("utf-8-sig")
    rdr = csv.reader(io.StringIO(text))
    hdr = next(rdr, [])
    return hdr, sum(1 for _ in rdr)


def capture(table, raw, observed_utc, url, out_dir):
    obs = _utc(observed_utc)
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); os.chmod(out, 0o700)
    prev = [r for r in receipts(out) if r["table"] == table]
    if any(_utc(r["observed_utc"]) == obs for r in prev):
        raise Reject("DUPLICATE_CAPTURE_TIME")
    digest = sha(raw); cols, rows = _header(raw, url)
    last = max(prev, key=lambda r: _utc(r["observed_utc"])) if prev else None
    if last and last["sha256"] == digest:
        status, name = "UNCHANGED", last["file"]
    else:
        status = "NEW" if not last or last["columns"] == cols else "NEW_HEADER_CHANGED"
        tdir = out / table; tdir.mkdir(exist_ok=True); os.chmod(tdir, 0o700)
        stamp = obs.strftime("%Y%m%dT%H%M%S")
        if obs.microsecond:
            stamp += f".{obs.microsecond:06d}"
        name = f"{table}/{stamp}Z_{digest[:12]}{Path(url).suffix}"
        (out / name).write_bytes(raw); os.chmod(out / name, 0o600)
    r = {"table": table, "url": url, "file": name, "sha256": digest, "bytes": len(raw), "rows": rows,
         "columns": cols, "observed_utc": _stamp(obs), "status": status,
         "publication_basis": "UPPER_BOUND_LOCAL_OBSERVATION"}
    with open(out / "receipts.jsonl", "a") as f:
        f.write(json.dumps(r, sort_keys=True) + "\n")
    return r


def as_of(out_dir, table, t):
    """(receipt, bytes) of the latest capture observed strictly before t, hash re-checked; None if none."""
    cut = _utc(t)
    prior = [r for r in receipts(out_dir) if r["table"] == table and _utc(r["observed_utc"]) < cut]
    if not prior:
        return None
    r = max(prior, key=lambda r: _utc(r["observed_utc"]))
    raw = (Path(out_dir) / r["file"]).read_bytes()
    if sha(raw) != r["sha256"]:
        raise Reject("STORED_FILE_HASH_MISMATCH:" + r["file"])
    return r, raw


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tables", default="")
    x = ap.parse_args(argv)
    a, _, b = x.seasons.partition("-"); seasons = range(int(a), int(b or a) + 1)
    cat = catalog(seasons); want = set(filter(None, x.tables.split(",")))
    summary = {}
    for table, url in sorted(cat.items()):
        if want and table not in want and table.rsplit("_", 1)[0] not in want:
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sportsedge-paper-research"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = resp.read()
            r = capture(table, raw, _stamp(datetime.now(timezone.utc)), url, x.out)
            summary[table] = f"{r['status']} rows={r['rows']} bytes={r['bytes']}"
        except Exception as e:  # report every attempted table; nothing silently dropped
            summary[table] = f"FAILED {type(e).__name__}: {getattr(e, 'code', '') or e}"
        time.sleep(1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
