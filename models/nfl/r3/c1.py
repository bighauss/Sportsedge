import numpy as np, collections
PRIORS = {'WR': (.11, 8.0), 'TE': (.10, 7.5)}
def ew(vals, ws, hl, prior, K):
    if not vals: return prior
    w = np.array([0.5 ** ((len(vals) - 1 - i) / hl) for i in range(len(vals))]) * np.array(ws)
    return (np.sum(w * np.array(vals)) + K * prior) / (w.sum() + K)
class Recv:
    def __init__(self, rows):
        self.by = collections.defaultdict(list)
        for g in rows: self.by[g['player_id']].append(g)
    def project(self, pid, pos, before):
        h = [x for x in self.by[pid] if x['season'] * 100 + x['week'] < before][-16:]
        if len(h) < 3 or pos not in PRIORS: return None
        tps0, ypt0 = PRIORS[pos]
        snap = ew([x['pct'] for x in h], [1] * len(h), 3, np.mean([x['pct'] for x in h]), 1)
        tps = ew([x['targets'] / max(x['pct'] * 60, 1) for x in h], [x['pct'] * 60 for x in h], 6, tps0, 40)
        t = [x for x in h if x['targets'] > 0]
        ypt = ew([x['receiving_yards'] / x['targets'] for x in t], [x['targets'] for x in t], 10, ypt0, 15)
        return snap * 60 * tps * ypt
