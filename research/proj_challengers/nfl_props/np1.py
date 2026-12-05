"""NP1 NFL player-prop projection challenger (pre-registered). New file; the locked props_p1 model is untouched.
PAPER / 0u / NON_COUNTED."""
import bisect

HL, K_OPP_GAMES = 4.0, 2.0
EFF_PSEUDO = {"targets": 40.0, "carries": 60.0, "attempts": 150.0}
OPP_SHRINK_GAMES, OPP_EXP = 6.0, 0.5
STAT_SPEC = {  # stat -> (opportunity, numerator for efficiency)
    "receiving_yards": ("targets", "receiving_yards"),
    "receptions": ("targets", "receptions"),
    "rushing_yards": ("carries", "rushing_yards"),
    "passing_yards": ("attempts", "passing_yards"),
}


def ewma(values, hl=HL):
    """Most recent value last. Returns (weighted mean, effective n). Empty -> (None, 0)."""
    v = list(values)[-16:]
    if not v:
        return None, 0.0
    w = [0.5 ** ((len(v) - 1 - i) / hl) for i in range(len(v))]
    return sum(a * b for a, b in zip(w, v)) / sum(w), sum(w)


def shrink_mean(m, n_eff, prior, k):
    if m is None:
        return prior
    return (n_eff * m + k * prior) / (n_eff + k)


def efficiency(num, opp, league_ratio, pseudo):
    if opp < 0 or pseudo <= 0:
        raise ValueError("EFF_ARGS")
    return (num + pseudo * league_ratio) / (opp + pseudo)


def opp_factor(allowed_total, games, league_per_game, k=OPP_SHRINK_GAMES, exp=OPP_EXP):
    if league_per_game <= 0:
        return 1.0
    per = (allowed_total + k * league_per_game) / (games + k)
    # negative yardage allowed (e.g. QB kneels) can make `per` <= 0; floor at 5% of league so the factor stays real
    per = max(per, 0.05 * league_per_game)
    return (per / league_per_game) ** exp


def ratio_quantiles(ratios):
    """Sorted empirical actual/mean ratios (training seasons only)."""
    r = sorted(x for x in ratios if x == x)
    if not r:
        raise ValueError("NO_RATIOS")
    return r


def p_over(mean, line, ratios):
    """P(actual > line) with actual = mean * R, R from the empirical ratio list."""
    if mean <= 0:
        return 0.0 if line >= 0 else 1.0
    thr = line / mean
    i = bisect.bisect_right(ratios, thr)
    return (len(ratios) - i) / len(ratios)
