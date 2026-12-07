"""Paired no-vig sensitivity adapter for the existing #664 bootstrap.

Requires canonical preflight rows; does not authenticate source clocks or
construct outcomes. Produces per-family paired loss differences and raw
event blocks for the existing whole-block bootstrap. No fitting, no selection
or profitability claims, no mixing distinct sports or settlement families.
"""
import math
import unittest
from collections import defaultdict
from dataclasses import replace
from paired_market_preflight import Row,MarketKey,preflight,_price

METHODS=("proportional","additive","power")


def _implied(price):
    a=_price(price)
    return 100/(100+a) if a>0 else -a/(100-a)


def devig(a,b):
    p,q=_implied(a),_implied(b)
    if p+q<1-1e-10:
        raise ValueError("underround; inspect original quote")
    lo,hi=1.,2.
    while p**hi+q**hi>1: hi*=2
    for _ in range(70):
        mid=(lo+hi)/2
        if p**mid+q**mid>1: lo=mid
        else: hi=mid
    return {"proportional":p/(p+q),"additive":(1+p-q)/2,"power":p**((lo+hi)/2)}


def sensitivity(rows,expected,*,holdout_start,evaluation_cutoff):
    gate=preflight(rows,expected,holdout_start=holdout_start,evaluation_cutoff=evaluation_cutoff)
    out={}
    for r in gate["canonical_scoring_rows"]:
        f=(r.key.sport,r.key.market,r.key.period,r.key.settlement)
        z=out.setdefault(f,{"markets":0,"decided":0,"push":0,"void":0,
                            "undervig_or_invalid":0,"max_method_gap":0.,
                            "brier_differences_by_event":{m:defaultdict(list) for m in METHODS},
                            "logloss_differences_by_event":{m:defaultdict(list) for m in METHODS}})
        z["markets"]+=1
        if r.outcome in ("P","V"):
            z["push" if r.outcome=="P" else "void"]+=1;continue
        z["decided"]+=1
        # Conditioning model on decision needs positive non-push probability;
        # if the model assigned all mass to pushes, no valid conditional score.
        if r.push>=1:
            z["undervig_or_invalid"]+=1; continue
        try: q=devig(r.price,r.opp_price)
        except ValueError:
            z["undervig_or_invalid"]+=1;continue
        p=r.win/(1-r.push); o=int(r.outcome=="W")
        if not 0<=p<=1:
            z["undervig_or_invalid"]+=1;continue
        z["max_method_gap"]=max(z["max_method_gap"],max(q.values())-min(q.values()))
        def ll(x):
            return -math.log(max(1e-15,x if o else 1-x))
        for m,v in q.items():
            z["brier_differences_by_event"][m][r.key.event].append((p-o)**2-(v-o)**2)
            z["logloss_differences_by_event"][m][r.key.event].append(ll(p)-ll(v))
    for z in out.values():
        def avg(blocks):
            v=[x for b in blocks.values() for x in b]
            return math.fsum(v)/len(v) if v else None
        for kind in ("brier","logloss"):
            b=z[kind+"_differences_by_event"]
            z[kind+"_mean_difference"]={m:avg(v) for m,v in b.items()}
        z["paired_rows"]=z["decided"]-z["undervig_or_invalid"]
        z["state"]="WITHHELD_INCOMPLETE_COMPARISON" if z["undervig_or_invalid"] else "DESCRIPTIVE_ONLY"
    return out


class Tests(unittest.TestCase):
    def setUp(self):
        self.k=MarketKey("NFL","E","SPREAD","FINAL","GAME","-3.5","TWO_WAY_WLPV")
        self.a=Row(self.k,"A","-150","+130",.6,0,"W",
            "2026-11-30T00:00:00Z","2026-12-01T09:00:00Z","2026-12-01T10:00:00Z",
            "2026-12-01T12:00:00Z","2026-12-01T15:00:00Z","a"*64,"b"*64,"c"*64)
        self.b=replace(self.a,side="B",price="+130",opp_price="-150",win=.4,outcome="L")
    def call(self,r=None,k=None):
        return sensitivity([self.a,self.b] if r is None else r,[self.k] if k is None else k,
                           holdout_start="2026-12-01T00:00:00Z",evaluation_cutoff="2026-12-02T00:00:00Z")
    def test_mirrors(self):
        a=devig("-150","+130");b=devig("+130","-150")
        for m in METHODS: self.assertAlmostEqual(a[m]+b[m],1)
    def test_equal(self):
        self.assertTrue(all(abs(x-.5)<1e-10 for x in devig("-110","-110").values()))
    def test_single_market_one_row(self):
        z=next(iter(self.call().values()))
        self.assertEqual(z["paired_rows"],1)
        self.assertEqual(len(z["brier_differences_by_event"]["power"]["E"]),1)
    def test_all_sport_families_distinct(self):
        keys=[replace(self.k,sport=s) for s in ("NFL","CFB","CBB","MLB","PGA")]
        rows=[replace(r,key=k) for k in keys for r in (self.a,self.b)]
        self.assertEqual(len(self.call(rows,keys)),5)
    def test_push_not_scored(self):
        a=replace(self.a,win=.5,push=.2,outcome="P")
        b=replace(self.b,win=.3,push=.2,outcome="P")
        z=next(iter(self.call([a,b]).values()))
        self.assertEqual(z["push"],1);self.assertEqual(z["paired_rows"],0)
    def test_underround_kept_in_denominator(self):
        a=replace(self.a,price="+200",opp_price="+200")
        b=replace(self.b,price="+200",opp_price="+200")
        z=next(iter(self.call([a,b]).values()))
        self.assertEqual(z["state"],"WITHHELD_INCOMPLETE_COMPARISON")
        self.assertEqual(z["undervig_or_invalid"],1)
    def test_model_equal_market(self):
        p=devig("-150","+130")["proportional"]
        z=next(iter(self.call([replace(self.a,win=p),replace(self.b,win=1-p)]).values()))
        self.assertAlmostEqual(z["brier_mean_difference"]["proportional"],0)


if __name__=="__main__": unittest.main()
