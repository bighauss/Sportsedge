"""Research-only, synthetic cross-market probes. Never changes model source.

Execute from any directory with --repo pointing at a checkout containing
engine/sportsedge_v5.py and the standalone CFB/CBB/MLB model files.
A reproduced defect is FAIL, not an acceptance pass. No real odds are used.
"""
import argparse
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import sys


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_v5(v5, rows):
    # v5 writes picks.csv relative to cwd; isolate ALL writes in tempdir.
    cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            fields = sorted(set().union(*(r.keys() for r in rows)))
            with open("synthetic.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            with contextlib.redirect_stdout(io.StringIO()):
                return v5.run("synthetic.csv")
        finally:
            os.chdir(cwd)


def audit(repo):
    paths = {
        "v5": repo / "engine/sportsedge_v5.py",
        **{s: repo / f"models/{s}/sportsedge_{s}_model.py" for s in ("cfb", "cbb", "mlb")},
    }
    modules = {s: load(p, f"audit_{s}") for s,p in paths.items()}
    findings = []
    def add(name, passed, observed, expected):
        findings.append({"probe": name, "pass": bool(passed),
                         "observed": observed, "expected": expected})
    v5 = modules["v5"]
    # Positive controls: the portable game simulations themselves reconcile
    # regulation period sums and support in these representative fixtures.
    for sport,h,a in (("NFL",24,21),("CFB",31,24),("CBB",73,72),("MLB",4.5,4)):
        sim=v5.simulate(sport,h,a,123,40000)
        hs,aw=sim["h"],sim["a"]
        rh,ra=sim["H"].sum(1),sim["A"].sum(1)
        off=int(((~sim["ot"]) & ((hs!=rh)|(aw!=ra))).sum())
        neg=int((sim["H"]<0).sum()+(sim["A"]<0).sum()+(hs<0).sum()+(aw<0).sum())
        add(f"v5_{sport}_score_support_control", off==0 and neg==0,
            {"draws":40000,"non_ot_period_mismatches":off,"negative_scores":neg},
            "zero negative scores or non-OT period reconciliation errors")
    base = dict(sport="NFL", home="H", away="A", home_proj=24, away_proj=21)
    def sgp(legs, ident="X"):
        rows = [dict(base, sgp=ident, **r) for r in legs]
        rows.append(dict(base, market="SGP", sgp=ident, price_a=200))
        return [r for r in run_v5(v5, rows) if r["pick"].startswith("SGP:")]
    prop = dict(market="REC_YDS", player="P", team="H", proj=50,
                line=49.5, price_a=-110, price_b=-110)
    impossible = sgp([dict(prop, side="A"), dict(prop, side="B")])
    probs = [r["model_p"] for r in impossible]
    add("v5_sgp_mutually_exclusive_same_stat", not any(p > 1e-12 for p in probs),
        probs, "no price or zero joint probability")
    valid_legs = [dict(market="TOTAL", line=30.5, price_a=-110, side="A"),
                  dict(market="HOME_TT", line=10.5, price_a=-110, side="A")]
    valid = sgp(valid_legs, "Y")
    add("v5_sgp_positive_control", len(valid)==1, len(valid),
        "one priced valid two-leg parlay")
    partial = sgp(valid_legs+[dict(market="NONEXISTENT", line=1.5,
                                  price_a=-110, side="A")], "Y")
    add("v5_sgp_missing_leg", not partial,
        [{"pick":r["pick"],"p":r["model_p"]} for r in partial],
        "no parlay price when any requested leg cannot be priced")
    td = dict(player="P", team="H", proj=.4, price_a=200, price_b=-200)
    impossible_td = sgp([dict(td, market="ATD", side="B"),
                         dict(td, market="TD2", side="A")])
    td_joint = [r["model_p"] for r in impossible_td]
    add("v5_sgp_no_td_and_two_td", not any(p > 1e-12 for p in td_joint),
        td_joint, "no price or zero joint probability")
    invalid_side = sgp([dict(valid_legs[0], side="INVALID"), valid_legs[1]])
    add("v5_sgp_malformed_side", not invalid_side,
        [r["model_p"] for r in invalid_side], "no price for unknown selection side")
    shares = [dict(base, market="FTD", player=p, team="H", proj=.8, price_a=200)
              for p in ("P1", "P2")]
    ftd = run_v5(v5, shares)
    # The total first TD share for the home team cannot exceed its team event.
    sim = v5.simulate("NFL", 24, 21, v5.seed_of("NFL|H|A"), v5.N_SIM)
    cap = v5.td_probs(sim, "FTD", 1.0, True)[0]
    summed = sum(r["model_p"] for r in ftd)
    add("v5_td_allocations_exceed_team_budget", not ftd or summed <= cap+1e-9,
        {"sum_listed_home_ftd_probabilities":summed, "home_ftd_cap":cap},
        "reject oversubscribed team TD shares; listed home FTD sum <= home FTD mass")
    for price in (50, 110.5):
        try:
            out = run_v5(v5, [dict(base, market="TOTAL", line=40.5,
                                    price_a=price, price_b=-110)])
            bad = [r for r in out if r["pick"].startswith("Over")]
        except ValueError:
            bad = []
        add(f"v5_invalid_american_price_{price}", not bad,
            [{"price_display":r["price"], "ev":r["ev"]} for r in bad],
            "reject noncanonical American odds instead of generating a quote")
    # Two different events between identical teams must not share projections.
    ball = dict(sport="MLB",home="H",away="A",market="TOTAL",
                line=8.5,price_a=-110,price_b=-110)
    games = [dict(ball,event_id="game1",home_proj=8,away_proj=8),
             dict(ball,event_id="game2",home_proj=2,away_proj=2)]
    def overs(rows):
        return [r["model_p"] for r in run_v5(v5,rows) if r["pick"].startswith("Over")]
    isolated = overs(games[:1])+overs(games[1:])
    combined = overs(games)
    add("v5_mlb_doubleheader_event_identity", sorted(isolated)==sorted(combined),
        {"isolated_probabilities":isolated,"combined_probabilities":combined},
        "same projections per event when priced alone or together")
    # Explicitly incomplete synthetic tournament (only two golfers quoted).
    golf = [dict(sport="PGA",home="Tournament",away="",player=p,
                 market=mk,proj=0,price_a=200)
            for p in ("P1","P2") for mk in ("WIN","TOP5","TOP10","TOP20","MAKE_CUT")]
    out = run_v5(v5,golf)
    add("v5_pga_incomplete_field", not out,
        {r["pick"]:r["model_p"] for r in out},
        "no prices absent an independently established full field and format")
    # Portable engine is distinct from standalone models; audit each separately.
    for sport in ("cfb","cbb"):
        m=modules[sport]
        lhs=m.SD_MARGIN**2+m.SD_TOTAL**2
        rhs=4*m.SD_TT**2
        add(f"{sport}_standalone_variance_identity_unit_tempo",
            abs(rhs-lhs)<1e-9,{"lhs":lhs,"rhs":rhs,"ratio":rhs/lhs},
            "Var(T)+Var(M)=2*(Var(H)+Var(A))")
    m=modules["mlb"]
    a,h=m.joint(4,4.5)
    ml=m.p_ml(a,h,"home")
    rl,push=m.p_side_margin(a,h,"home",-.5)
    add("mlb_standalone_full_game_ml_vs_minus_half", abs(ml-rl)<1e-9,
        {"ml":ml,"minus_half":rl,"gap":ml-rl,"push":push},
        "for matching full-game settlement, ML and -0.5 run line are identical")
    p0=m.total_dist(a,h)[0]
    add("mlb_standalone_full_game_zero_zero", p0<1e-12,p0,
        "zero probability of 0-0 final in completed no-tie game")
    return {"source_sha256":{s:hashlib.sha256(p.read_bytes()).hexdigest() for s,p in paths.items()},
            "synthetic_only":True,"findings":findings,
            "passed":sum(r["pass"] for r in findings),"failed":sum(not r["pass"] for r in findings)}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,required=True)
    args=ap.parse_args()
    result=audit(args.repo.resolve())
    print(json.dumps(result,indent=2))
    sys.exit(1 if result["failed"] else 0)
