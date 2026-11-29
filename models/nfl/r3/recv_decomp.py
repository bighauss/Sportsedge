"""C1-recv challenger: receiving yards = snap% x 60 x targets/snap x yards/target.
Each component EWMA over prior games only, shrunk to position priors. Params fixed 2026-11-29.
Dev results (MAE, WR/TE): 2024 P1 20.93 -> 19.99; 2026 wk1-12 P1 20.64 -> 19.70."""
import numpy as np, collections, sys
from props_model import load, walk
PRIORS = {'WR': (.11, 8.0), 'TE': (.10, 7.5)}  # targets/snap, yards/target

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

if __name__ == '__main__':
    rows = load(); R = Recv(rows); seasons = {int(s) for s in sys.argv[1:]} or {2025, 2026}
    a, b, y = [], [], []
    for g, p in walk(rows, seasons):
        if g['position'] not in PRIORS: continue
        d = R.project(g['player_id'], g['position'], g['season'] * 100 + g['week'])
        if d is None: continue
        a.append(p['receiving_yards']); b.append(d); y.append(g['receiving_yards'])
    a, b, y = map(np.array, (a, b, y))
    print('n', len(y), 'MAE P1', round(np.abs(y - a).mean(), 2), 'C1', round(np.abs(y - b).mean(), 2))
