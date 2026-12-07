"""Synthetic exact-source MLB total-bases support and solver probe."""
import argparse,hashlib,json,sys
from pathlib import Path
from v5_cross_market_audit import load
from mlb_batter_joint_candidate import joint_counts,over,Withheld


def replay(repo):
    path=repo/"models/mlb/sportsedge_mlb_model.py"
    m=load(path,"audit_mlb")
    pa=4.1
    rates=(.15,.05,.005,.03)
    base=pa*sum((i+1)*x for i,x in enumerate(rates))
    def f(mean,line):return m.tb_over(pa,*(x*mean/base for x in rates),line)
    upper=6*base
    # Same upper bound used by standalone prop mean inversion.
    upper_p=f(upper,4.5)
    root=m.solve_mean(lambda mean:f(mean,5.5),.8,.001,upper)
    mass=sum(rates)*root/base
    rejected=False
    try:joint_counts({4:.9,5:.1},(1-mass,*(x*root/base for x in rates)))
    except Withheld:rejected=True
    d=joint_counts({4:.9,5:.1},(1-sum(rates),*rates))
    return {"source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"synthetic_only":True,
            "upper_bound_probability":upper_p,"root_target":.8,"root_mean":root,
            "root_probability":f(root,5.5),"root_hit_mass":mass,
            "candidate_rejected_invalid_root":rejected,
            "candidate_valid_support_mass":sum(d.values()),
            "candidate_hits_over_half":over(d,"HITS",.5)[0],
            "candidate_tb_over_half":over(d,"TB",.5)[0]}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,required=True)
    a=ap.parse_args();r=replay(a.repo.resolve())
    print(json.dumps(r,indent=2))
    sys.exit(0 if 0<=r["upper_bound_probability"]<=1 and r["root_hit_mass"]<=1 else 1)
