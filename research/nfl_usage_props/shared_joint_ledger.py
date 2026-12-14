"""Optional shared-draw ledger: QB, receiving and TD allocations, no live clearance."""
from random import Random
import numpy as np
from .qb_workload_ledger import allocate as qb_allocate
from .shared_receiving_yards import allocate_receiving_yards
from .shared_td_allocation import allocate as td_allocate

def build(draws, fixture, inputs, seed):
    if not draws:
        raise ValueError("EMPTY_DRAWS")
    rng = Random(seed)
    for d in draws:
        if any(d["gross_pass"]["pass_tds"][i] > d["tds"][i]-d["opp_tds"][i] for i in (0,1)):
            raise ValueError("PASS_TDS_EXCEED_OFFENSIVE_BUDGET")
    columns = {}
    for i, team in enumerate((fixture["home"], fixture["away"])):
        cfg = inputs[team]
        pass_totals = {k: [d["gross_pass"][k][i] for d in draws]
                       for k in ("attempts", "completions", "pass_tds")}
        qb = qb_allocate(pass_totals, game_id=fixture["game_id"], team=team,
                         seed=rng.randrange(2**32), **cfg["qb"])
        for k, v in qb["starter"].items():
            columns[(team,qb["gsis_id"],k)] = v
        for j, d in enumerate(draws):
            if "reception_weights" in cfg:
                weights = cfg["reception_weights"]
                if None not in weights or any(not np.isfinite(w) or w < 0 for w in weights.values()) or sum(weights.values()) <= 0:
                    raise ValueError("RECEPTION_WEIGHTS_INVALID")
                labels = sorted((k for k in weights if k is not None)) + [None]
                catches = dict.fromkeys(labels,0)
                for p in rng.choices(labels,weights=[weights[k] for k in labels],k=pass_totals["completions"][j]):
                    catches[p] += 1
            else:
                catches = cfg["reception_counts"][j]
            yards = allocate_receiving_yards(d["gross_pass"]["yards"][i],
                    pass_totals["completions"][j], catches, cfg["yards_per_reception"])
            for pid in cfg["yards_per_reception"]:
                if pid is not None:
                    for stat, value in (("receiving_yards",yards.get(pid,0)),("receptions",catches.get(pid,0))):
                        columns.setdefault((team,pid,stat), []).append(value)
        columns[(team,None,"points")] = [sum(d["pts"][i]) for d in draws]
    for d in draws:
        a = td_allocate(d, team_weights=[inputs[t]["td_weights"] for t in (fixture["home"],fixture["away"])],
                        rng=rng, ordered_events=d.get("ordered_td_events"))
        for i, team in enumerate((fixture["home"],fixture["away"])):
            for pid in a["supported_player_ids"][i]:
                columns.setdefault((team,pid,"touchdowns"),[]).append(a["player_td_counts"][i].get(pid,0))
    return {k:np.asarray(v) for k,v in columns.items()}

def simulate_joint(ctx, fixture, inputs, n, seed, rule):
    """Opt-in actual D2 trace, requires caller-bound input assumptions."""
    from research.nfl_drive_sim import opportunity_trace
    if (ctx["home"],ctx["away"]) != (fixture["home"],fixture["away"]):
        raise ValueError("FIXTURE_MISMATCH")
    draws = opportunity_trace.simulate(ctx,n,seed,rule,gross_pass=True)
    return build(draws,fixture,inputs,seed)


def joint_price(columns, legs, decimal_quote=None):
    """Threshold-only, no pushes or void legs; evaluates aligned outcomes."""
    if not legs or len(set(legs)) != len(legs):
        raise ValueError("INVALID_LEGS")
    masks=[]
    for key, op, threshold in legs:
        v=columns[key]
        if op not in ("ge","le") or not np.isfinite(threshold):
            raise ValueError("INVALID_THRESHOLD")
        if v.ndim!=1 or not len(v) or not np.all(np.isfinite(v)):
            raise ValueError("INVALID_DRAWS")
        masks.append(v>=threshold if op=="ge" else v<=threshold)
    if len({m.shape for m in masks})!=1:
        raise ValueError("DRAW_ALIGNMENT")
    p=float(np.logical_and.reduce(masks).mean())
    result={"status":"PAPER_0U_UNVALIDATED_JOINT","probability":p,"fair_decimal":1/p if p else None}
    if decimal_quote is not None:
        if not np.isfinite(decimal_quote) or decimal_quote<4 or len(legs)<3:
            raise ValueError("BOOST_INELIGIBLE")
        boosted=1+1.5*(decimal_quote-1)
        result.update(boosted_decimal=boosted, boosted_ev=p*boosted-1)
    return result
