"""K1: MLB starting-pitcher strikeout projection (pre-registered in PREREGISTRATION.md). PAPER / 0u / NON_COUNTED.
Separate from the frozen models/mlb model. Pure functions here are unit-tested; data loading is in run_k1.py."""
import math

M_PITCHER = 150.0
M_PRIOR_LEAGUE = 200.0
M_OPP = 300.0
BF_SD = 4.5
BF_PRIOR_STARTS = 3.0
BF_MIN, BF_MAX = 3, 40
LADDER = (3.5, 4.5, 5.5, 6.5, 7.5)


def shrink(k, n, prior, m):
    if n < 0 or m <= 0:
        raise ValueError("SHRINK_ARGS")
    return (k + m * prior) / (n + m)


def pitcher_prior(prev_k, prev_bf, league):
    """Previous-season K% shrunk to league with 200 BF; league if no previous season."""
    if not prev_bf:
        return league
    return shrink(prev_k, prev_bf, league, M_PRIOR_LEAGUE)


def pitcher_rate(cur_k, cur_bf, prior):
    return shrink(cur_k, cur_bf, prior, M_PITCHER)


def opp_rate(opp_k, opp_pa, league):
    return shrink(opp_k, opp_pa, league, M_OPP)


def log5(p, o, lg):
    """Odds-ratio combination of pitcher rate p and opponent rate o against league rate lg."""
    for v in (p, o, lg):
        if not 0 < v < 1:
            raise ValueError("RATE_RANGE")
    num = p * o / lg
    return num / (num + (1 - p) * (1 - o) / (1 - lg))


def expected_bf(recent_bf, league_bf):
    recent = list(recent_bf)[-10:]
    return (sum(recent) + BF_PRIOR_STARTS * league_bf) / (len(recent) + BF_PRIOR_STARTS)


def _binom_pmf(n, p):
    out = [0.0] * (n + 1)
    q = 1 - p
    out[0] = q ** n
    for k in range(1, n + 1):
        out[k] = out[k - 1] * (n - k + 1) / k * (p / q) if q > 0 else (1.0 if k == n else 0.0)
    return out


def k_pmf(mean_bf, k_rate, sd=BF_SD):
    """Mixture over discretized, truncated Normal BF of Binomial(BF, k_rate). Returns list pmf over K."""
    if not 0 < k_rate < 1 or not math.isfinite(mean_bf):
        raise ValueError("K_ARGS")
    w = {}
    for b in range(BF_MIN, BF_MAX + 1):
        z1, z2 = (b - 0.5 - mean_bf) / sd, (b + 0.5 - mean_bf) / sd
        w[b] = 0.5 * (math.erf(z2 / math.sqrt(2)) - math.erf(z1 / math.sqrt(2)))
    s = sum(w.values())
    pmf = [0.0] * (BF_MAX + 1)
    for b, wb in w.items():
        for k, pk in enumerate(_binom_pmf(b, k_rate)):
            pmf[k] += wb / s * pk
    return pmf


def poisson_pmf(mu, kmax=BF_MAX):
    mu = max(mu, 1e-6)
    out = [math.exp(-mu)]
    for k in range(1, kmax + 1):
        out.append(out[-1] * mu / k)
    s = sum(out)
    return [x / s for x in out]


def p_over(pmf, line):
    return sum(p for k, p in enumerate(pmf) if k > line)


def mean_of(pmf):
    return sum(k * p for k, p in enumerate(pmf))
