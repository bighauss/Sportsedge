"""HB2 pure functions (WD2 C, pre-registered). PAPER / 0u / NON_COUNTED."""
import numpy as np

M_REL, M_PLAT, M_PARK = 1500.0, 500.0, 10000.0
GAMMA_GRID = [round(-0.04 + 0.01 * i, 2) for i in range(9)]
FAT_CLIP = (0.85, 1.15)
NPA = 7          # PA counts above 7 are folded into 7
CAP = 5          # pmf buckets 0..4 plus 5+
IDX = {"1B": 0, "2B": 1, "3B": 2, "HR": 3, "O": 4}


def vec(r):
    return np.array([r["1B"], r["2B"], r["3B"], r["HR"], r["O"]], dtype=float)


def scale_hits(v, f):
    """v: (...,5) rates; f: scalar/array per hit type (...,4) or (...,) -> renormalised with O = 1 - hits."""
    v = np.array(v, dtype=float)
    f = np.asarray(f, dtype=float)
    h = v[..., :4] * (f if f.ndim and f.shape[-1:] == (4,) else f[..., None] if f.ndim else f)
    if np.any(h.sum(-1) >= 1):
        raise ValueError("RATE_RANGE")
    return np.concatenate([h, 1 - h.sum(-1, keepdims=True)], -1)


def park_factors(park_counts, park_pa, L):
    """per hit type: ((n_t + M*L_t)/(PA + M))/L_t."""
    return np.array([((park_counts.get(t, 0) + M_PARK * L[t]) / (park_pa + M_PARK)) / L[t] for t in ("1B", "2B", "3B", "HR")])


def platoon_mult(h_vs, pa_vs, h_all, pa_all, lg_ratio):
    if pa_all <= 0 or h_all <= 0:
        return lg_ratio
    rb = h_all / pa_all
    return ((h_vs + M_PLAT * lg_ratio * rb) / (pa_vs + M_PLAT)) / rb


def fatigue_mult(gamma, z):
    return np.clip(1 + gamma * np.asarray(z, dtype=float), *FAT_CLIP)


def faces_starter(slot, ebf):
    """(N,) slot, (N,) ebf -> (N, NPA) bool: PA j faces the starter iff slot + 9(j-1) <= ebf."""
    j = np.arange(1, NPA + 1)
    return (np.asarray(slot)[:, None] + 9 * (j[None, :] - 1)) <= np.asarray(ebf)[:, None]


def ladder_pmfs(pa_w, sp_mask, R_sp, R_bp):
    """Vectorised. pa_w (N, NPA+1) weights for n=0..NPA; sp_mask (N,NPA); R_* (N,5).
    Returns hits pmf and TB pmf, each (N, CAP+1) with the last bucket = CAP or more."""
    N = len(pa_w)
    H = np.zeros((N, CAP + 1)); H[:, 0] = 1
    T = H.copy()
    outH = pa_w[:, :1] * H; outT = pa_w[:, :1] * T
    for j in range(NPA):
        q = np.where(sp_mask[:, j:j + 1], R_sp, R_bp)
        h = q[:, :4].sum(1, keepdims=True)
        nH = H * (1 - h)
        nH[:, 1:] += H[:, :-1] * h
        nH[:, CAP] += H[:, CAP] * h[:, 0]
        H = nH
        kern = np.stack([q[:, 4], q[:, 0], q[:, 1], q[:, 2], q[:, 3]], 1)  # TB 0..4
        nT = np.zeros_like(T)
        for s in range(5):
            if s == 0:
                nT += T * kern[:, :1]
            else:
                nT[:, s:] += T[:, :-s] * kern[:, s:s + 1]
                nT[:, CAP] += T[:, CAP - s + 1:].sum(1) * kern[:, s]
        T = nT
        outH += pa_w[:, j + 1:j + 2] * H; outT += pa_w[:, j + 1:j + 2] * T
    return outH, outT


def p_over(pmf, line):
    k = np.arange(pmf.shape[-1])
    return (pmf * (k > line)).sum(-1)


def ladder_ll(pmf, y, ladder):
    y = np.asarray(y)
    out = np.zeros(len(y))
    for x in ladder:
        p = np.clip(p_over(pmf, x), 1e-12, 1 - 1e-12)
        out += -np.where(y > x, np.log(p), np.log(1 - p))
    return out / len(ladder)
