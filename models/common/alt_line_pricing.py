"""Shared alternate-line (ladder) pricing for SportsEdge. PAPER / 0u math only.

Sport-agnostic: prices one two-sided alternate rung from a model mean and SD of
an integer-valued score quantity (a margin or a points total). It owns no
model, no SD and no policy; each sport passes its own frozen distribution and
keeps its own validation, ranking, sizing and owner scope.

Distribution: the sport's existing Normal(mu, sd), read on whole-point scores
with a continuity correction. For a half-point line this is exactly the
continuous tail the frozen pricers already use (P(X >= k+1) = P(N > k + 0.5));
for a whole-point line it splits the mass of the line itself out as a push.
The same math as CBB's native score model (_line_probs / ev_per_unit), now in
one place that any lane can import. No key-number adjustment is applied:
none has been validated, so none is invented.

Where it applies: CFB, NFL, CBB margins and totals; MLB run lines and totals
only with an SD the MLB lane has fitted (a normal is a weak fit for low run
counts); PGA has no line market of this shape.

A ladder is checked before anything is priced:
  * a malformed or non-finite line, or a quote that is not valid American odds -> ALT_BAD_QUOTE
  * a rung at the main line -> ALT_DUPLICATES_MAIN (the main pricer already prices it)
  * the same line quoted twice with different prices -> ALT_CONFLICTING_DUPLICATE (both refused);
    an exact repeat collapses to one rung
  * the market's no-vig probability must move with the line (home cover rises as the home line
    rises; Over falls as the total rises), main line included. Both rungs of a pair that moves the
    wrong way by more than MONO_TOL are refused ALT_LADDER_NOT_MONOTONE: that is a mis-keyed or
    mis-oriented capture, never an edge.
Prices are kept exactly as quoted (the integer American odds), never rounded or re-derived.
"""
from __future__ import annotations

import math

MONO_TOL = 0.02          # same tolerance as CBB's ladder check (models/cbb/cbb_pricing.py)
MAX_ABS_PRICE = 100000
KINDS = ("spread", "total")


class AltLineError(ValueError):
    pass


def norm_cdf(z):
    return (1 + math.erf(z / math.sqrt(2))) / 2


def line_probs(mu, sd, threshold):
    """(P(X > threshold), P(X == threshold), P(X < threshold)) for an integer score X ~ round(N(mu, sd))."""
    if not (isinstance(sd, (int, float)) and math.isfinite(sd) and sd > 0):
        raise AltLineError("SD_INVALID")
    if not (isinstance(mu, (int, float)) and math.isfinite(mu)):
        raise AltLineError("MEAN_INVALID")
    t = float(threshold)
    if not math.isfinite(t) or (t * 2) != int(t * 2):
        raise AltLineError("LINE_NOT_ON_HALF_POINT_GRID")
    if t.is_integer():
        lo, hi = norm_cdf((t - 0.5 - mu) / sd), norm_cdf((t + 0.5 - mu) / sd)
        return 1 - hi, hi - lo, lo
    below = norm_cdf((t - mu) / sd)
    return 1 - below, 0.0, below


def american(v):
    """Integer American odds exactly as quoted, or AltLineError."""
    if isinstance(v, bool) or v is None:
        raise AltLineError("PRICE_MISSING")
    if isinstance(v, float):
        if not math.isfinite(v) or v != int(v):
            raise AltLineError("PRICE_NOT_INTEGER")
        v = int(v)
    if isinstance(v, str):
        s = v.strip().replace("\u2212", "-")
        if not s.lstrip("+-").isdigit():
            raise AltLineError("PRICE_NOT_INTEGER")
        v = int(s)
    if not isinstance(v, int) or abs(v) < 100 or abs(v) > MAX_ABS_PRICE:
        raise AltLineError("PRICE_NOT_AMERICAN")
    return v


