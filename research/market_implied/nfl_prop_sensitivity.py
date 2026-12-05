"""Offline, aggregate-only diagnostic for two fixed DK source files. Not consensus."""
import argparse
import csv
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .devig import METHODS, devig_all


# Capture manifest from nfl_prop_market_baseline_20261205.json at 09a1d831.
CAPTURES = {
    "nfl_props_20261129_morning.csv": "054b97f8b17fd4bbde375c30b3d76599d05e5a0383268b9a155c57832c48da7a",
    "nfl_props_20261203_primetime_close.csv": "e71a0f54e61faf9089a90d11aa9427b6588affe1f2257651c01699f98801b39f",
}


def dispersion(values):
    """Percentage points. p95 is the nearest-rank order statistic."""
    xs = sorted(values)
    if not xs:
        return {"pairs": 0}
    return {"pairs": len(xs), "median_pp": round(median(xs), 6),
            "p95_pp": round(xs[math.ceil(.95 * len(xs)) - 1], 6),
            "max_pp": round(xs[-1], 6)}


def summarize(sources):
    """Accumulate each source row once; no outcome columns are accessed."""
    counts = Counter()
    per_file = defaultdict(Counter)
    market_counts = defaultdict(Counter)
    per_market = defaultdict(list)
    all_spans = []
    method_deltas = defaultdict(list)
    failures = Counter()
    for source, rows in sources:
        for r in rows:
            market = r["market"].strip()
            counts["attempted"] += 1
            if not r["player"].strip():
                status = "not_player_prop"
            elif not market:
                status = "missing_market"
            elif not all(r[k].strip() for k in ("over_price", "under_price")):
                status = "missing_side"
            else:
                methods = devig_all([r["over_price"], r["under_price"]])
                bad = [m for m in METHODS if methods[m].status != "OK"]
                if bad:
                    failures.update(bad)
                    status = "method_rejected"
                else:
                    ps = {m: methods[m].fair[0] for m in METHODS}
                    span = 100 * (max(ps.values()) - min(ps.values()))
                    per_market[market].append(span)
                    all_spans.append(span)
                    for m, p in ps.items():
                        method_deltas[m].append(100 * abs(p - ps["power"]))
                    status = "paired_all_methods"
            counts[status] += 1
            per_file[source][status] += 1
            market_counts[market][status] += 1
    return {"status": "PAPER_0U_NON_COUNTED", "basis": "DK_only_not_external_consensus",
            "unit": "source_quote_row", "counts": dict(counts), "by_capture": dict(per_file),
            "counts_by_market": dict(market_counts),
            "method_rejection_counts": dict(failures), "method_range": dispersion(all_spans),
            "range_by_market": {k: dispersion(v) for k, v in sorted(per_market.items())},
            "absolute_difference_from_power": {m: dispersion(method_deltas[m]) for m in METHODS}}


def audit(directory):
    sources = []
    for name, expected in CAPTURES.items():
        payload = (Path(directory) / name).read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError(f"capture hash mismatch: {name}")
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
        sources.append((name, reader))
    return {**summarize(sources), "capture_sha256": CAPTURES}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture_directory")
    print(json.dumps(audit(parser.parse_args().capture_directory), indent=2, sort_keys=True))
