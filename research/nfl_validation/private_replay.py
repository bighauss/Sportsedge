"""Private offline diagnostics only. Never changes the card or certifies source identity."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

GAME = {f'{p} {m}' for p in ('FG', '1H') for m in ('moneyline', 'spread', 'total')}
SCOPE = GAME | {'2H', 'Q1', 'Q2', 'Q3', 'Q4', 'Team totals', 'Alternate lines', 'SGP',
                'Pass yards', 'Pass TDs', 'Rush yards', 'Rush + receiving yards',
                'Receptions', 'Receiving yards', 'First TD', 'Anytime TD', '2+ TD'}


def pair(r):
    prices = []
    for key in ('DK A', 'DK B'):
        v = r[key]
        if not v or not re.fullmatch(r'[+-]?[1-9][0-9]{2,6}', v):
            return None
        a = int(v)
        prices.append(1 + (a / 100 if a > 0 else -100 / a))
    return prices


def valid_game(r):
    sides = r['Game'].split(' @ ')
    if len(set(sides)) != 2 or len(sides) != 2 or not all(sides):
        return False
    if r['Market'].endswith('total'):
        sides = ['Under', 'Over']
    if [r['B'], r['A or displayed player']] != sides:
        return False
    if r['Market'].endswith('moneyline'):
        return r['Line A'] == ''
    line = r['Line A']
    return bool(re.fullmatch(r'[+-]?[0-9]{1,3}(?:\.[05])?', line)) and (
        not r['Market'].endswith('total') or float(line) > 0)


def time(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('missing timezone')
    return t


def summarize(entries):
    brier, dk, loss, dk_loss, calibration = [], [], [], [], []
    pnl = defaultdict(float)
    games, stakes = set(), 0
    for e, (a, b) in entries:
        games.add(e['game_id'])
        if e['selected'] != 'PASS':
            stakes += 1
            payout = a if e['selected'] == 'A' else b
            if e['result'] != 'PUSH':
                pnl[time(e['settled'])] += payout - 1 if e['selected'] == e['result'] else -1
        if e['result'] == 'PUSH':
            continue
        y = int(e['result'] == 'A')
        p, q = e['p_a'] / (1 - e['p_push']), b / (a + b)
        calibration.append(p - y)
        for prob, errors, losses in [(p, brier, loss), (q, dk, dk_loss)]:
            errors.append((prob - y)**2)
            losses.append(-math.log(max(1e-15, prob if y else 1 - prob)))
    peak = equity = dd = 0
    for _, change in sorted(pnl.items()):
        equity += change
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    # One row per fixture per family. Exact one-sided sign test ignores ties.
    wins = sum(x < y for x, y in zip(brier, dk))
    n = sum(x != y for x, y in zip(brier, dk))
    tail = sum(math.comb(n, i) for i in range(wins, n+1)) / 2**n if n else 1
    return dict(games=len(games), decisive=len(brier), pushes=len(entries)-len(brier),
                brier=mean(brier) if brier else None, dk_brier=mean(dk) if dk else None,
                log_loss=mean(loss) if loss else None, dk_log_loss=mean(dk_loss) if dk_loss else None,
                calibration_bias=mean(calibration) if calibration else None,
                selected=stakes, roi=equity/stakes if stakes else None, max_drawdown=dd if stakes else None,
                brier_sign_p_bonferroni=min(1, tail*len(SCOPE)))


def replay(board, evidence=()):
    digest = hashlib.sha256(board).hexdigest()
    reader = csv.DictReader(io.StringIO(board.decode('utf-8-sig')))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError('bad CSV header')
    rows = list(reader)
    linked = {}
    for e in evidence:
        i = e['row']
        if (type(i) is not int or not 1 <= i <= len(rows) or i in linked
                or e['board_sha256'] != digest):
            raise ValueError('board mismatch or duplicate')
        linked[i] = e
    coverage, scores = defaultdict(Counter), defaultdict(list)
    counts = Counter((r['Game'], r['Market']) for r in rows)
    for i, r in enumerate(rows, 1):
        m = r['Market']
        prices = pair(r)
        if not prices:
            status = 'NO_PRICE'
        elif m not in GAME:
            status = 'NO_MODEL'
        elif not valid_game(r) or counts[r['Game'], m] != 1:
            status = 'AMBIGUOUS'
        elif i not in linked:
            status = 'NO_LINKED_EVIDENCE'
        else:
            e = linked.pop(i)
            p, push = e['p_a'], e['p_push']
            if (e['game'] != r['Game'] or e['market'] != m or not e['game_id']
                    or any(prev['game_id'] == e['game_id'] for prev, _ in scores[m])
                    or e['selected'] not in ('A', 'B', 'PASS') or e['result'] not in ('A', 'B', 'PUSH')
                    or any(type(x) not in (float, int) or not 0 <= x <= 1 for x in (p, push))
                    or push >= 1 or p > 1 - push
                    or not (time(e['trained_until']) < time(e['predicted']) < time(e['kickoff'])
                            < time(e['settled']) and time(e['captured']) <= time(e['predicted']))):
                raise ValueError('invalid evidence')
            scores[m].append((e, prices))
            status = 'DIAGNOSTIC_ONLY'
        coverage[m][status] += 1
    if linked:
        raise ValueError('cannot link unpaired or unsupported quote')
    for m in SCOPE - coverage.keys():
        coverage[m]['NO_DATA'] = 1
    return dict(attempted=len(rows), games=len({r['Game'] for r in rows}),
                coverage=coverage, metrics={m: summarize(v) for m, v in scores.items()},
                validations=0, policy='PAPER / 0u. No source authentication or promotion.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.board.read_bytes(), json.loads(args.evidence.read_text())
                            if args.evidence else []), indent=2, sort_keys=True))
