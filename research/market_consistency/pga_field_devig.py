"""Field-wide market sensitivity for explicit complete-field slot contracts.

For outrights, probabilities sum to 1. For top-k with fractional dead-heat
settlement, expected settled shares sum to k, not binary event probabilities.
No-vig transformations are assumptions, not observed truth. Never price a
partial field, a cut/withdrawal market, an unverified source or an unknown
settlement contract with this helper. Source authentication is external.
"""
import math
import re
import unittest


class Withheld(ValueError):
    pass


def implied(odds):
    if not isinstance(odds,str) or not re.fullmatch(r"[+-]?[0-9]{1,8}",odds):
        raise Withheld("noncanonical American odds")
    a=int(odds)
    if abs(a)<100: raise Withheld("bad odds magnitude")
    return (100/(100+a)) if a>0 else (-a/(100-a))


def field_devig(expected_ids, quotes, slots):
    ids=tuple(expected_ids)
    if (not ids or len(set(ids))!=len(ids) or set(ids)!=set(quotes)
            or type(slots) is not int or not 1<=slots<len(ids)):
        raise Withheld("incomplete field or unsupported slot count")
    p=[implied(quotes[i]) for i in ids]
    raw=math.fsum(p)
    # Standard no-vig methods are interpreted only for nonnegative overround.
    if raw < slots-1e-10:
        raise Withheld("field underround; inspect source and completeness")
    methods={}
    def add(name,values):
        if all(0<=x<=1 for x in values) and abs(math.fsum(values)-slots)<=1e-8:
            methods[name]=dict(zip(ids,values))
        else:
            methods[name]=None  # no clipping/renormalizing invalid additive mass
    add("proportional",[x*slots/raw for x in p])
    add("additive",[x-(raw-slots)/len(p) for x in p])
    lo,hi=1.,2.
    while math.fsum(x**hi for x in p)>slots:
        hi*=2
        if hi>1e6: raise Withheld("power solution unavailable")
    for _ in range(80):
        mid=(lo+hi)/2
        if math.fsum(x**mid for x in p)>slots: lo=mid
        else: hi=mid
    add("power",[x**((lo+hi)/2) for x in p])
    valid=[m for m in methods.values() if m is not None]
    width={i:max(m[i] for m in valid)-min(m[i] for m in valid) for i in ids}
    return {"field_size":len(ids),"slots":slots,"raw_mass":raw,
            "overround_per_slot":raw/slots-1,"methods":methods,
            "max_method_disagreement":max(width.values()),
            "mean_method_disagreement":math.fsum(width.values())/len(ids)}


class Tests(unittest.TestCase):
    def test_equal_field(self):
        r=field_devig(["a","b","c","d"],dict.fromkeys(["a","b","c","d"],"+250"),1)
        for m in r["methods"].values():
            self.assertTrue(all(abs(x-.25)<1e-10 for x in m.values()))
    def test_placement_mass(self):
        r=field_devig(["a","b","c","d"],dict.fromkeys(["a","b","c","d"],"-130"),2)
        for m in r["methods"].values(): self.assertAlmostEqual(sum(m.values()),2)
    def test_incomplete(self):
        with self.assertRaises(Withheld): field_devig(["a","b","c"],{"a":"+100","b":"+100"},1)
    def test_invalid_price(self):
        with self.assertRaises(Withheld): field_devig(["a","b"],{"a":"+110.5","b":"-110"},1)
    def test_impossible_slots(self):
        with self.assertRaises(Withheld): field_devig(["a","b"],{"a":"+100","b":"+100"},5)
    def test_underround(self):
        with self.assertRaises(Withheld): field_devig(["a","b"],{"a":"+200","b":"+200"},1)
    def test_additive_invalid_withheld(self):
        r=field_devig(["a","b","c"],{"a":"-1000","b":"-1000","c":"+10000"},1)
        self.assertIsNone(r["methods"]["additive"])
        self.assertIsNotNone(r["methods"]["power"])
    def test_unequal_methods(self):
        r=field_devig(["a","b","c"],{"a":"-110","b":"+180","c":"+300"},1)
        self.assertGreater(r["max_method_disagreement"],0)


if __name__=="__main__": unittest.main()
