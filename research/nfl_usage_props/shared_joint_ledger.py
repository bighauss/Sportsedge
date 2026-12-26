"""Optional shared-draw ledger: QB, receiving and TD allocations, no live clearance."""
from random import Random
from numbers import Integral
from research.nfl_drive_sim.drive_sim import game_seed
import numpy as np
from .qb_workload_ledger import allocate as qb_allocate
from .shared_receiving_yards import allocate_receiving_yards
from .opportunity_pool import GSIS, ROLES

def build(draws, fixture, inputs, seed):
    if not draws:
        raise ValueError("EMPTY_DRAWS")
    # Keep starter, receiving and scoring draws independent of D2's random
    # stream. Changing one team's allocation must not redraw the other team.
    def stream(team, purpose):
        return game_seed((fixture["game_id"], team, purpose), seed)

    for d in draws:
        if (len(d["pts"]) != 2 or len(d["tds"]) != 2 or len(d["opp_tds"]) != 2
                or any(len(points) != 5 for points in d["pts"])
                or any(not isinstance(v, Integral) or isinstance(v, bool) or v < 0
                       for field in (*d["pts"], d["tds"], d["opp_tds"]) for v in field)
                or any(d["opp_tds"][i] > d["tds"][i] or 6 * int(d["tds"][i]) > sum(d["pts"][i])
                       for i in (0,1))):
            raise ValueError("JOINT_SCORE_INVALID")
        if any(d["gross_pass"]["pass_tds"][i] > d["tds"][i]-d["opp_tds"][i] for i in (0,1)):
            raise ValueError("PASS_TDS_EXCEED_OFFENSIVE_BUDGET")
    if set(inputs) != {fixture["home"], fixture["away"]} or fixture["home"] == fixture["away"]:
        raise ValueError("FIXTURE_INPUT_MISMATCH")
    roster_ids=[]
    for team in (fixture["home"],fixture["away"]):
        roles=inputs[team]["qb"]["roster_roles"]
        if (not isinstance(roles,dict) or not roles or
                any(not isinstance(pid,str) or not GSIS.fullmatch(pid) or role not in ROLES
                    for pid,role in roles.items())):
            raise ValueError("JOINT_ROSTER_IDENTITY_INVALID")
        roster_ids.append(set(roles))
    if roster_ids[0] & roster_ids[1]:
        raise ValueError("JOINT_PLAYER_ON_BOTH_TEAMS")
    columns = {}
    for period in ("FG","1H","2H","Q1","Q2","Q3","Q4"):
        from research.nfl_drive_sim.drive_sim import period_points
        home = np.asarray([period_points(d,0,period) for d in draws])
        away = np.asarray([period_points(d,1,period) for d in draws])
        columns[(fixture["home"],None,"points_"+period)] = home
        columns[(fixture["away"],None,"points_"+period)] = away
        columns[("game",None,"total_"+period)] = home+away
        columns[("game",None,"home_margin_"+period)] = home-away
    receiving_counts = {}
    for i, team in enumerate((fixture["home"], fixture["away"])):
        cfg = inputs[team]
        rng = Random(stream(team, "receptions"))
        if ("reception_weights" in cfg) == ("reception_counts" in cfg) or (
                "reception_counts" in cfg and len(cfg["reception_counts"]) != len(draws)):
            raise ValueError("JOINT_RECEIVER_ALIGNMENT")
        roles = cfg["qb"]["roster_roles"]
        inactive = set(cfg["qb"]["inactive_ids"])
        names = set(cfg["yards_per_reception"]) | set(cfg["td_weights"])
        if "reception_weights" in cfg:
            names |= set(cfg["reception_weights"])
        else:
            for catches in cfg["reception_counts"]:
                names |= set(catches)
        if any(p not in roles or p in inactive for p in names-{None}):
            raise ValueError("JOINT_PLAYER_UNBOUND_OR_INACTIVE")
        pass_totals = {k: [d["gross_pass"][k][i] for d in draws]
                       for k in ("attempts", "completions", "pass_tds")}
        qb = qb_allocate(pass_totals, game_id=fixture["game_id"], team=team,
                         seed=stream(team,"quarterback"), **cfg["qb"])
        for k, v in qb["starter"].items():
            columns[(team,qb["gsis_id"],k)] = v
            columns[(team,None,"unassigned_qb_"+k)] = qb["unpriced_residual"][k]
            columns[(team,None,"team_"+k)] = pass_totals[k]
        columns[(team,None,"team_receiving_yards")] = [d["gross_pass"]["yards"][i] for d in draws]
        columns[(team,None,"team_offensive_tds")] = [d["tds"][i]-d["opp_tds"][i] for d in draws]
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
            receiving_counts[i,j] = catches
            yards = allocate_receiving_yards(d["gross_pass"]["yards"][i],
                    pass_totals["completions"][j], catches, cfg["yards_per_reception"])
            # Keep residual columns separate from named players and reconcile
            # gross receiving totals; they document coverage, not player prices.
            columns.setdefault((team,None,"unassigned_receptions"),[]).append(catches.get(None,0))
            columns.setdefault((team,None,"unassigned_receiving_yards"),[]).append(yards.get(None,0))
            for pid in cfg["yards_per_reception"]:
                if pid is not None:
                    for stat, value in (("receiving_yards",yards.get(pid,0)),("receptions",catches.get(pid,0))):
                        columns.setdefault((team,pid,stat), []).append(value)
        columns[(team,None,"points")] = [sum(d["pts"][i]) for d in draws]
    scoring = {team: Random(stream(team, "scoring")) for team in inputs}
    for j,d in enumerate(draws):
        # Assign receiving TDs to distinct completed passes; residual remains explicit.
        for i,team in enumerate((fixture["home"],fixture["away"])):
            rng=scoring[team]
            cfg=inputs[team]
            catches=receiving_counts[i,j]
            tickets=[p for p in sorted(catches,key=lambda p:(p is None,str(p))) for _ in range(catches[p])]
            pass_tds=d["gross_pass"]["pass_tds"][i]
            scored=rng.sample(tickets,pass_tds)
            rushing=d["tds"][i]-d["opp_tds"][i]-pass_tds
            weights=cfg["td_weights"]
            if None not in weights or any(not np.isfinite(w) or w<0 for w in weights.values()) or sum(weights.values())<=0:
                raise ValueError("TD_WEIGHTS_INVALID")
            # Non-pass offensive TD attribution is not classified as rushing
            # until official play types and carries are reconciled.
            labels=sorted((p for p in weights if p is not None))+[None]
            other=rng.choices(labels,weights=[weights[p] for p in labels],k=rushing)
            columns.setdefault((team,None,"unassigned_touchdowns"),[]).append(scored.count(None)+other.count(None))
            columns.setdefault((team,None,"unassigned_receiving_tds"),[]).append(scored.count(None))
            for pid in (set(cfg["yards_per_reception"])|set(weights))-{None}:
                rec_td=scored.count(pid)
                columns.setdefault((team,pid,"receiving_tds"),[]).append(rec_td)
                columns.setdefault((team,pid,"touchdowns"),[]).append(rec_td+other.count(pid))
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
        if isinstance(key, tuple) and len(key)==3 and str(key[2]).startswith("unassigned_"):
            raise ValueError("UNPRICED_RESIDUAL")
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
        if (not np.isfinite(decimal_quote) or decimal_quote<4 or len(legs)<3
                or len({key for key,_,_ in legs}) != len(legs)):
            raise ValueError("BOOST_INELIGIBLE")
        boosted=1+1.5*(decimal_quote-1)
        result.update(boosted_decimal=boosted, boosted_ev=p*boosted-1)
    return result
