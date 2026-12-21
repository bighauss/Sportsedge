"""CBB-H1 challenger (TEST_PLAN.md): out-of-sample (prequential) home-court advantage. PAPER / 0u.

HCA at a freeze day F = mean of residuals r_g of prior non-neutral finals (day(g) < F), each taken
against venue-blind ratings fit only on finals with day < s, where s is the latest snapshot-grid
date <= day(g). So no residual uses its own game, a same-day game or a later game.
The rating fit and neutral-margin functions are passed in, so the rule is independent of the replica.
"""
from datetime import date, timedelta
from statistics import mean

GRID_ANCHOR = date(2025, 11, 24)
STEP_DAYS = 4
MIN_HCA_GAMES = 50          # the frozen model's own min_hca_games
MIN_TEAM_GAMES = 3


def snapshot_day(day, anchor=GRID_ANCHOR, step=STEP_DAYS):
    """Latest grid date anchor + step*k (k any integer) that is <= day."""
    d = date.fromisoformat(day) if isinstance(day, str) else day
    return anchor + timedelta(days=step * ((d - anchor).days // step))


def oos_residuals(games, fit, neutral_margin, anchor=GRID_ANCHOR, step=STEP_DAYS,
                  min_team_games=MIN_TEAM_GAMES, cache=None):
    """One residual per eligible non-neutral final. games: dicts with day (ISO), h, a, hp, ap,
    poss, neutral. fit(train) -> model; neutral_margin(model, g, poss) -> float or None.
    Returns [{"id", "day", "snapshot", "r"}] sorted by day."""
    cache = {} if cache is None else cache
    groups = {}
    for g in games:
        if g["neutral"] is not False:
            continue
        groups.setdefault(snapshot_day(g["day"], anchor, step), []).append(g)
    out = []
    for s in sorted(groups):
        si = s.isoformat()
        train = [x for x in games if x["day"] < si]
        if not train:
            continue
        n = {}
        for x in train:
            n[x["h"]] = n.get(x["h"], 0) + 1
            n[x["a"]] = n.get(x["a"], 0) + 1
        if si not in cache:
            cache[si] = fit(train)
        m = cache[si]
        for g in groups[s]:
            assert g["day"] >= si, "leakage: game before its own snapshot"
            if min(n.get(g["h"], 0), n.get(g["a"], 0)) < min_team_games:
                continue
            nm = neutral_margin(m, g, g["poss"])
            if nm is None:
                continue
            out.append({"id": g["id"], "day": g["day"], "snapshot": si, "r": (g["hp"] - g["ap"]) - nm})
    return sorted(out, key=lambda r: (r["day"], str(r["id"])))


def hca_h1(residuals, freeze_day, min_n=MIN_HCA_GAMES):
    """Mean OOS residual over finals strictly before freeze_day; None (NO_MODEL:HCA_OOS_THIN) if thin."""
    f = freeze_day.isoformat() if isinstance(freeze_day, date) else freeze_day[:10]
    v = [r["r"] for r in residuals if r["day"] < f]
    return mean(v) if len(v) >= min_n else None
