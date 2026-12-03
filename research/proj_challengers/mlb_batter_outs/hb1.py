"""HB1 (batter hits / total bases) and O1 (pitcher outs) pure functions. Pre-registered; PAPER / 0u / NON_COUNTED."""
from research.proj_challengers.mlb_pitcher_k import k1

TYPES = ("1B", "2B", "3B", "HR", "O")
TB = {"1B": 1, "2B": 2, "3B": 3, "HR": 4, "O": 0}
M_BAT, M_BAT_PRIOR, M_PIT_H = 200.0, 300.0, 300.0
M_OUT, M_OUT_PRIOR = 150.0, 200.0
HITS_LADDER, TB_LADDER = (0.5, 1.5), (0.5, 1.5, 2.5)
OUTS_LADDER = (14.5, 15.5, 16.5, 17.5, 18.5)
B0_OUTS_SD = 3.5
OUT_EVENTS = {"field_out": 1, "force_out": 1, "fielders_choice_out": 1, "sac_fly": 1, "sac_bunt": 1, "strikeout": 1,
              "grounded_into_double_play": 2, "double_play": 2, "strikeout_double_play": 2,
              "sac_fly_double_play": 2, "triple_play": 3}
HIT_EVENTS = {"single": "1B", "double": "2B", "triple": "3B", "home_run": "HR"}


def outs_on_event(ev):
    return OUT_EVENTS.get(ev, 0)


def shrink_rates(counts, n, prior, m):
    """counts: {type: k}; prior: {type: p} summing to 1 -> shrunk rate dict summing to 1."""
    if n < 0 or m <= 0:
        raise ValueError("SHRINK_ARGS")
    out = {t: (counts.get(t, 0) + m * prior[t]) / (n + m) for t in TYPES}
    s = sum(out.values())
    return {t: v / s for t, v in out.items()}


def hit_rate(r):
    return r["1B"] + r["2B"] + r["3B"] + r["HR"]


def adjust_for_pitcher(rates, pitcher_hit_rate, league_hit_rate):
    """Scale hit types by log5(batter hit, pitcher hit-allowed, league hit)/batter hit; keep hit-type mix."""
    h = hit_rate(rates)
    target = k1.log5(h, pitcher_hit_rate, league_hit_rate)
    f = target / h
    out = {t: rates[t] * f for t in ("1B", "2B", "3B", "HR")}
    out["O"] = 1 - sum(out.values())
    if out["O"] <= 0:
        raise ValueError("RATE_RANGE")
    return out


def _conv(a, b):
    out = [0.0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        if x:
            for j, y in enumerate(b):
                out[i + j] += x * y
    return out


def mixture(pa_dist, per_pa):
    """pa_dist: {n_pa: weight}; per_pa: pmf of the per-PA count -> pmf of the game total."""
    s = sum(pa_dist.values())
    if s <= 0:
        raise ValueError("PA_DIST_EMPTY")
    res = [0.0]
    cur, done = [1.0], 0
    for n in sorted(pa_dist):
        while done < n:
            cur = _conv(cur, per_pa); done += 1
        w = pa_dist[n] / s
        if len(res) < len(cur):
            res += [0.0] * (len(cur) - len(res))
        for i, p in enumerate(cur):
            res[i] += w * p
    return res


def hits_pmf(pa_dist, rates):
    h = hit_rate(rates)
    return mixture(pa_dist, [1 - h, h])


def tb_pmf(pa_dist, rates):
    per = [0.0] * 5
    for t in TYPES:
        per[TB[t]] += rates[t]
    return mixture(pa_dist, per)


def outs_pmf(mean_bf, out_rate):
    pmf = k1.k_pmf(mean_bf, out_rate)
    capped = pmf[:27] + [sum(pmf[27:])]
    return capped


def normal_pmf(mu, sd, kmax=27):
    import math
    w = [0.5 * (math.erf((k + 0.5 - mu) / (sd * math.sqrt(2))) - math.erf((k - 0.5 - mu) / (sd * math.sqrt(2)))) for k in range(kmax + 1)]
    s = sum(w)
    return [x / s for x in w]
