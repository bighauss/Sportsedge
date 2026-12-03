"""KD1 / K1-ablation pure functions (WD2, pre-registered). PAPER / 0u / NON_COUNTED."""
import math
import numpy as np
from scipy import stats

BF = np.arange(3, 41)
KMAX = 40
C_GRID = [round(0.90 + 0.01 * i, 2) for i in range(21)]
SD_GRID = [3.0 + 0.5 * i for i in range(11)]
PHI_GRID = [25, 50, 100, 200, 400, math.inf]


def bf_weights(mean_bf, sd):
    z2 = (BF + 0.5 - mean_bf) / sd
    z1 = (BF - 0.5 - mean_bf) / sd
    w = stats.norm.cdf(z2) - stats.norm.cdf(z1)
    return w / w.sum()


def k_pmf(mean_bf, k_rate, sd=4.5, phi=math.inf):
    """Mixture over truncated-Normal BF of Binomial(BF, p) or BetaBinomial(BF, p*phi, (1-p)*phi). pmf over 0..40."""
    if not 0 < k_rate < 1:
        raise ValueError("K_RATE")
    w = bf_weights(mean_bf, sd)
    k = np.arange(KMAX + 1)
    if math.isinf(phi):
        M = stats.binom.pmf(k[None, :], BF[:, None], k_rate)
    else:
        M = stats.betabinom.pmf(k[None, :], BF[:, None], k_rate * phi, (1 - k_rate) * phi)
    return w @ M


def poisson_pmf(mu):
    k = np.arange(KMAX + 1)
    p = stats.poisson.pmf(k, max(mu, 1e-6))
    return p / p.sum()


def log_score(pmf, k):
    return -math.log(max(float(pmf[min(k, KMAX)]), 1e-12))


def p_over(pmf, line):
    return float(pmf[np.arange(len(pmf)) > line].sum())


def mean_of(pmf):
    return float(np.dot(np.arange(len(pmf)), pmf))


def var_of(pmf):
    m = mean_of(pmf)
    return float(np.dot((np.arange(len(pmf)) - m) ** 2, pmf))


def log5(p, o, lg):
    num = p * o / lg
    return num / (num + (1 - p) * (1 - o) / (1 - lg))


def fit_stagewise(starts, rate_fn):
    """starts: dicts with ebf, k and fields used by rate_fn(start, c). Returns (c, sd, phi) maximising mean log pmf."""
    def score(c, sd, phi):
        return sum(log_score(k_pmf(s["ebf"], min(max(rate_fn(s) * c, 1e-4), 0.9999), sd, phi), s["k"]) for s in starts) / len(starts)
    c = min(C_GRID, key=lambda c_: score(c_, 4.5, math.inf))
    sd = min(SD_GRID, key=lambda s_: score(c, s_, math.inf))
    phi = min(PHI_GRID, key=lambda f_: score(c, sd, f_))
    return c, sd, phi, score(c, sd, phi)