def decimal(a):
    a = american(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def novig(a, b):
    pa, pb = 1 / decimal(a), 1 / decimal(b)
    return pa / (pa + pb), pb / (pa + pb)


def ev_per_unit(p_win, p_push, price):
    """Expected return per 1u at the quoted price; a push refunds the stake."""
    return p_win * (decimal(price) - 1) - (1 - p_win - p_push)


def blend(p_win, p_market, w, p_push=0.0):
    """Model weight w on the model's win probability; the market's two-way no-vig probability
    is scaled by (1 - push) so win + push + loss still sums to one. push = 0 gives the
    ordinary w * p_model + (1 - w) * p_market blend."""
    return w * p_win + (1 - w) * (1 - p_push) * p_market


def _side_a_prob(kind, line, mu, sd):
    """(side_a win, push, side_b win). spread: line is the HOME line, side_a = home covers
    (margin + line > 0), mu/sd are the home margin's. total: side_a = Over."""
    if kind == "spread":
        return line_probs(mu, sd, -line)
    if kind == "total":
        return line_probs(mu, sd, line)
    raise AltLineError("KIND_UNSUPPORTED")


def check_ladder(kind, rungs, main=None):
    """Validate a ladder. rungs: iterable of (line, price_a, price_b) with side_a = home cover
    (spread, home line) or Over (total). main: (line, price_a, price_b) of the posted main line,
    or None. Returns (kept [(line, int a, int b)] sorted by line, refused [(line, reason)])."""
    if kind not in KINDS:
        raise AltLineError("KIND_UNSUPPORTED")
    refused, seen = [], {}
    for r in rungs:
        try:
            line = float(r[0])
            if isinstance(r[0], bool) or not math.isfinite(line) or line * 2 != int(line * 2):
                raise AltLineError("LINE_NOT_ON_HALF_POINT_GRID")
            q = (american(r[1]), american(r[2]))
        except (AltLineError, TypeError, ValueError, IndexError, OverflowError):
            refused.append((r[0] if isinstance(r, (list, tuple)) and r else None,
                            "ALT_BAD_QUOTE: line or price is not a valid quote"))
            continue
        if line in seen and seen[line] != q:
            seen[line] = None              # conflicting duplicate: refuse every quote at this line
        elif line not in seen:
            seen[line] = q
    kept = []
    main_pt = None
    if main is not None:
        try:
            main_pt = (float(main[0]), novig(main[1], main[2])[0])
        except (AltLineError, TypeError, ValueError, IndexError, OverflowError):
            main_pt = None
    for line, q in sorted(seen.items()):
        if q is None:
            refused.append((line, "ALT_CONFLICTING_DUPLICATE: two different quotes at this line"))
        elif main_pt is not None and line == main_pt[0]:
            refused.append((line, "ALT_DUPLICATES_MAIN: the main line is priced as the main market"))
        else:
            kept.append((line, q[0], q[1]))
    # side_a no-vig probability against the line: home cover rises with the home line, Over falls
    sign = 1 if kind == "spread" else -1
    pts = [(l, novig(a, b)[0], False) for l, a, b in kept]
    if main_pt is not None:
        pts.append((main_pt[0], main_pt[1], True))
    pts.sort()
    bad = set()
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if sign * (pts[j][1] - pts[i][1]) < -MONO_TOL:
                for p in (pts[i], pts[j]):
                    if not p[2]:
                        bad.add(p[0])
    out = []
    for l, a, b in kept:
        if l in bad:
            refused.append((l, "ALT_LADDER_NOT_MONOTONE: market probability moves against the line "
                               "(mis-keyed or mis-oriented capture)"))
        else:
            out.append((l, a, b))
    return out, refused


def price_rung(kind, line, price_a, price_b, mu, sd, w):
    """Both sides of one rung. Returns a dict with, per side: win, push, loss, market no-vig,
    blend, ev_raw (model alone) and ev_blend, plus the exact quoted prices."""
    pa, push, pb = _side_a_prob(kind, float(line), mu, sd)
    ma, mb = novig(price_a, price_b)
    a, b = american(price_a), american(price_b)
    out = {"kind": kind, "line": float(line), "push": push, "price": (a, b)}
    for side, p_win, p_loss, mk, price in (("a", pa, pb, ma, a), ("b", pb, pa, mb, b)):
        pbl = blend(p_win, mk, w, push)
        out[side] = {"win": p_win, "loss": p_loss, "market": mk, "blend": pbl,
                     "ev_raw": ev_per_unit(p_win, push, price),
                     "ev_blend": ev_per_unit(pbl, push, price)}
    return out


def ladder_side_probs(kind, lines, mu, sd):
    """Model side_a win probabilities over a ladder, with a hard monotonicity check
    (a non-monotone model ladder is a defect, never priced)."""
    probs = [(_side_a_prob(kind, float(l), mu, sd)[0], float(l)) for l in sorted(lines)]
    sign = 1 if kind == "spread" else -1
    for (p0, _), (p1, _) in zip(probs, probs[1:]):
        if sign * (p1 - p0) < -1e-12:
            raise AltLineError("MODEL_LADDER_NOT_MONOTONE")
    return [p for p, _ in probs]
