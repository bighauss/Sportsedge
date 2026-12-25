"""Research only. Feed timestamped availability and usage into traced game draws."""
from collections import Counter, defaultdict
from copy import deepcopy
from random import Random

import numpy as np

from .replay import forecast
from research.nfl_drive_sim.drive_sim import game_seed
from research.nfl_usage_props.shared_joint_ledger import build
from research.nfl_usage_props.shared_shadow import d2_team_means


def workload_draws(draws, fixture, inputs, prior, target, snapshots, kickoff, asof, seed):
    """Use one target ticket per opportunity. Completed passes sample tickets without replacement."""
    configs = deepcopy(inputs)
    extra = defaultdict(list)
    prior = list(prior)
    for i, side in enumerate(('home','away')):
        team = fixture[side]
        cfg, snap = configs[team], snapshots[team]
        qb = cfg['qb']
        if (snap['game_id'] != fixture['game_id'] or set(snap['out']) != set(qb['inactive_ids'])
                or snap['kickoff'] != kickoff.isoformat()):
            raise ValueError('AVAILABILITY_MISMATCH')
        pool = forecast(prior, team, target, qb['roster_roles'], d2_team_means(draws,side=side),
                        snapshot=snap, asof=asof, kickoff=kickoff)
        labels = sorted(set(pool['players']) - set(snap['out'])) + [None]
        rng = {k:Random(game_seed((fixture['game_id'],team,k),seed)) for k in ('tgt','car','rec')}
        cfg.pop('reception_weights',None)
        cfg['reception_counts'] = []
        for d in draws:
            tickets = {}
            for k, stat in [('tgt','targets'),('car','carries')]:
                n = d['opportunities'][k][i]
                weights = [pool['players'][p][k] for p in labels[:-1]] + [pool['residual'][k]]
                tickets[k] = rng[k].choices(labels,weights=weights,k=n) if n else []
                counts = Counter(tickets[k])
                for pid in labels:
                    if pid is None or k in pool['supported_fields'].get(pid,()):
                        extra[team,pid,stat if pid else 'unassigned_'+stat].append(counts[pid])
            c = d['gross_pass']['completions'][i]
            if c > len(tickets['tgt']) or d['gross_pass']['attempts'][i] != d['opportunities']['att'][i]:
                raise ValueError('PASS_OPPORTUNITY_MISMATCH')
            cfg['reception_counts'].append(dict(Counter(rng['rec'].sample(tickets['tgt'],c))))
    columns = build(draws,fixture,configs,seed)
    columns.update({k:np.asarray(v) for k,v in extra.items()})
    return columns
