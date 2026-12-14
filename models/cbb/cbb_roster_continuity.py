"""Research-only CBB returning-production features from frozen public snapshots.

Caller must authenticate snapshots and complete roster/stat coverage separately.
No player names, probabilities, prices or model weights are inferred.
"""
from datetime import datetime
import math


def _utc(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.utcoffset() is None:
        raise ValueError('timezone required')
    return stamp


def _check_snapshot(snapshot, cutoff):
    if snapshot.get('complete') is not True:
        raise ValueError('incomplete snapshot')
    published = _utc(snapshot['published_at'])
    captured = _utc(snapshot['captured_at'])
    if not published <= captured < cutoff:
        raise ValueError('snapshot not available before forecast')
    if not isinstance(snapshot['source'], str) or not snapshot['source'].strip():
        raise ValueError('source required')


def _index(rows):
    result = {}
    for row in rows:
        pid = row['player_id']
        if not isinstance(pid, str) or not pid or pid.strip() != pid or pid in result:
            raise ValueError('missing or duplicate player identity')
        result[pid] = row
    return result


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError('invalid production statistic')
    return value


def continuity(previous, roster, forecast_at):
    """Shares of prior team minutes/points retained or publicly available.

    Input snapshots share canonical team_id and player-ID namespace, have
    adjacent season-end years, complete=true, source, published_at, captured_at,
    and players. Prior players have minutes and points; current players have
    status in available/out/unknown. Unknown never means available or out.
    New player IDs are reported separately, not assigned fabricated production.
    """
    cutoff = _utc(forecast_at)
    for snapshot in (previous, roster):
        _check_snapshot(snapshot, cutoff)
    for field in ('team_id', 'id_namespace'):
        if not isinstance(previous[field], str) or not previous[field].strip() or previous[field] != roster[field]:
            raise ValueError('team or identity namespace mismatch')
    if (type(previous['season']) is not int or type(roster['season']) is not int
            or roster['season'] != previous['season'] + 1):
        raise ValueError('seasons must be adjacent')
    old, new = _index(previous['players']), _index(roster['players'])
    if not old or not new:
        raise ValueError('empty roster or production')
    for row in new.values():
        if row['status'] not in ('available', 'out', 'unknown'):
            raise ValueError('unrecognized availability')
    retained = old.keys() & new.keys()
    result = {'returning_players': len(retained), 'new_players': len(new.keys() - old.keys()),
              'departed_players': len(old.keys() - new.keys()), 'source_authenticated': False,
              'wager_eligible': False, 'stake_u': 0}
    for stat in ('minutes', 'points'):
        values = {pid: _number(row[stat]) for pid, row in old.items()}
        total = sum(values.values())
        result['returning_' + stat + '_share'] = sum(values[p] for p in retained) / total if total else None
        for status in ('available', 'out', 'unknown'):
            result[status + '_returning_' + stat + '_share'] = (
                sum(values[p] for p in retained if new[p]['status'] == status) / total if total else None)
    return result
