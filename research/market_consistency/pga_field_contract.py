"""Research-only tournament placement contract, not a prediction model.

Authoritative complete field IDs and per-draw completion states must come
from an independently verified pre-event source and joint simulation.
This helper cannot authenticate those inputs. Explicit dead-heat settlement
is required for tied placement markets; no implicit sportsbook rule.
"""
from dataclasses import dataclass
import math
import unittest
import numpy as np


class Withheld(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    event_id: str
    player_ids: tuple
    expected_size: int
    complete: bool


def placement(field, simulation_event_id, simulated_ids, scores, finish_state, top, *, settlement,
              min_draws=50000):
    """Returns per-player raw top-k event and fractional stake share by draw.

    Smaller scores rank better. Ties crossing the cutoff can have positive
    event probability for multiple golfers; fractional shares conserve top-k
    slots. This is NOT a win probability suitable for binary EV calculation.
    No unknown, withdrawn or disqualified completion state is accepted.
    An outright winner market needs an explicit playoff model, not this function.
    """
    ids = tuple(simulated_ids)
    if (not field.event_id or simulation_event_id != field.event_id or field.complete is not True
            or type(field.expected_size) is not int or field.expected_size < 2
            or len(field.player_ids)!=field.expected_size
            or len(set(field.player_ids))!=field.expected_size
            or any(not isinstance(p,str) or not p.strip() for p in field.player_ids)
            or len(ids)!=field.expected_size or set(ids)!=set(field.player_ids)):
        raise Withheld("unverified, incomplete, duplicate or mismatched field")
    if type(top) is not int or not 2 <= top <= field.expected_size:
        raise Withheld("unsupported placement threshold; outright requires playoff model")
    if settlement != "EXPLICIT_FRACTIONAL_DEAD_HEAT":
        raise Withheld("settlement contract unspecified")
    if type(min_draws) is not int or min_draws<1:
        raise Withheld("invalid minimum draw count")
    x = np.asarray(scores)
    state = np.asarray(finish_state)
    if state.dtype.kind not in "US" or not np.isin(state, ["FINISHED","MISSED_CUT"]).all():
        raise Withheld("unknown, withdrawn or disqualified completion state")
    c = state == "FINISHED"
    if (x.ndim != 2 or x.shape[1] != len(ids) or x.shape[0]<min_draws
            or x.dtype.kind not in "iu" or np.any(np.abs(x.astype(float))>1e6)
            or c.shape!=x.shape or c.dtype.kind!="b"
            or np.any(c.sum(axis=1)<top)):
        raise Withheld("invalid scores, cut status or insufficient finishers")
    # One common ranking across the entire field. Every tie block receives the
    # same fraction of available positions, regardless of input column order.
    fractions=np.zeros(x.shape,dtype=np.float64)
    for i in range(len(ids)):
        better=((x < x[:,i:i+1]) & c).sum(axis=1)
        tied=((x == x[:,i:i+1]) & c).sum(axis=1)
        fractions[:,i]=np.where(c[:,i],np.clip((top-better)/np.maximum(tied,1),0,1),0)
    if not np.allclose(fractions.sum(axis=1),top,rtol=0,atol=1e-9):
        raise Withheld("placement slots do not reconcile")
    return {p:{"event_probability":float((fractions[:,i]>0).mean()),
               "expected_fraction":float(fractions[:,i].mean()),
               "cut_probability":float(c[:,i].mean())}
            for i,p in enumerate(ids)}


def expected_net_at_decimal(expected_fraction, decimal_odds):
    """Only for explicit stake-division dead-heat contract and no voids:
    per draw net = fractional winning stake * decimal odds - original stake.
    """
    if (isinstance(expected_fraction,bool) or isinstance(decimal_odds,bool)
            or not math.isfinite(expected_fraction) or not 0<=expected_fraction<=1
            or not math.isfinite(decimal_odds) or decimal_odds<=1):
        raise Withheld("invalid settlement input")
    return expected_fraction*decimal_odds-1


class Tests(unittest.TestCase):
    def setUp(self):
        self.field=Field("G",("A","B","C","D"),4,True)
        self.s=np.tile([[65,66,66,70],[65,66,67,68]],(25000,1))
        self.cut=np.full(self.s.shape,"FINISHED",dtype="<U10")
    def call(self,**kw):
        args=dict(field=self.field,simulation_event_id="G",simulated_ids=self.field.player_ids,scores=self.s,
                  finish_state=self.cut,top=2,settlement="EXPLICIT_FRACTIONAL_DEAD_HEAT")
        args.update(kw)
        return placement(**args)
    def test_slot_conservation(self):
        r=self.call()
        self.assertAlmostEqual(sum(v["expected_fraction"] for v in r.values()),2)
    def test_tie_boundary(self):
        r=self.call()
        self.assertEqual(r["B"]["expected_fraction"],.75)
        self.assertEqual(r["C"]["expected_fraction"],.25)
        self.assertEqual(r["C"]["event_probability"],.5)
    def test_permutation(self):
        r=self.call()
        self.assertEqual(r,self.call(simulated_ids=("D","C","B","A"),
                                     scores=self.s[:,::-1],finish_state=self.cut[:,::-1]))
    def test_wrong_event(self):
        with self.assertRaises(Withheld): self.call(simulation_event_id="OTHER")
    def test_withdrawn(self):
        c=self.cut.copy(); c[:,0]="WITHDRAWN"
        with self.assertRaises(Withheld): self.call(finish_state=c)
    def test_missing_field_member(self):
        with self.assertRaises(Withheld): self.call(simulated_ids=("A","B","C"))
    def test_unverified_field(self):
        with self.assertRaises(Withheld): self.call(field=Field("G",self.field.player_ids,4,False))
    def test_duplicate_member(self):
        with self.assertRaises(Withheld): self.call(simulated_ids=("A","B","C","C"))
    def test_outright_without_playoff(self):
        with self.assertRaises(Withheld): self.call(top=1)
    def test_cut_status_unknown(self):
        with self.assertRaises(Withheld): self.call(finish_state=np.ones_like(self.s))
    def test_insufficient_finishers(self):
        with self.assertRaises(Withheld): self.call(finish_state=np.full(self.s.shape,"MISSED_CUT"))
    def test_missing_settlement_contract(self):
        with self.assertRaises(Withheld): self.call(settlement="")
    def test_cut_exclusion(self):
        c=self.cut.copy(); c[:,0]="MISSED_CUT"
        r=self.call(finish_state=c)
        self.assertEqual(r["A"]["expected_fraction"],0)
        self.assertAlmostEqual(sum(v["expected_fraction"] for v in r.values()),2)
    def test_short_draws(self):
        with self.assertRaises(Withheld): self.call(scores=self.s[:100],finish_state=self.cut[:100])
    def test_dead_heat_ev_not_event_probability(self):
        r=self.call()["C"]
        self.assertEqual(expected_net_at_decimal(r["expected_fraction"],3),-.25)
        self.assertEqual(r["event_probability"]*3-1,.5)


if __name__=="__main__":
    unittest.main()
