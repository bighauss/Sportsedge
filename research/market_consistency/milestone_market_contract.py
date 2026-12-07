"""One-sided count milestone price/probability integrity (research only).

A one-sided quote supplies break-even, NOT fair/no-vig probability.
Only same-threshold BOTH/EITHER and single integer-count events are covered.
No source authentication, DNP rules or player identity inference is performed.
"""
from dataclasses import dataclass
import math
import unittest
from paired_market_preflight import _price


@dataclass(frozen=True)
class Key:
    event: str
    period: str
    stat: str
    players: tuple
    mode: str
    threshold: int
    settlement: str = "MATCHED_COUNT_MILESTONE"

    def canonical(self):
        if (not all(isinstance(x,str) and x.strip() for x in (self.event,self.period,self.stat,*self.players))
                or self.settlement!="MATCHED_COUNT_MILESTONE" or self.mode not in ("SINGLE","BOTH","EITHER")
                or len(self.players)!=(1 if self.mode=="SINGLE" else 2)
                or len(set(self.players))!=len(self.players)
                or type(self.threshold) is not int or self.threshold<1):
            raise ValueError("invalid milestone identity")
        return (self.event,self.period,self.stat,tuple(sorted(self.players)),self.mode,self.threshold,self.settlement)


@dataclass(frozen=True)
class Quote:
    key: Key
    model_probability: float
    price: str


def audit(quotes,expected_keys,*,probability_tolerance=1e-8):
    if not (0<=probability_tolerance<=1e-3): raise ValueError("invalid tolerance")
    expected=[k.canonical() for k in expected_keys]
    if not expected or len(expected)!=len(set(expected)): raise ValueError("duplicate/empty manifest")
    p={};break_even={}
    for r in quotes:
        k=r.key.canonical()
        if k in p: raise ValueError("duplicate economic milestone")
        if (isinstance(r.model_probability,bool) or not isinstance(r.model_probability,(int,float))
                or not math.isfinite(r.model_probability) or not 0<=r.model_probability<=1):
            raise ValueError("invalid model probability")
        a=_price(r.price)
        p[k]=r.model_probability
        break_even[k]=100/(100+a) if a>0 else -a/(100-a)
    if set(p)!=set(expected): raise ValueError("missing or unexpected offered milestone")
    tests=missing=0;errors=[]
    def le(a,b,desc):
        nonlocal tests
        tests+=1
        if a>b+probability_tolerance: errors.append(desc)
    ladders={}
    for k,v in p.items():
        e,period,s,ps,mode,t,sett=k
        ladders.setdefault((e,period,s,ps,mode,sett),[]).append((t,v))
        if mode!="SINGLE":
            marg=[p.get((e,period,s,(i,),"SINGLE",t,sett)) for i in ps]
            if None in marg: missing+=1;continue
            a,b=marg
            if mode=="BOTH":
                le(v,min(a,b),(k,"BOTH_UPPER"))
                le(max(0,a+b-1),v,(k,"BOTH_LOWER"))
            else:
                le(max(a,b),v,(k,"EITHER_LOWER"))
                le(v,min(1,a+b),(k,"EITHER_UPPER"))
                other=p.get((e,period,s,ps,"BOTH",t,sett))
                if other is not None:
                    le(abs(v+other-a-b),0,(k,"INCLUSION_EXCLUSION"))
    for key,ladder in ladders.items():
        z=sorted(ladder)
        for (_,a),(_,b) in zip(z,z[1:]): le(b,a,(key,"LADDER_MONOTONICITY"))
    return {"pass_tested_constraints":not errors,"checks":tests,
            "paired_markets_missing_marginals":missing,"failures":errors,
            "one_sided_break_even":break_even,"fair_market_probability":None,
            "scope":"model consistency only; no-vig unavailable from one quote"}


class Tests(unittest.TestCase):
    def setUp(self):
        def k(ps,mode,t=5):return Key("G","FINAL","POINTS",ps,mode,t)
        self.a=k(("A",),"SINGLE"); self.b=k(("B",),"SINGLE")
        self.both=k(("A","B"),"BOTH"); self.either=k(("B","A"),"EITHER")
        self.q=[Quote(self.a,.5,"+100"),Quote(self.b,.6,"-120"),Quote(self.both,.3,"+150"),Quote(self.either,.8,"-300")]
    def call(self,qs=None,keys=None):
        return audit(self.q if qs is None else qs,[x.key for x in self.q] if keys is None else keys)
    def test_consistent(self):
        r=self.call();self.assertTrue(r["pass_tested_constraints"]);self.assertEqual(r["checks"],5)
        self.assertIsNone(r["fair_market_probability"])
    def test_both_upper(self):
        q=self.q[:2]+[Quote(self.both,.7,"+150"),self.q[-1]]
        self.assertFalse(self.call(q)["pass_tested_constraints"])
    def test_inclusion(self):
        self.assertFalse(self.call(self.q[:-1]+[Quote(self.either,.7,"-300")])["pass_tested_constraints"])
    def test_reversed_pairs_duplicate(self):
        k=Key("G","FINAL","POINTS",("B","A"),"BOTH",5)
        with self.assertRaises(ValueError):self.call(self.q+[Quote(k,.3,"+100")])
    def test_missing_manifest(self):
        with self.assertRaises(ValueError):self.call(self.q[:-1])
    def test_missing_marginal_descriptive(self):
        r=self.call(self.q[2:],[self.both,self.either]);self.assertEqual(r["paired_markets_missing_marginals"],2)
    def test_ladder(self):
        k=Key("G","FINAL","POINTS",("A",),"SINGLE",10)
        r=self.call(self.q+[Quote(k,.7,"+300")],[x.key for x in self.q]+[k])
        self.assertFalse(r["pass_tested_constraints"])
    def test_bad_odds(self):
        with self.assertRaises(ValueError):self.call([Quote(self.a,.5,"+50")]+self.q[1:])


def replay_original_card(path):
    """Read-only original card control; names and offered-row manifest are
    taken from the file, not independently verified. No row-level output."""
    import csv
    q=[]
    with open(path,newline="") as f:
        for x in csv.DictReader(f):
            if not x["player"]: continue
            m,p=x["market"],x["player"]
            if m.startswith("Both Player "):
                mode,stat,players="BOTH",m.removeprefix("Both Player "),tuple(p.split(" & "))
            elif m.startswith("Either Player "):
                mode,stat,players="EITHER",m.removeprefix("Either Player "),tuple(p.split(" or "))
            else:
                mode,stat,players="SINGLE",m,(p,)
            if not x["line"].endswith("+"): raise ValueError("nonmilestone row")
            q.append(Quote(Key(x["game"],"FINAL",stat,players,mode,int(x["line"][:-1])),
                           float(x["model_p"]),x["dk_price"]))
    r=audit(q,[x.key for x in q],probability_tolerance=.0002)
    return {"rows":len(q),**{k:v for k,v in r.items() if k!="one_sided_break_even"},
            "manifest_independently_verified":False}


if __name__=="__main__":
    import sys
    if len(sys.argv)==3 and sys.argv[1]=="--priced":
        import json
        print(json.dumps(replay_original_card(sys.argv[2]),indent=2))
    else:
        unittest.main()
