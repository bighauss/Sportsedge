"""Metrics. Probabilities are for the event y=1. Prices are American odds."""
import math
import numpy as np

TAILS = [(">", 0.90), (">", 0.95), (">", 0.975), ("<", 0.10), ("<", 0.05), ("<", 0.025)]


def implied(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def novig(a, b):
    """two-way multiplicative no-vig probability of side a."""
    pa, pb = implied(a), implied(b)
    return pa / (pa + pb)


def payout(price):
    return price / 100 if price > 0 else 100 / -price


def ev(p, price):
    return p * payout(price) - (1 - p)


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return (p - y) ** 2


def logloss(p, y, eps=1e-4):
    p = np.clip(np.asarray(p, float), eps, 1 - eps); y = np.asarray(y, float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def calibration(p, y, edges=np.linspace(0, 1, 11)):
    """reliability table + ECE (bin-weighted |mean p - win rate|)."""
    p, y = np.asarray(p, float), np.asarray(y, float); rows = []; ece = 0.0
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        m = (p >= lo) & ((p < hi) if i < len(edges) - 2 else (p <= hi))
        if m.any():
            rows.append(dict(bin=f"{lo:.1f}-{hi:.1f}", n=int(m.sum()), mean_p=round(float(p[m].mean()), 4), rate=round(float(y[m].mean()), 4)))
            ece += m.mean() * abs(p[m].mean() - y[m].mean())
    return dict(ece=round(float(ece), 4), table=rows)


def tail_indicators(pits):
    pits = np.asarray(pits, float)
    return [((pits > q) if s == ">" else (pits < q)).astype(float) for s, q in TAILS], np.array([(1 - q) if s == ">" else q for s, q in TAILS])


def tce(pits):
    """tail calibration error: mean |observed - nominal| over the six PIT tail cells."""
    ind, nom = tail_indicators(pits)
    return float(np.mean([abs(i.mean() - n) for i, n in zip(ind, nom)]))


def mae(pred, actual):
    return np.abs(np.asarray(pred, float) - np.asarray(actual, float))


def bet_return(price, won, push=False):
    return 0.0 if push else (payout(price) if won else -1.0)


def clv(bet_price, close_fair_p):
    """closing-line value of a bet: EV of the bet price under the closing no-vig probability of the same side."""
    return ev(close_fair_p, bet_price)
