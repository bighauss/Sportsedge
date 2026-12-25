"""Offline pregame usage challenger. No price inputs, promotion or production hooks."""
import csv
import json
import sys
from collections import defaultdict, Counter
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from statistics import mean
from math import isclose
from research.nfl_usage_props.opportunity_pool import allocate, PoolError, GSIS

HASHES = (
    '95ed5a178c57298f409908e2f81621d08fdbb85dc0597ddb1c5ec04a0c434974',
    '10c6fee6baea1903a855fbdc7387303ba8ac64a2430612f34c9aa36830998829',
    'cb001bf55a0c1a45e0aaebc73c5c15271a8312e76bec943d896e2cdf14f439fa',
)


def forecast(rows, team, target, roles, totals, *, snapshot=None, kickoff=None, asof=None,
             challenger=True, trend=True):
    """Call with authenticated club roster and snapshot. Replay uses prior roster proxy."""
    out = ()
    if snapshot is not None:
        seen = datetime.fromisoformat(snapshot['observed'])
        if (snapshot['team'] != team or tuple(snapshot['target']) != target
                or not all(d and d.utcoffset() is not None for d in (seen, asof, kickoff))
                or not kickoff - timedelta(hours=3) <= seen <= asof < kickoff):
            raise PoolError('STALE_OR_UNBOUND_INACTIVES')
        out = snapshot['out']
    prior = [r for r in rows if r['team'] == team and r['season'] == target[0]
             and r['week'] < target[1]]
    weeks = sorted({r['week'] for r in prior})[-8:]
    prior = [r for r in prior if r['week'] in weeks]
    result = allocate(prior, team=team, target=target, roster_roles=roles,
                      inactive_ids=out, totals=totals, decay=.8 if challenger else 1.)
    if not challenger or not trend:
        return result
    # Adjust within each position only. No new opportunities or unpriced residual consumed.
    snaps = defaultdict(list)
    for row in sorted(prior, key=lambda x: x['week']):
        if not 0 <= row['snap'] <= 1:
            raise PoolError('INVALID_SNAP_FRACTION')
        snaps[row['pid']].append(row['snap'])
    players = result['players']
    for position in sorted(set(roles.values())):
        ids = sorted(p for p in players if roles[p] == position)
        for axis in ('tgt', 'car'):
            budget = sum(players[p][axis] for p in ids)
            if not budget:
                continue
            weights = {}
            for p in ids:
                s = snaps[p]
                factor = 1 + .5*(mean(s[-2:]) - mean(s)) if len(s) >= 3 else 1.
                weights[p] = players[p][axis]*factor
            scale = budget / sum(weights.values())
            for p in ids:
                players[p][axis] = weights[p]*scale
    for axis in totals:
        if not isclose(sum(v[axis] for v in players.values()) + result['residual'][axis],
                       totals[axis], abs_tol=1e-9):
            raise PoolError('CONSERVATION_FAILURE')
    return result


def week_check(by_week):
    """Exploratory paired absolute-error changes. Resample entire weeks."""
    import numpy as np
    rng = np.random.default_rng(25122026)
    counts = np.asarray([len(x) for x in by_week.values()])
    ids = rng.integers(0,len(counts),(5000,len(counts)))
    out = {}
    for arm,name in enumerate(('flat','recency_only')):
        sums = np.array([sum(t[2]-t[arm] for t in rows) for rows in by_week.values()])
        boot = sums[ids].sum(axis=1)/counts[ids].sum(axis=1)
        out[name] = dict(weeks=len(counts), delta=float(sums.sum()/counts.sum()),
                         ci95=np.quantile(boot,[.025,.975]).tolist())
    return out


def replay(folder):
    clusters = defaultdict(lambda: defaultdict(list))
    games, history = defaultdict(list), defaultdict(list)
    counts, errors = Counter(), defaultdict(list)
    for i, digest in enumerate(HASHES, 1):
        path = Path(folder)/f'part_{i:02}.csv'
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('ARCHIVE_HASH_MISMATCH')
        with path.open(encoding='utf8', newline='') as f:
            for x in csv.DictReader(f):
                season, week = int(x['season']), int(x['week'])
                counts['source'] += 1
                if week > 18 or (season == 2026 and week >= 12):
                    counts['excluded_postseason_or_partial_week'] += 1
                    continue
                if any(not x[a] for a in ('targets', 'attempts', 'carries')):
                    counts['missing_workload'] += 1
                    continue
                team = x['team']
                games[season,week,team].append(dict(
                    team=team, season=season, week=week, game_id=f'{season}-{week}-{team}',
                    pid=x['player_id'] or f"unresolved-{counts['source']}", role=x['position'],
                    snap=float(x['offense_pct']), tgt=int(x['targets']),
                    car=int(x['carries']), att=int(x['attempts'])))
    for (season,week,team), actual in sorted(games.items()):
        past = history[season,team]
        if len(past) >= 4:
            # Other teams and the current week's box scores never supply features.
            rows = [r for g in past[-8:] for r in g]
            roles = {r['pid']:r['role'] for g in past[-3:] for r in g if GSIS.fullmatch(r['pid'])}
            totals = {a:mean(sum(r[a] for r in g) for g in past[-8:])
                      for a in ('att','tgt','car')}
            try:
                b,c = [forecast(rows,team,(season,week),roles,totals,challenger=arm)
                       for arm in (False,True)]
                recency = forecast(rows,team,(season,week),roles,totals,trend=False)
            except PoolError as e:
                counts['held_'+str(e)] += 1
            else:
                counts['forecast_team_games'] += 1
                counts['candidate_player_games'] += len(roles)
                for r in actual:
                    pid = r['pid']
                    if pid not in roles:
                        counts['unmatched_actual'] += 1
                        continue
                    counts['matched_actual'] += 1
                    for axis in ('tgt','car'):
                        if axis not in b['supported_fields'][pid]:
                            continue
                        clusters[season,axis][week].append(tuple(abs(v['players'][pid][axis]-r[axis])
                                                                for v in (b,recency,c)))
                        errors[season,axis].append(tuple(abs(v['players'][pid][axis]-r[axis])
                                                         for v in (b,c)))
        att = sum(r['att'] for r in actual)
        car = sum(r['car'] for r in actual)
        for r in actual:
            r.update(t_att=att,t_car=car)
        past.append(actual)
    return dict(status='EXPLORATORY_REVISED_ARCHIVE_NO_PIT_INACTIVE_OR_EDGE_CLAIM',
                counts=dict(counts), week_bootstrap={f'{s}_{a}':week_check(v)
                for (s,a),v in sorted(clusters.items())}, observed_mae={
                    f'{s}_{a}':dict(n=len(v), baseline=round(mean(t[0] for t in v),5),
                                    challenger=round(mean(t[1] for t in v),5))
                    for (s,a),v in sorted(errors.items())})


if __name__ == '__main__':
    print(json.dumps(replay(sys.argv[1]),indent=2))
