"""Research-only paired binary forecast benchmark; no trading or stake logic.

Input JSONL: one home-win row per canonical event, with sport, event_id,
start_utc, outcome_utc, outcome (0/1), and forecasts mapping name to
{p, observed_utc}. All forecasts must precede the specified cutoff_utc,
which must precede kickoff. Source identity and settlement are caller claims.
"""
import argparse
import json
import math
from datetime import datetime


def stamp(s):
    dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if dt.utcoffset() is None:
        raise ValueError('timezone required')
    return dt


def benchmark(rows, names):
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError('at least two distinct forecast names required')
    groups = {s: [] for s in ('NFL', 'CFB', 'CBB')}
    seen = set()
    for row in rows:
        sport, eid = row['sport'], row['event_id']
        if sport not in groups or not isinstance(eid, str) or not eid.strip() or (sport, eid) in seen:
            raise ValueError('invalid or duplicate event')
        seen.add((sport, eid))
        cutoff, start, final = map(stamp, (row['cutoff_utc'], row['start_utc'], row['outcome_utc']))
        y = row['outcome']
        if not cutoff < start < final or type(y) is not int or y not in (0, 1):
            raise ValueError('invalid timing or binary outcome')
        probs = {}
        for name in names:
            f = row['forecasts'].get(name)
            if f is None:
                continue
            p = f['p']
            if type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1 or stamp(f['observed_utc']) > cutoff:
                raise ValueError('invalid probability or late forecast')
            probs[name] = p
        groups[sport].append((y, probs))
    report = {}
    for sport, events in groups.items():
        paired = [(y, p) for y, p in events if len(p) == len(names)]
        n = len(paired)
        scores = {}
        for name in names:
            if not n:
                scores[name] = None
                continue
            ps = [(y, p[name]) for y, p in paired]
            scores[name] = {'brier': sum((p-y)**2 for y,p in ps)/n,
                            'log_loss': -sum(math.log(max(1e-15, p if y else 1-p)) for y,p in ps)/n}
        report[sport] = {'input_events': len(events), 'paired_events': n,
                         'missing_by_source': {name: sum(name not in p for _,p in events) for name in names},
                         'scores': scores}
    return {'sports': report, 'source_authenticated': False, 'wager_eligible': False, 'stake_u': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jsonl')
    parser.add_argument('names', nargs='+')
    args = parser.parse_args()
    with open(args.jsonl, encoding='utf-8') as f:
        rows = [json.loads(line) for line in f if line.strip()]
    print(json.dumps(benchmark(rows, args.names), indent=2))


if __name__ == '__main__':
    main()
