"""2025 retrospective allocation check using revised archive; never a DK edge test.

Both arms share U1's prior-only team volume; this isolates the allocation change.
D2 supplies no counts yet. Roster is a strictly prior three-team-game proxy,
and MAE is conditional on a 2025 player-stat row. No outcome enters forecasts.
"""
import argparse
from collections import Counter, defaultdict
from math import fsum, isclose
import json
import hashlib
from pathlib import Path

from research.nfl_warehouse import warehouse
from .opportunity_pool import GSIS, PoolError, allocate
from .usage_props import Engine, attach, by_week, parse_stats


def replay(directory, archive_cutoff):
    got = warehouse.as_of(directory, "stats_player_week_2025", archive_cutoff)
    if got is None:
        raise ValueError("NO_HASH_VERIFIED_2025_STATS")
    receipt, raw = got
    rows = attach([r for r in parse_stats(raw) if r["season"] == 2025 and r["stype"] == "REG"
                   and 1 <= r["week"] <= 18])
    params_raw = Path(__file__).with_name("params.json").read_bytes()
    e = Engine(json.loads(params_raw))
    history = defaultdict(list)
    counts = Counter()
    errors = defaultdict(lambda: [0, 0.0, 0.0])
    for week in by_week(rows):
        w = week[0]["week"]
        clubs = defaultdict(list)
        for r in week:
            clubs[r["team"]].append(r)
        for team, actual in sorted(clubs.items()) if w >= 6 else ():
            hist = history[team]
            recent = set(sorted({r["week"] for r in hist})[-3:])
            roles = {r["pid"]: r["pos"] for r in hist if r["week"] in recent and
                     isinstance(r["pid"], str) and GSIS.fullmatch(r["pid"]) and r["pos"] in
                     {"QB", "RB", "WR", "TE", "FB"}}
            v = e.team_means(team)
            expected = {"att": v["att"], "tgt": v["att"], "car": v["car"]}
            counts["attempted_team_games"] += 1
            try:
                pool = allocate(hist, team=team, target=(2025,w), roster_roles=roles, inactive_ids=(),
                                totals=expected, decay=e.p["lam_player"])
            except PoolError as exc:
                counts[str(exc)] += 1
                continue
            counts["conserved_team_games"] += 1
            for axis in ("tgt","car"):
                old = fsum(e.project(pid,team)[0][axis] for pid in roles)
                new = fsum(r[axis] for r in pool["players"].values())
                assert isclose(new+pool["residual"][axis],expected[axis],rel_tol=1e-10,abs_tol=1e-10)
                counts["baseline_overallocated_"+axis] += old > expected[axis]+1e-8
                counts["pooled_overallocated_"+axis] += new > expected[axis]+1e-8
            for r in actual:
                pid=r["pid"]
                if pid not in roles:
                    continue
                m=e.project(pid,team)[0]
                for axis in ("tgt","car"):
                    if axis not in pool["supported_fields"][pid]:
                        continue
                    cell=errors[axis]
                    cell[0]+=1
                    cell[1]+=abs(m[axis]-r[axis])
                    cell[2]+=abs(pool["players"][pid][axis]-r[axis])
        e.update(week)
        for team, actual in clubs.items():
            history[team].extend(actual)
    return {"status":"REVISED_ARCHIVE_STRUCTURAL_CHECK_NOT_PIT_NOT_DK",
            "source_sha256":receipt["sha256"],"source_observed_utc":receipt["observed_utc"],
            "u1_params_sha256":hashlib.sha256(params_raw).hexdigest(),
            "counts":dict(counts), "observed_player_rows_only_mae":{
                k:{"n":v[0],"frozen_u1":v[1]/v[0],"conserved":v[2]/v[0]} for k,v in errors.items()}}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wh",required=True); p.add_argument("--archive-cutoff",required=True)
    a=p.parse_args()
    print(json.dumps(replay(a.wh,a.archive_cutoff),sort_keys=True,indent=2))
