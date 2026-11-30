#!/usr/bin/env python3
"""Independent NFL closing-line benchmark. RETROSPECTIVE / PAPER / 0u.

No SportsEdge model imports. Does not authenticate data vintages or odds.
Input: original or explicitly reconstructed nflverse games CSV (2015-25).
Usage: python independent_nfl_benchmark.py games.csv
       python independent_nfl_benchmark.py --self-test
"""
import argparse
import csv
import hashlib
import io
import json
import math
import random
from pathlib import Path
from collections import defaultdict


def mean(xs):
    return math.fsum(xs) / len(xs)


def load(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    fields = {"game_id", "season", "week", "home_score", "away_score",
              "result", "total", "spread_line", "total_line", "location"}
    if not fields.issubset(reader.fieldnames or []):
        raise ValueError("missing required columns")
    rows = []
    seen = set()
    for r in reader:
        if None in r or any(r[k] is None for k in fields):
            raise ValueError("malformed CSV row")
        if not r["home_score"] or not r["away_score"]:
            raise ValueError("non-final row: filter explicitly before evaluation")
        gid = r["game_id"]
        if not gid or gid in seen:
            raise ValueError("missing or duplicate game id")
        seen.add(gid)
        h, a = int(r["home_score"]), int(r["away_score"])
        if min(h, a) < 0 or h - a != int(r["result"]) or h + a != int(r["total"]):
            raise ValueError("score arithmetic mismatch")
        season, week = int(r["season"]), int(r["week"])
        if not r["location"]:
            raise ValueError("missing location")
        if 2015 <= season <= 2025:
            rows.append((gid, season, week, h-a, h+a, r["location"],
                         r["spread_line"], r["total_line"]))
    return rows


def evaluate(data, draws=10000, seed=123456789):
    if draws < 100:
        raise ValueError("at least 100 bootstrap draws required")
    rows = load(data)
    train = [r for r in rows if r[1] < 2021]
    test = [r for r in rows if r[1] >= 2021]
    if not train or not test:
        raise ValueError("empty train or test cohort")
    m0, t0 = mean([r[3] for r in train]), mean([r[4] for r in train])
    blocks = defaultdict(list)
    errors = []
    for gid, season, week, margin, total, location, ml, tl in test:
        if not ml or not tl:
            raise ValueError("missing market line: no silent cohort changes")
        ml, tl = float(ml), float(tl)
        if not math.isfinite(ml) or not math.isfinite(tl):
            raise ValueError("nonfinite market line")
        em, et = abs(margin-ml), abs(total-tl)
        bm = abs(margin-(0 if location == "Neutral" else m0))
        bt = abs(total-t0)
        errors.append((em, et, bm, bt))
        blocks[(season, week)].append((bm-em, bt-et))
    groups = [(len(v), math.fsum(x[0] for x in v),
               math.fsum(x[1] for x in v)) for _, v in sorted(blocks.items())]
    rng = random.Random(seed)
    dm, dt = [], []
    for _ in range(draws):
        sampled = rng.choices(groups, k=len(groups))
        n = sum(x[0] for x in sampled)
        dm.append(math.fsum(x[1] for x in sampled)/n)
        dt.append(math.fsum(x[2] for x in sampled)/n)
    def interval(x):
        x.sort()
        return [x[int(.025*draws)], x[int(.975*draws)-1]]
    return {"status": "RETROSPECTIVE_PAPER_0U", "input_sha256": hashlib.sha256(data).hexdigest(),
            "train_n": len(train), "test_n": len(test), "blocks": len(groups),
            "market_margin_mae": mean([x[0] for x in errors]),
            "market_total_mae": mean([x[1] for x in errors]),
            "baseline_margin_mae": mean([x[2] for x in errors]),
            "baseline_total_mae": mean([x[3] for x in errors]),
            "market_improvement_margin_95ci": interval(dm),
            "market_improvement_total_95ci": interval(dt),
            "bootstrap_draws": draws, "seed": seed}


def self_test():
    header = "game_id,season,week,home_score,away_score,result,total,location,spread_line,total_line\n"
    fixture = (header + "a,2020,1,24,20,4,44,Home,3,43\n"
               + "b,2021,1,21,14,7,35,Home,7,35\n"
               + "c,2021,2,14,21,-7,35,Neutral,-7,35\n").encode()
    r = evaluate(fixture, draws=100)
    assert r["market_margin_mae"] == r["market_total_mae"] == 0
    assert r["baseline_margin_mae"] == 5 and r["baseline_total_mae"] == 9
    assert r == evaluate(fixture, draws=100)
    for bad in (fixture + b"b,2021,1,21,14,7,35,Home,7,35\n",
                fixture.replace(b"21,14,7,35", b"21,14,8,35"),
                fixture.replace(b"Home,7,35", b"Home,,35"),
                fixture.replace(b"Home,7,35", b"Home,nan,35")):
        try:
            evaluate(bad, draws=100)
        except ValueError:
            pass
        else:
            raise AssertionError("bad data accepted")
    print("self-test passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", nargs="?")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
    elif args.csv:
        print(json.dumps(evaluate(Path(args.csv).read_bytes()), indent=2))
    else:
        p.error("provide CSV or --self-test")
