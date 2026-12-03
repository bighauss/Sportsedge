"""MA1: DK-anchored props (pre-registered). PAPER / 0u / NON_COUNTED."""
import math

RIDGE, MIN_PRIOR, BETA_CAP, CLIP = 10.0, 50, 2.0, 0.01


def logit(p):
    if not 0 < p < 1:
        raise ValueError("P_RANGE")
    return math.log(p / (1 - p))


def sigmoid(x):
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


def signal(p_model, p_dk):
    pm = min(1 - CLIP, max(CLIP, p_model))
    return logit(pm) - logit(p_dk)


def anchored(p_dk, z, beta):
    return sigmoid(logit(p_dk) + beta * z)


def fit_beta(data, ridge=RIDGE, min_n=MIN_PRIOR, cap=BETA_CAP, iters=50):
    """data: [(logit_dk, z, y)]. Maximize sum loglik - ridge*beta^2 by Newton. < min_n rows -> 0."""
    if len(data) < min_n:
        return 0.0
    b = 0.0
    for _ in range(iters):
        g, h = -2 * ridge * b, -2 * ridge
        for a, z, y in data:
            p = sigmoid(a + b * z)
            g += (y - p) * z
            h -= p * (1 - p) * z * z
        step = g / h
        b = max(-cap, min(cap, b - step))
        if abs(step) < 1e-10:
            break
    return b
