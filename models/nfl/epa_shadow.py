"""Private EPA score challenger, using the real NFL ledger without releasing cards."""
import argparse
from hashlib import sha256
import json
import runit_nfl as runner
from feature_snapshot_bridge_pit import snapshots, strict_original_json
from score_walkforward_pit import walkforward, private_evidence_path, create_private_output
from epa_ridge_pit import utc


def project(payload, ratings_bytes):
    ratings = strict_original_json(ratings_bytes)
    events, board = payload['events'], payload['board']
    clock = utc(payload['asof_utc'])
    if board.get('props'):
        raise ValueError('GAME_BOARD_ONLY')
    features = snapshots(ratings, events, ratings_sha256='sha256:' + sha256(ratings_bytes).hexdigest())
    keys = {}
    for e in events:
        key = (e['away_team'], e['home_team'])
        if key in keys or utc(e['forecast_asof_utc']) != clock:
            raise ValueError('DUPLICATE_MATCHUP_OR_CLOCK_MISMATCH')
        keys[key] = e
    seen = set()
    for g in board['games']:
        key = g['away'], g['home']
        if (key in seen or key not in keys or g['book'] != 'DK'
                or g['game_id'] != keys[key]['game_id']
                or utc(g['kickoff_utc']) != utc(keys[key]['kickoff_utc'])
                or utc(g['captured_utc']) > clock):
            raise ValueError('BOARD_EVENT_OR_TIME_MISMATCH')
        seen.add(key)
    if seen != set(keys):
        raise ValueError('INCOMPLETE_BOARD')
    if any(utc(r['result_available_utc']) >= clock for r in payload['results']):
        raise ValueError('RESULT_NOT_STRICTLY_PRIOR')
    history = payload['history']
    if any(utc(r['kickoff_utc']) >= clock for r in history):
        raise ValueError('HISTORY_NOT_PRIOR')
    report = walkforward(history + features, payload['results'])
    by_id = {p['game_id']:p for p in report['predictions']}
    base, audit = {}, []
    for (away,home), e in keys.items():
        p = by_id[e['game_id']]
        audit.append(p)
        if p['projected_home_score'] is not None:
            base[away+'@'+home] = dict(away_pts=p['projected_away_score'],
                home_pts=p['projected_home_score'], source='EPA_WALKFORWARD_SHADOW',
                ratings_half_present=False)
    # Use the canonical game pricing code, never send challengers to the official card.
    result = runner.run(board, base, asof_utc=payload['asof_utc'])
    fields = ('game','market','selection','model_p','status','reject_reason')
    return dict(status='RESEARCH_ONLY', approved_stake_u=0, validated=False,
                predictions=audit, forecasts=result['forecast_audit']['final'],
                ledger=[{k:r.get(k) for k in fields} for r in result['rows']])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('input','ratings','out'):
        parser.add_argument('--'+arg, required=True)
    args = parser.parse_args()
    data = private_evidence_path(args.input).read_bytes()
    ratings = private_evidence_path(args.ratings).read_bytes()
    out = project(strict_original_json(data), ratings)
    out['input_sha256'] = sha256(data).hexdigest()
    create_private_output(args.out, json.dumps(out,allow_nan=False,indent=2).encode())
