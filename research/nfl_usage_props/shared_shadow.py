"""Opt-in paper comparison for U1 props driven by one team's D2 opportunities.

The authenticated caller supplies a fixture's verified club IDs, roster and
as-of inputs. Current D2 outputs lack opportunity counts and are refused.
Means, not individual simulation draws, are conserved; this is not an SGP
distribution, an N2 comparison, a release decision or an enrollment path.
"""
from math import fsum, isfinite

from .opportunity_pool import FIELDS, PoolError, allocate
from .usage_props import NoData, market_of, mean_of, prob_over

REQ = {
    "rush_att": {"car": ("car",)},
    "rush_yds": {"car": ("ryd",)},
    "receptions": {"tgt": ("rec",)},
    "rec_yds": {"tgt": ("ycd",)},
    "rush_rec_yds": {"car": ("ryd",), "tgt": ("ycd",)},
}
STATUS = "PAPER_0U_UNVALIDATED_SHARED_OPPORTUNITY"


def d2_team_means(draws, *, side):
    """Average actual, count-bearing D2 outcomes; never infer from yardage."""
    if side not in ("home", "away") or not draws:
        raise PoolError("D2_OPPORTUNITY_INPUT_MISSING")
    i = 0 if side == "home" else 1
    vals = {k: [] for k in FIELDS}
    for draw in draws:
        data = draw.get("opportunities")
        if not isinstance(data, dict) or set(data) != set(FIELDS):
            raise PoolError("D2_OPPORTUNITY_INPUT_MISSING")
        for k, pair in data.items():
            if (not isinstance(pair, (tuple, list)) or len(pair) != 2 or
                    any(type(n) is not int or n < 0 for n in pair)):
                raise PoolError("D2_OPPORTUNITY_INVALID")
            vals[k].append(pair[i])
        if any(t > a for t, a in zip(data["tgt"], data["att"])):
            raise PoolError("TARGETS_EXCEED_ATTEMPTS")
    return {k: fsum(col) / len(col) for k, col in vals.items()}


def compare(draws, *, side, team, target, history, u1, roster_roles, inactive_ids,
            offers, decay, params=None):
    """Price only supported means, using frozen U1 marginal shapes and no prices.

    offers are verified {player_gsis_id, market, line} rows from this same
    fixture/club. The frozen comparator is returned for the same exact line.
    """
    totals = d2_team_means(draws, side=side)
    prior = [r for r in history if 1 <= int(r["week"]) <= 22]
    pool = allocate(prior, team=team, target=target, roster_roles=roster_roles,
                    inactive_ids=inactive_ids, totals=totals, decay=decay)
    out = []
    params = u1.p if params is None else params
    for row in offers:
        pid, mk, line = (row.get("player_gsis_id"), market_of(row.get("market", "")), row.get("line"))
        entry = {"player_gsis_id": pid, "market": mk, "line": line, "stake_u": 0}
        state = None
        if mk not in REQ:
            state = "NO_SHARED_MODEL"
        elif pid not in roster_roles:
            state = "ROSTER_ID_UNVERIFIED"
        elif roster_roles[pid] == "QB":
            state = "QB_HOLD"
        elif pid not in pool["supported_fields"]:
            state = "OFFICIALLY_INACTIVE"
        elif not REQ[mk].keys() <= set(pool["supported_fields"][pid]):
            state = "NO_OPPORTUNITY_SUPPORT"
        elif type(line) not in (int, float) or not isfinite(line):
            state = "BAD_LINE"
        elif (base := u1.project(pid, team)) is None:
            state = "NO_U1_BASELINE"
        else:
            m = base[0]
            adjusted = dict(m)
            for axis, dependent in REQ[mk].items():
                if not isfinite(m[axis]) or m[axis] <= 0:
                    state = "NO_U1_EFFICIENCY_SUPPORT"
                    break
                for stat in dependent:
                    adjusted[stat] = m[stat] / m[axis] * pool["players"][pid][axis]
            if state is None:
                try:
                    for prefix, v in (("frozen", m), ("shared", adjusted)):
                        p_over, p_push = prob_over(mk, v, line, params)
                        entry.update({prefix+"_mean": mean_of(mk, v), prefix+"_p_over": p_over,
                                      prefix+"_p_push": p_push, prefix+"_p_under": 1-p_over-p_push})
                except NoData:
                    entry = {k: entry[k] for k in ("player_gsis_id", "market", "line", "stake_u")}
                    state = "NO_U1_MARGINAL_SUPPORT"
        entry["status"] = state or STATUS
        out.append(entry)
    return {"status": STATUS, "team_totals": totals, "residual": pool["residual"],
            "prior_team_games": pool["team_games"], "rows": out, "enrolled": 0}
