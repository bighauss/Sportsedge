"""Read-only, point-in-time SportsEdge eight-prompt audit companion.

Consumes *already frozen* prediction and outcome records. This NEVER trains,
retrains, calibrates, authenticates a sportsbook, promotes wagers, or revises
an historical result. Genuine walk-forward training requires versioned releases
and a separately pre-registered fold/training pipeline.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import random
from decimal import Decimal, InvalidOperation
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from quant_foundation import SPORTS, american, when, devig_two_way

HEX = frozenset('0123456789abcdef')
VALID_OUTCOMES = frozenset(('W', 'L', 'P'))


def digest_ok(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(x in HEX for x in value)


def _valid_probability(value: object, name: str) -> float:
    v = float(value)
    if not math.isfinite(v) or not 0 < v < 1:
        raise ValueError('INVALID_' + name.upper())
    return v


def _asof_check(row: dict) -> None:
    required = ('sport', 'event_id', 'market', 'period', 'side', 'book',
                'model_asof_utc', 'captured_utc', 'game_start_utc',
                'feature_available_utc', 'source_published_utc',
                'fitted_until_utc', 'settled_utc',
                'model_sha256', 'quote_sha256', 'price_american',
                'qualification_rule_sha256', 'qualified')
    missing = [key for key in required if not str(row.get(key, '')).strip()]
    if missing:
        raise ValueError('MISSING_REQUIRED:' + ','.join(missing))
    if row['sport'] not in SPORTS or not isinstance(row['event_id'],str) or not row['event_id'].strip():
        raise ValueError('INVALID_SPORT_EVENT')
    market_lower = str(row['market']).casefold()
    if (any(word in market_lower for word in
            ('spread', 'total', 'yard', 'point', 'shot', 'save', 'rebound', 'assist', 'alt'))
            and row.get('line') in ('', None)):
        raise ValueError('MARKET_LINE_MISSING')
    if any(not digest_ok(row.get(f)) for f in
           ('model_sha256', 'quote_sha256', 'qualification_rule_sha256')):
        raise ValueError('INVALID_DIGEST_FORMAT')
    start, freeze, captured = (when(row[k]) for k in
                               ('game_start_utc', 'model_asof_utc', 'captured_utc'))
    if not (freeze < start and captured < start):
        raise ValueError('POST_KICKOFF_PREDICTION_OR_PRICE')
    if when(row['feature_available_utc']) > freeze or when(row['source_published_utc']) > freeze:
        raise ValueError('PIT_FEATURE_NOT_RELEASED')
    if when(row['fitted_until_utc']) >= freeze:
        raise ValueError('TRAINING_NOT_EARLIER_THAN_FORECAST')
    if when(row['settled_utc']) <= start:
        raise ValueError('IMPOSSIBLE_SETTLEMENT_TIME')
    american(row['price_american'])
    if str(row.get('qualified')).lower() not in ('0', '1', 'true', 'false'):
        raise ValueError('UNLOCKED_SELECTION_STATUS')
    market_id = _market_id(str(row['market']))
    if ('prop' in market_id or market_id in ('attd', 'firsttd', 'td2plus',
                                             'firstbasket', 'homerun')) and not str(row.get('player_id') or '').strip():
        raise ValueError('UNBOUND_PROP_ID')
    if market_id == 'teamtotal' and not str(row.get('team_id') or '').strip():
        raise ValueError('UNBOUND_TEAM_TOTAL_ID')
    if not row.get('book'):
        raise ValueError('UNBOUND_BOOK')



def _canonical_line(line: object) -> str:
    if line is None or str(line).strip() == '':
        return ''
    try:
        value = Decimal(str(line).strip())
        if not value.is_finite():
            raise ValueError('INVALID_MARKET_LINE')
        return '0' if value == 0 else format(value.normalize(), 'f')
    except InvalidOperation as exc:
        raise ValueError('INVALID_MARKET_LINE') from exc


def _market_id(market: str) -> str:
    s = market.casefold().replace(' ', '').replace('_', '').replace('-', '')
    return {'moneyline':'ml', 'moneylinefullgame':'ml', 'totals':'total',
            'spreads':'spread'}.get(s, s)


def _book_id(book: str) -> str:
    """Normalize common spelling variants without changing upstream prices."""
    name = ' '.join(book.casefold().split())
    return {'dk': 'draftkings', 'draft kings': 'draftkings',
            'fd': 'fanduel', 'fan duel': 'fanduel'}.get(name, name)


def _selection_fingerprint(row: dict) -> tuple:
    """Keep participant/stat identity: different teams can have identical TT lines."""
    market = _market_id(str(row['market']))
    line = _canonical_line(row.get('line'))
    if market == 'ml' and line in ('', '0'):
        line = ''
    return (row['sport'], row['event_id'].strip(), when(row['game_start_utc']).isoformat(),
            _book_id(row['book']), str(row['period']).strip().casefold(),
            market, str(row['side']).strip().casefold(), line,
            str(row.get('player_id', '')).strip(),
            when(row['captured_utc']).isoformat(),
            str(row.get('team_id') or '').strip().casefold(),
            str(row.get('stat') or '').strip().casefold())


def _decision_key(fingerprint: tuple) -> tuple:
    """One paper decision across quote snapshots: same outcome and line, not a new bet.

    A later quote can change the price but cannot produce a second independently
    executed wager without a separate transaction ledger and source proof.
    """
    return fingerprint[:9] + fingerprint[10:]


def _mirror_key(fingerprint: tuple) -> tuple:
    """Opposite selections from one quote instant must not both inflate ROI.

    Totals/props compare the same threshold; spread home/away compare equal
    *magnitude* because they commonly have opposite signed handicap lines.
    Team and stat are part of the identity, preventing false prop/TT matches.
    """
    sport, event, start, book, period, market, side, line, player, capture, team, stat = fingerprint
    if side not in ('home', 'away', 'over', 'under', 'yes', 'no'):
        return None
    if market in ('spread', 'puckline', 'runline') and side in ('home', 'away'):
        if line == '':
            return None
        line = format(abs(Decimal(line)).normalize(), 'f')
    return (sport, event, start, book, period, market, line, player, capture, team, stat)


def _is_opposed(sides: set[str]) -> bool:
    return any(pair <= sides for pair in (
        {'home', 'away'}, {'over', 'under'}, {'yes', 'no'}))


def _validate_market_pair(row: dict) -> float:
    required = ('paired_quote_sha256', 'paired_captured_utc', 'paired_event_id',
                'paired_book', 'paired_period', 'paired_market', 'paired_side',
                'paired_line', 'paired_price_american')
    if any(k not in row for k in required):
        raise ValueError('MARKET_BASELINE_PAIR_NOT_ATTESTED')
    if not digest_ok(row['paired_quote_sha256']):
        raise ValueError('MARKET_BASELINE_PAIR_NOT_ATTESTED')
    if (row['paired_event_id'] != row['event_id'] or
        _book_id(row['paired_book']) != _book_id(row['book']) or
        row['paired_period'].strip().casefold() != row['period'].strip().casefold() or
        _market_id(row['paired_market']) != _market_id(row['market'])):
        raise ValueError('MISMATCHED_MARKET_PAIR_IDENTITY')
    opposite = {'over': 'under', 'under': 'over', 'home':'away', 'away':'home',
                'yes':'no', 'no':'yes'}
    side = str(row['side']).strip().casefold()
    if side not in opposite or row['paired_side'].strip().casefold() != opposite[side]:
        raise ValueError('MISMATCHED_OPPOSING_SIDE')
    market_id = _market_id(row['market'])
    # A same-line UNDER for a different player or different team total is NOT
    # an opposing quote. Requiring exact subject IDs prevents fabricated fair
    # baselines from unrelated offers sharing a threshold and event.
    if ('prop' in market_id or market_id in ('attd', 'firsttd', 'td2plus',
                                             'firstbasket', 'homerun')):
        fields = ('player_id', 'stat')
    elif market_id == 'teamtotal':
        fields = ('team_id', 'stat')
    else:
        fields = ()
    for field in fields:
        actual = str(row.get(field) or '').strip().casefold()
        paired = str(row.get('paired_' + field) or '').strip().casefold()
        if field in ('team_id','player_id') and not actual:
            raise ValueError('UNBOUND_SUBJECT_FOR_MARKET_BASELINE:' + field)
        if (actual or paired) and (not paired or actual != paired):
            raise ValueError('MISMATCHED_MARKET_PAIR_SUBJECT:' + field)
    orig = _canonical_line(row.get('line'))
    pair = _canonical_line(row.get('paired_line'))
    if _market_id(row['market']) in ('spread','puckline','runline','rl'):
        if not orig or not pair or Decimal(orig) + Decimal(pair) != 0:
            raise ValueError('MISMATCHED_SPREAD_LINE')
    elif orig != pair:
        raise ValueError('MISMATCHED_MARKET_PAIR_LINE')
    paired_time = when(row['paired_captured_utc'])
    captured_time = when(row['captured_utc'])
    if paired_time >= when(row['game_start_utc']) or abs((paired_time - captured_time).total_seconds()) > 300:
        raise ValueError('STALE_OR_LATE_OPPOSING_QUOTE')
    supplied = _valid_probability(row['market_p_no_vig'], 'market_probability')
    computed = devig_two_way(row['price_american'],row['paired_price_american'])['no_vig_a']
    if abs(supplied - computed) > 1e-6:
        raise ValueError('NO_VIG_BASELINE_MATH_MISMATCH')
    return computed

def _wilson(wins: int, total: int) -> list[float] | None:
    if total == 0:
        return None
    z = 1.95996398454
    p = wins / total
    den = 1 + z*z/total
    mid = (p + z*z/(2*total))/den
    rad = z*math.sqrt(p*(1-p)/total + z*z/(4*total*total))/den
    return [round(max(0, mid-rad), 6), round(min(1, mid+rad), 6)]


def _percentile(sorted_values: list[float], fraction: float) -> float:
    k = (len(sorted_values)-1)*fraction
    lo = math.floor(k)
    hi = math.ceil(k)
    return sorted_values[lo] + (sorted_values[hi]-sorted_values[lo])*(k-lo)


def _cluster_ci(pairs: list[tuple[str, float]], *, reps: int = 400, seed: int = 46) -> list[float] | None:
    """Resample events, NOT correlated individual picks. Descriptive only."""
    grouped: dict[str, list[float]] = defaultdict(list)
    for event, value in pairs:
        grouped[event].append(value)
    events = sorted(grouped)
    if len(events) < 2 or reps < 20:
        return None
    rng = random.Random(seed)
    sims = []
    for _ in range(reps):
        draw = [rng.choice(events) for _ in events]
        nums = [v for event in draw for v in grouped[event]]
        sims.append(mean(nums))
    sims.sort()
    return [round(_percentile(sims, .025), 6), round(_percentile(sims, .975), 6)]


def _event_cluster_key(record):
    # Provider event IDs can coincide between sports. JSON encodes the
    # namespace without delimiter collisions.
    return json.dumps((record['sport'], str(record['event_id']).strip()))


def _conditional_model_probability(row, p):
    """Two-way no-vig prices are conditional on a decision.

    Preserve realized settlement when historical push mass is unavailable,
    but do not score a potentially pushing market as a binary model.
    """
    # Same p_model_basis contract as quant_walkforward_baseline._model_probability:
    # push mass alone does not say whether p_model already conditions on a decision.
    basis = str(row.get('p_model_basis') or '').strip().casefold()
    if basis not in ('', 'unconditional_win', 'conditional_on_decision'):
        raise ValueError('INVALID_MODEL_PROBABILITY_BASIS')
    raw = row.get('p_push')
    if raw not in (None, ''):
        if isinstance(raw, bool):
            raise ValueError('INVALID_MODEL_PUSH_PROBABILITY')
        push = float(raw)
        if not math.isfinite(push) or not 0 <= push < 1:
            raise ValueError('INVALID_MODEL_PUSH_PROBABILITY')
        if basis == 'conditional_on_decision':
            return p
        # Declared unconditional, or undeclared (Dot's legacy default): condition once.
        if p+push > 1:
            raise ValueError('INVALID_MODEL_PUSH_PROBABILITY')
        return min(1.0, p/(1-push))
    if basis == 'conditional_on_decision':
        return p
    market = _market_id(row['market'])
    line = _canonical_line(row.get('line'))
    potential_push = ((market == 'ml' and (row['sport'] == 'NFL' or
                      str(row['period']).strip().casefold() not in ('fg','fullgame','full game')))
                      or (market != 'ml' and line and Decimal(line) == Decimal(line).to_integral_value()))
    return None if potential_push else p


def _summary(records: list[dict]) -> dict:
    n = len(records)
    if not n:
        return {'n': 0, 'events': 0, 'wins': 0, 'losses': 0, 'pushes': 0, 'roi': None, 'net_units': 0.0,
                'brier': None, 'log_loss': None, 'market_brier': None,
                'binary_scored_n': 0, 'missing_push_probability_rows': 0,
                'market_baseline_matched_n': 0, 'market_baseline_matched_events': 0,
                'model_brier_on_market_matched': None, 'paired_brier_model_minus_market': None,
                'paired_brier_model_minus_market_cluster95': None,
                'win_rate': None, 'win_wilson95': None, 'roi_event_cluster95': None,
                'small_sample': True}
    events = len({_event_cluster_key(r) for r in records})
    decided = [r for r in records if r['outcome'] != 'P']
    scored = [r for r in decided if r['p_scoring'] is not None]
    model_brier = mean((r['p_scoring']-int(r['outcome'] == 'W'))**2 for r in scored) if scored else None
    model_logloss = mean(-math.log(max(1e-15, r['p_scoring'] if r['outcome'] == 'W'
                                      else 1-r['p_scoring'])) for r in scored) if scored else None
    market = [r for r in scored if r.get('q') is not None]
    market_brier = (mean((r['q']-int(r['outcome'] == 'W'))**2 for r in market) if market else None)
    paired = [(_event_cluster_key(r), (r['p_scoring']-int(r['outcome']=='W'))**2,
               (r['q']-int(r['outcome']=='W'))**2) for r in market]
    delta = [(event, model-market_loss) for event, model, market_loss in paired]
    unit_total = sum(r['unit'] for r in records)
    n_w = sum(r['outcome'] == 'W' for r in decided)
    return {'n': n, 'decided_n': len(decided), 'binary_scored_n': len(scored),
            'missing_push_probability_rows': len(decided)-len(scored), 'events': events,
            'wins': n_w, 'losses': len(decided)-n_w, 'pushes': n-len(decided),
            'net_units': round(unit_total, 6), 'roi': round(unit_total/n, 6),
            'roi_event_cluster95': _cluster_ci([(_event_cluster_key(r), r['unit']) for r in records]),
            'win_rate': round(n_w/len(decided), 6) if decided else None,
            'win_wilson95': _wilson(n_w, len(decided)),
            'brier': round(model_brier, 6) if model_brier is not None else None,
            'log_loss': round(model_logloss, 6) if model_logloss is not None else None,
            'market_brier': round(market_brier, 6) if market_brier is not None else None,
            'market_baseline_matched_n': len(market),
            'market_baseline_matched_events': len({event for event, _, _ in paired}),
            'model_brier_on_market_matched': round(mean(b for _,b,_ in paired),6) if paired else None,
            'paired_brier_model_minus_market': round(mean(v for _,v in delta),6) if delta else None,
            'paired_brier_model_minus_market_cluster95': _cluster_ci(delta),
            'small_sample': events < 30}


def replay(rows: list[dict]) -> dict:
    """Score explicit frozen, qualified rows. Nonqualifiers still counted in census.

    A hash with correct syntax is NOT proof of source authorship, so outputs
    are never labeled verified sportsbook returns.
    """
    rows = list(rows)
    rejected = []
    accepted = []
    unqualified = 0
    # Census source identities before scoring so a malformed first qualified
    # row cannot disappear and leave another copy as the apparent winner.
    raw_ids, raw_decisions, raw_clocks = defaultdict(list), defaultdict(list), defaultdict(set)
    for n, row in enumerate(rows, 2):
        if not isinstance(row, dict):
            continue
        try:
            if row.get('sport') in SPORTS and isinstance(row.get('event_id'), str) and row['event_id'].strip():
                raw_clocks[_event_cluster_key(row)].add(when(row['game_start_utc']))
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
        if str(row.get('qualified')).lower() not in ('1', 'true'):
            continue
        selection_id = str(row.get('selection_id') or '').strip()
        if selection_id:
            raw_ids[selection_id].append(n)
        try:
            raw_decisions[_decision_key(_selection_fingerprint(row))].append(n)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            pass
    raw_duplicate_rows = {n for group in (*raw_ids.values(), *raw_decisions.values())
                          if len(group)>1 for n in group}
    conflicting_events = {event for event, clocks in raw_clocks.items() if len(clocks)>1}
    all_ids: dict[str, list[dict]] = defaultdict(list)
    fingerprints: dict[tuple, list[dict]] = defaultdict(list)
    decisions: dict[tuple, list[dict]] = defaultdict(list)
    mirror_checks: dict[tuple, list[dict]] = defaultdict(list)
    for n, row in enumerate(rows, 2):
        try:
            _asof_check(row)
            if str(row['qualified']).lower() in ('0', 'false'):
                unqualified += 1
                continue
            selection_id = str(row.get('selection_id') or '').strip()
            if not selection_id:
                raise ValueError('MISSING_SELECTION_ID')
            fingerprint = _selection_fingerprint(row)
            if row.get('outcome') not in VALID_OUTCOMES:
                raise ValueError('NOT_SETTLED_WIN_LOSS_PUSH')
            if not row.get('result_source'):
                raise ValueError('UNVERIFIED_RESULT_SOURCE')
            p = _valid_probability(row.get('p_model'), 'model_probability')
            p_scoring = _conditional_model_probability(row,p)
            q = None
            if row.get('market_p_no_vig') not in (None, ''):
                q = _validate_market_pair(row)
            outcome = row['outcome']
            profit = american(row['price_american'])[0] - 1
            unit = {'W': profit, 'L': -1.0, 'P': 0.0}[outcome]
            record = {'event_id': row['event_id'], 'sport': row['sport'],
                      'market': row['market'], 'side': row['side'],
                      'selection_id': selection_id, 'game_start_utc': when(row['game_start_utc']),
                      'settled_utc': when(row['settled_utc']),
                      'outcome': outcome, 'p': p, 'p_scoring': p_scoring, 'q': q, 'unit': unit,
                      '_original_csv_line': n}
            accepted.append(record)
            all_ids[selection_id].append(record)
            fingerprints[fingerprint].append(record)
            decisions[_decision_key(fingerprint)].append(record)
            mirror_key = _mirror_key(fingerprint)
            if mirror_key is not None:
                mirror_checks[mirror_key].append(record)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            rejected.append({'row': n, 'selection_id': row.get('selection_id') if isinstance(row,dict) else None,
                             'reason': str(exc)})

    # Fail CLOSED. Simultaneous opposite sides are mirrored board offers, not
    # independent wagers. Repeated identical selections across captures are
    # also not multiple paper decisions; quarantine ALL of their occurrences.
    mirror_groups = [group for group in mirror_checks.values()
                     if _is_opposed({r['side'].strip().casefold() for r in group})]
    quarantines: dict[int, str] = {}
    for group in mirror_groups:
        for r in group:
            quarantines[r['_original_csv_line']] = 'MIRRORED_QUALIFIED_PAIR_QUARANTINED'
    duplicate_group_keys: set[frozenset[int]] = set()
    for groupings, reason in (
        (all_ids, 'DUPLICATE_SELECTION_ID_QUARANTINED'),
        (fingerprints, 'DUPLICATE_CANONICAL_QUALIFIED_BET_QUARANTINED'),
        (decisions, 'REPEATED_QUALIFIED_DECISION_QUARANTINED'),
    ):
        for group in groupings.values():
            if len(group) > 1:
                duplicate_group_keys.add(frozenset(r['_original_csv_line'] for r in group))
                for r in group:
                    quarantines.setdefault(r['_original_csv_line'], reason)
    clock_rows = 0
    for r in accepted:
        n = r['_original_csv_line']
        if _event_cluster_key(r) in conflicting_events:
            clock_rows += 1
            quarantines[n] = 'CONFLICTING_EVENT_KICKOFF_ALL_COPIES_QUARANTINED'
        elif n in raw_duplicate_rows:
            quarantines.setdefault(n, 'DUPLICATE_QUALIFIED_SOURCE_ROW_QUARANTINED')
        if n in quarantines:
            rejected.append({'row': n, 'selection_id': r['selection_id'],
                             'reason': quarantines[n]})
    accepted = [r for r in accepted if r['_original_csv_line'] not in quarantines]
    accepted.sort(key=lambda r: (r['game_start_utc'], r['selection_id']))
    ledger = []
    balance = peak = max_drawdown = 0.0
    for r in accepted:
        balance += r['unit']
        peak = max(peak, balance)
        max_drawdown = max(max_drawdown, peak-balance)
        ledger.append({'selection_id': r['selection_id'], 'event_id': r['event_id'],
                       'units': round(r['unit'], 6), 'cumulative_units': round(balance, 6)})
    # Preserve legacy kickoff-order drawdown for old consumers but add the
    # result-clock interpretation. Simultaneous settlements are netted as a
    # group; arbitrary selection-ID ordering must not create an intratick dip.
    settled = defaultdict(list)
    for r in accepted:
        settled[r['settled_utc']].append(r['unit'])
    settlement_balance = settlement_peak = settlement_dd = 0.0
    for at in sorted(settled):
        settlement_balance += math.fsum(settled[at])
        settlement_peak = max(settlement_peak, settlement_balance)
        settlement_dd = max(settlement_dd, settlement_peak-settlement_balance)
    by_market: dict[tuple[str, str], list[dict]] = defaultdict(list)
    cal: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in accepted:
        by_market[(r['sport'], r['market'])].append(r)
        if r['outcome'] != 'P' and r['p_scoring'] is not None:
            bucket = min(19, int(r['p_scoring']*20))
            cal[(r['sport'], r['market'], f'{bucket*5:02d}-{(bucket+1)*5:02d}%')].append(r)
    return {
        'status': 'REPLAY_PAPER_0U_NOT_EXECUTION_AUTHENTICATED',
        'input_rows': len(rows), 'unqualified': unqualified,
        'rejected_qualified_or_invalid': rejected, 'eligible': len(accepted),
        'possible_opposite_side_selection_groups': len(mirror_groups),
        'mirror_quarantined_rows': len({r['_original_csv_line'] for group in mirror_groups for r in group}),
        'duplicate_decision_groups': len(duplicate_group_keys),
        'total_quarantined_rows': len(quarantines),
        'raw_qualified_duplicate_rows': len(raw_duplicate_rows),
        'conflicting_event_clock_rows_quarantined': clock_rows,
        'overall': _summary(accepted),
        'max_drawdown_units': round(max_drawdown, 6),
        'drawdown_order': 'LEGACY_KICKOFF_SELECTION_ORDER_NOT_SETTLEMENT_ORDER',
        'settlement_time_grouped_max_drawdown_units': round(settlement_dd,6),
        'settlement_time_basis': 'SUPPLIED_NOT_AUTHENTICATED',
        'binary_probability_basis': 'CONDITIONAL_ON_DECISION_WHEN_PUSH_MASS_REQUIRED',
        'by_market': [{'sport': sport, 'market': market, **_summary(group)}
                      for (sport, market), group in sorted(by_market.items())],
        'calibration_5pp': [{'sport': sport, 'market': market, 'prob_bucket': bucket,
                            'predicted_mean': round(mean(r['p_scoring'] for r in group), 6),
                            'observed_win_rate': round(mean(r['outcome'] == 'W' for r in group), 6),
                            **_summary(group)} for (sport, market, bucket), group in sorted(cal.items())],
        'ledger': ledger,
        'warning': 'Mirrored sides and repeated paper decisions (including across price snapshots) are quarantined from ROI/calibration. This is not walk-forward TRAINING or authenticated execution; hashes cannot certify sportsbook availability.',
    }


def _bias_identity(row):
    """Identify projected numerical quantity, independent of quote/alt line."""
    sport, event, market = row['sport'], row['event_id'], row['market']
    if sport not in SPORTS or not all(isinstance(x,str) and x.strip() for x in (event,market)):
        raise ValueError('INVALID_EVENT_OR_SPORT')
    market = _market_id(market)
    period = str(row.get('period') or '').strip().casefold()
    stat = str(row.get('stat') or '').strip().casefold()
    player = str(row.get('player_id') or '').strip().casefold()
    team = str(row.get('team_id') or '').strip().casefold()
    side = str(row.get('side') or '').strip().casefold()
    orientation = side if market == 'spread' and side in ('home','away') else ''
    if market == 'teamtotal' and not team:
        raise ValueError('UNBOUND_BIAS_TEAM')
    if 'prop' in market and (not player or not stat):
        raise ValueError('UNBOUND_BIAS_PLAYER_STAT')
    model = row.get('model_sha256')
    if not digest_ok(model):
        raise ValueError('UNCERTIFIED_MODEL_OR_RESULT')
    return (sport,event.strip(),market,period,stat,player,team,orientation,model)


def bias_analysis(rows: list[dict]) -> dict:
    """Research-only numerical errors, by pinned comparable projection cohort."""
    rows = list(rows)
    rejected, admitted = [], defaultdict(list)
    raw_keys, event_clocks = defaultdict(list), defaultdict(set)
    for n,r in enumerate(rows,2):
        try:
            event = str(r['event_id']).strip()
            if r['sport'] in SPORTS and event:
                event_clocks[(r['sport'],event)].add(when(r['game_start_utc']))
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
        try:
            raw_keys[_bias_identity(r)].append(n)
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
    clock_conflicts = {key for key,times in event_clocks.items() if len(times)>1}
    clock_rows = 0
    for n,r in enumerate(rows,2):
        try:
            key = _bias_identity(r)
            if key[:2] in clock_conflicts:
                clock_rows += 1
                raise ValueError('CONFLICTING_EVENT_KICKOFF_ALL_COPIES_QUARANTINED')
            freeze,start,feature = [when(r[k]) for k in ('model_asof_utc','game_start_utc','feature_available_utc')]
            if freeze >= start:
                raise ValueError('POST_KICKOFF_PROJECTION')
            if feature > freeze:
                raise ValueError('FUTURE_FEATURE')
            if r.get('source_published_utc') and when(r['source_published_utc']) > freeze:
                raise ValueError('FUTURE_FEATURE_PUBLICATION')
            fitted = when(r['fitted_until_utc']) if r.get('fitted_until_utc') else None
            final = when(r['settled_utc']) if r.get('settled_utc') else None
            if fitted is not None and fitted >= freeze:
                raise ValueError('TRAINING_NOT_EARLIER_THAN_FORECAST')
            if final is not None and final <= start:
                raise ValueError('IMPOSSIBLE_FINAL_PUBLICATION_TIME')
            if not isinstance(r.get('result_source'),str) or not r['result_source'].strip():
                raise ValueError('UNCERTIFIED_MODEL_OR_RESULT')
            actual, predicted = float(r['actual_value']), float(r['projected_mean'])
            error = actual-predicted
            if (isinstance(r['actual_value'],bool) or isinstance(r['projected_mean'],bool)
                    or not all(math.isfinite(x) for x in (actual,predicted,error))):
                raise ValueError('NONFINITE_VALUE')
            unit = str(r.get('unit') or '').strip().casefold()
            opponent = str(r.get('opponent_id') or '').strip().casefold()
            source = when(r['source_published_utc']) if r.get('source_published_utc') else None
            signature = (actual,predicted,start,freeze,feature,fitted,final,source,unit,opponent,r['result_source'].strip())
            cohort = (key[0],key[2],key[3],key[4],unit,key[7],key[8],
                      'CLOCK_FIELDS_PRESENT' if fitted and final else 'MISSING_CLOCK_FIELDS')
            admitted[key].append((n,error,signature,cohort,opponent))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            rejected.append({'row': n,'reason': str(exc)})

    groups = defaultdict(list)
    valid, identical, conflicting, missing_clocks = [],0,0,0
    for key,candidates in sorted(admitted.items()):
        # Different alternate prices can refer to the same numeric projection.
        # Count an identical forecast/result/clock once; do not pick a winner
        # among conflicting copies, including invalid rows with known identity.
        if len(raw_keys[key]) != len(candidates) or len({r[2] for r in candidates}) != 1:
            conflicting += len(candidates)
            rejected.extend({'row':r[0],'reason':'CONFLICTING_PROJECTION_COPIES_QUARANTINED'} for r in candidates)
            continue
        first = candidates[0]
        for r in candidates[1:]:
            identical += 1
            rejected.append({'row':r[0],'reason':'IDENTICAL_PROJECTION_COPY_EXCLUDED'})
        _,error,_,cohort,opponent=first
        event=key[:2]
        valid.append((event,error))
        missing_clocks += int(cohort[-1]=='MISSING_CLOCK_FIELDS')
        dimensions={'sport':key[0],'market':key[2],'player_id':key[5],
                    'team_id':key[6],'opponent_id':opponent,'side':key[7]}
        for dimension,value in dimensions.items():
            if value:
                groups[(cohort,dimension,value)].append((event,error))
    report=[]
    for (cohort,dimension,value), group in sorted(groups.items()):
        event_count=len({event for event,_ in group})
        errors=[error for _,error in group]
        sport,market,period,stat,unit,orientation,model,clock_scope=cohort
        report.append({'dimension':dimension,'value':value,'sport':sport,'market':market,'period':period,
                       'stat':stat,'unit':unit,'orientation':orientation,'model_sha256':model,
                       'release_clock_scope':clock_scope,'n':len(errors),'distinct_events':event_count,
                       'mean_error_actual_minus_model':round(mean(errors),6),
                       'mae':round(mean(abs(x) for x in errors),6),
                       'mean_error_cluster95':_cluster_ci([(json.dumps(event),e) for event,e in group]),
                       'small_sample':event_count<30})
    return {'status':'PAPER_ERROR_DIAGNOSTIC_NO_MODEL_CHANGE','rows':len(rows),'accepted':len(valid),
            'independent_events':len({event for event,_ in valid}),
            'identical_projection_copies_excluded':identical,'conflicting_projection_rows':conflicting,
            'conflicting_event_clock_rows':clock_rows,'missing_fit_or_final_clock_rows':missing_clocks,
            'rejected':sorted(rejected,key=lambda r:r['row']),'groups':report,
            'source_authenticated':False,'wager_eligible':False,'stake_u':0}


def _ablation_key(row):
    """Canonical outcome identity; never use model version to split duplicates."""
    sport = str(row.get('sport') or '').strip()
    if sport and sport not in SPORTS:
        raise ValueError('INVALID_ABLATION_SPORT')
    event = row['event_id']
    market = row['market']
    selection = row['selection']
    if not all(isinstance(x, str) and x.strip() for x in (event, market, selection)):
        raise ValueError('MISSING_ABLATION_IDENTITY')
    market = _market_id(market)
    line = _canonical_line(row.get('line'))
    if market == 'ml' and line in ('', '0'):
        line = ''
    period = str(row.get('period') or '').strip().casefold()
    player = str(row.get('player_id') or '').strip().casefold()
    team = str(row.get('team_id') or '').strip().casefold()
    stat = str(row.get('stat') or '').strip().casefold()
    settlement = str(row.get('settlement') or '').strip().casefold()
    is_prop = 'prop' in market or market in ('attd', 'atd', 'firsttd', 'td2plus')
    modern = bool(sport and period)
    if modern and ((market == 'teamtotal' and not team) or (is_prop and not player)):
        raise ValueError('UNBOUND_ABLATION_SUBJECT')
    if modern and (market in ('spread', 'total', 'teamtotal') or 'prop' in market) and not line:
        raise ValueError('UNBOUND_ABLATION_LINE')
    key = (sport, event.strip(), market, selection.strip().casefold(),
           period, line, player, team, stat, settlement)
    return key, not modern


def _ablation_summary(clean):
    delta = [(json.dumps(event), baseline-candidate) for event, baseline, candidate in clean]
    events = len({event for event, _, _ in clean})
    return {'n': len(clean), 'events': events,
            'baseline_brier': round(mean(v for _,v,_ in clean),6) if clean else None,
            'candidate_brier': round(mean(v for _,_,v in clean),6) if clean else None,
            'delta_brier_positive_is_candidate_better': round(mean(v for _,v in delta),6) if delta else None,
            'delta_event_cluster95': _cluster_ci(delta),
            'small_sample': events < 30}


def paired_ablation(rows: list[dict]) -> dict:
    """Score frozen model pairs, never train or select an input-order winner.

    Legacy rows without sport/period remain descriptive, not authenticated.
    A model-pair comparison is evaluated only within its sport and exact pair.
    """
    rows = list(rows)
    duplicate_counts = Counter()
    clocks = defaultdict(set)
    for row in rows:
        try:
            key, _ = _ablation_key(row)
            duplicate_counts[key] += 1
            clocks[key[:2]].add(when(row['game_start_utc']))
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    clock_conflicts = {event for event, times in clocks.items() if len(times) > 1}
    excluded, by_pair = [], defaultdict(list)
    census = defaultdict(lambda: {'input': 0, 'accepted': 0, 'events': set(), 'reasons': Counter()})
    duplicate_rows = clock_rows = legacy = unverified_release = 0
    for n, row in enumerate(rows, 2):
        raw = row if isinstance(row, dict) else {}
        market_group = (str(raw.get('sport') or 'UNSCOPED_LEGACY'),
                        _market_id(str(raw.get('market') or 'UNKNOWN')))
        cell = census[market_group]
        cell['input'] += 1
        try:
            key, is_legacy = _ablation_key(row)
            event = key[:2]
            if event in clock_conflicts:
                clock_rows += 1
                raise ValueError('CONFLICTING_EVENT_KICKOFF_ALL_COPIES_QUARANTINED')
            if duplicate_counts[key] > 1:
                duplicate_rows += 1
                raise ValueError('DUPLICATE_EVAL_KEY_ALL_COPIES_QUARANTINED')
            freeze, start = when(row['forecast_asof_utc']), when(row['game_start_utc'])
            if when(row['feature_available_utc']) > freeze or freeze >= start:
                raise ValueError('PIT_VIOLATION')
            # When present, also enforce fit / result publication chronology.
            clock_fields = ('baseline_fitted_until_utc', 'candidate_fitted_until_utc', 'final_published_utc')
            for name in clock_fields[:2]:
                if row.get(name) and when(row[name]) >= freeze:
                    raise ValueError('TRAINING_NOT_EARLIER_THAN_FORECAST')
            if row.get(clock_fields[2]) and when(row[clock_fields[2]]) <= start:
                raise ValueError('IMPOSSIBLE_FINAL_PUBLICATION_TIME')
            hashes = ('baseline_model_sha256', 'candidate_model_sha256')
            if not all(digest_ok(row.get(x)) for x in hashes):
                raise ValueError('UNPINNED_MODELS')
            y = float(row['outcome'])
            if y not in (0., 1.):
                raise ValueError('BINARY_DECIDED_ONLY')
            pb = _valid_probability(row['baseline_probability'], 'baseline')
            pc = _valid_probability(row['candidate_probability'], 'candidate')
            cohort = (event[0], *(row[k] for k in hashes),
                      'LEGACY_UNBOUND' if is_legacy else 'SPORT_PERIOD_BOUND',
                      'MISSING_CLOCK_FIELDS' if not all(row.get(k) for k in clock_fields) else 'CLOCK_FIELDS_PRESENT')
            by_pair[cohort].append((event, (pb-y)**2, (pc-y)**2))
            cell['accepted'] += 1
            cell['events'].add(event)
            legacy += int(is_legacy)
            unverified_release += int(not all(row.get(k) for k in clock_fields))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            excluded.append({'row': n, 'reason': str(exc)})
            cell['reasons'][str(exc)] += 1
    clean = [item for group in by_pair.values() for item in group]
    summary = _ablation_summary(clean) if len(by_pair) <= 1 else _ablation_summary([])
    summary['n'] = len(clean)
    summary['events'] = len({event for event, _, _ in clean})
    summary['small_sample'] = summary['events'] < 30
    return {'status': 'ABLATION_SHADOW_ONLY_NO_ADOPTION', **summary, 'excluded': excluded,
            'input_rows': len(rows), 'duplicate_rows_quarantined': duplicate_rows,
            'conflicting_event_clock_rows_quarantined': clock_rows,
            'legacy_unbound_identity_rows': legacy,
            'missing_fit_or_final_clock_rows': unverified_release,
            'pooled_comparison_status': ('WITHHELD_MIXED_MODEL_OR_SPORT_COHORTS' if len(by_pair)>1
                                          else 'SINGLE_COHORT_RESEARCH_ONLY' if by_pair else 'NO_VALID_ROWS'),
            'by_model_pair': [{'sport': sport or 'UNSCOPED_LEGACY', 'baseline_model_sha256': baseline,
                               'candidate_model_sha256': candidate, 'identity_scope': identity_scope,
                               'release_clock_scope': clock_scope, **_ablation_summary(group)}
                              for (sport, baseline, candidate, identity_scope, clock_scope), group in sorted(by_pair.items())],
            'market_census': [{'sport': sport, 'market': market, 'input': cell['input'],
                               'accepted': cell['accepted'], 'excluded': cell['input']-cell['accepted'],
                               'independent_events': len(cell['events']), 'exclusion_reasons': dict(cell['reasons'])}
                              for (sport, market), cell in sorted(census.items())],
            'source_authenticated': False, 'wager_eligible': False, 'stake_u': 0,
            'warning': 'Only compare preregistered feature additions on a genuinely untouched date block; this script cannot establish training or release authenticity.'}


def market_census(rows: list[dict]) -> dict:
    """Every supplied offer row remains visible even if pricing is absent."""
    out = []
    for i,r in enumerate(rows, 2):
        key = {k:r.get(k,'') for k in ('sport','event_id','period','market','player_id','line')}
        missing = [k for k in ('sport','event_id','period','market') if not r.get(k)]
        if missing:
            status = 'INVALID_INVENTORY_ROW'
        elif str(r.get('offered','')).lower() in ('0','false'):
            status = 'NOT_OFFERED'
        elif str(r.get('offered','')).lower() not in ('1','true'):
            status = 'OFFER_STATUS_UNKNOWN'
        elif str(r.get('captured','')).lower() not in ('1','true'):
            status = 'NOT_CAPTURED'
        elif str(r.get('modeled','')).lower() not in ('1','true'):
            status = 'NO_MODEL'
        elif str(r.get('provenance','')).lower() not in ('1','true'):
            status = 'NO_PROVENANCE'
        else:
            status = 'PAPER_UNTIL_FORWARD_ACCEPTANCE'
        out.append({'row':i, **key, 'status': status})
    counts = {status:sum(v['status']==status for v in out) for status in sorted({x['status'] for x in out})}
    return {'status':'PAPER_MARKET_CENSUS', 'provided_inventory_n':len(out),
            'status_counts': counts, 'rows':out,
            'warning':'Only evaluates supplied offers; cannot infer sportsbook market availability.'}


def main(argv=None) -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['replay','bias','ablation','census'])
    p.add_argument('csv_file')
    p.add_argument('--report',required=True,help='Create-only output JSON')
    args=p.parse_args(argv)
    raw=Path(args.csv_file).read_bytes()
    rows=list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    f={'replay':replay,'bias':bias_analysis,'ablation':paired_ablation,'census':market_census}[args.mode]
    report=f(rows)
    report['source_sha256']=hashlib.sha256(raw).hexdigest()
    with Path(args.report).open('x',encoding='utf-8') as fp:
        json.dump(report,fp,indent=2,sort_keys=True,allow_nan=False)
        fp.write('\n')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
