"""Support-preserving CBB primitives for the existing joint challenger.

Not a fit or independent prediction engine. Callers supply aligned active
roster, externally fitted player scoring weights, and team made-shot counts
from a coherent team simulation. No hand-picked rates, zero-minute scoring,
or independent points/threes draws. Rotation is the minimum squared-error
projection of the raw proposed minutes onto the per-draw bounded simplex.
It can alter player marginals; calibration must be repeated before promotion.
"""
import unittest
import numpy as np
from player_support_contract import cbb_team


class Withheld(ValueError):
    pass


def _numeric(x,shape,*,integer=False):
    a=np.asarray(x)
    if (a.shape!=shape or a.dtype.kind not in "iuf" or not np.isfinite(a).all()
            or np.any(a<0) or np.any(a>1e6) or (integer and np.any(a!=np.rint(a)))):
        raise Withheld("invalid numeric input")
    return a.astype(np.int64 if integer else float)


def reconcile_minutes(raw, active, overtimes):
    """L2 projection subject to 0 <= m_i <= game duration, sum m_i=5*duration."""
    x=np.asarray(raw)
    if x.ndim!=2 or x.shape[0]<1 or x.shape[1]<5:
        raise Withheld("invalid rotation shape")
    n,p=x.shape
    x=_numeric(x,(n,p))
    a=np.asarray(active)
    if a.shape!=(n,p) or a.dtype.kind!="b": raise Withheld("missing active status")
    ot=_numeric(overtimes,(n,),integer=True)
    duration=40+5*ot
    target=5*duration
    upper=duration[:,None]*a
    if np.any(upper.sum(axis=1)<target):
        raise Withheld("fewer than five eligible players")
    # Project via m=clip(raw-lambda,0,upper). The row sum decreases monotonically
    # in lambda. Bounds encompass the full feasible range.
    low=(x-upper).min(axis=1)
    high=x.max(axis=1)
    for _ in range(64):
        mid=(low+high)/2
        m=np.clip(x-mid[:,None],0,upper)
        above=m.sum(axis=1)>target
        low=np.where(above,mid,low)
        high=np.where(above,high,mid)
    m=np.clip(x-((low+high)/2)[:,None],0,upper)
    if not np.allclose(m.sum(axis=1),target,rtol=0,atol=1e-7):
        raise Withheld("rotation solver failed")
    return m


def allocate_scoring(minutes, team_points, made_twos, made_threes, made_ft,
                     player_weights, rng):
    """Allocate each externally supplied made-shot family via a multinomial.

    Weights are per-minute nonnegative scoring intensities, one column for
    2PM/3PM/FTM. Accept a (players,3) or fully aligned (draws,players,3)
    array from the external model. No inferred weights or independent points.
    Team composition is a required input; no arbitrary decomposition of points.
    """
    m=np.asarray(minutes)
    if m.ndim!=2 or not m.size: raise Withheld("invalid minutes")
    n,p=m.shape
    m=_numeric(m,(n,p))
    totals=[_numeric(x,(n,),integer=True) for x in (made_twos,made_threes,made_ft)]
    score=_numeric(team_points,(n,),integer=True)
    if not np.array_equal(2*totals[0]+3*totals[1]+totals[2],score):
        raise Withheld("team shot composition does not reconcile")
    w=np.asarray(player_weights)
    if w.shape==(p,3): w=np.broadcast_to(w,(n,p,3))
    w=_numeric(w,(n,p,3))
    counts=[]
    for k,t in enumerate(totals):
        z=w[:,:,k]*m
        den=z.sum(axis=1)
        if np.any((den==0)&(t>0)): raise Withheld("positive team scoring with no eligible player weight")
        probs=np.divide(z,den[:,None],out=np.zeros_like(z),where=den[:,None]>0)
        # Zero count rows are immaterial; provide a valid distribution for RNG.
        probs[den==0,0]=1
        draws=rng.multinomial(t,probs)
        if not np.array_equal(draws.sum(axis=1),t) or np.any((m==0)&(draws>0)):
            raise Withheld("scoring allocator failed support")
        counts.append(draws)
    tw,th,ft=counts
    points=2*tw+3*th+ft
    if not np.array_equal(points.sum(axis=1),score):
        raise Withheld("player scoring failed team reconciliation")
    return {"fg2m":tw,"fg3m":th,"ftm":ft,"points":points}


class Tests(unittest.TestCase):
    def setUp(self):
        self.n=50000
        self.rng=np.random.default_rng(99)
        self.raw=np.maximum(0,self.rng.normal(28,8,(self.n,8)))
        self.active=np.ones_like(self.raw,dtype=bool)
        self.ot=np.zeros(self.n,dtype=int)
        self.ot[::10]=1
        self.team=np.full(self.n,80)
        self.tw=np.full(self.n,20);self.th=np.full(self.n,10);self.ft=np.full(self.n,10)
        self.w=np.ones((8,3))
    def minutes(self): return reconcile_minutes(self.raw,self.active,self.ot)
    def allocate(self,m=None):
        return allocate_scoring(self.minutes() if m is None else m,self.team,self.tw,self.th,self.ft,self.w,self.rng)
    def test_exact_minutes(self):
        m=self.minutes()
        np.testing.assert_allclose(m.sum(axis=1),200+25*self.ot,rtol=0,atol=1e-7)
    def test_duration(self):
        m=self.minutes()
        self.assertTrue(np.all((m>=0)&(m<=40+5*self.ot[:,None])))
    def test_inactive(self):
        self.active[:,0]=False
        self.assertFalse(self.minutes()[:,0].any())
        self.assertFalse(self.allocate()["points"][:,0].any())
    def test_exact_five(self):
        self.active[:,5:]=False
        m=self.minutes()
        np.testing.assert_allclose(m[:,:5],np.broadcast_to((40+5*self.ot)[:,None],(self.n,5)),atol=1e-7,rtol=0)
    def test_infeasible(self):
        self.active[:,4:]=False
        with self.assertRaises(Withheld):self.minutes()
    def test_identity_when_already_feasible(self):
        x=np.repeat(((200+25*self.ot)/8)[:,None],8,axis=1)
        np.testing.assert_allclose(reconcile_minutes(x,self.active,self.ot),x,rtol=0,atol=1e-7)
    def test_shot_budgets(self):
        r=self.allocate()
        for k,x in (("fg2m",self.tw),("fg3m",self.th),("ftm",self.ft),("points",self.team)):
            np.testing.assert_array_equal(r[k].sum(axis=1),x)
    def test_physical_player_support(self):
        m=self.minutes();r=self.allocate(m)
        players={str(i):{"minutes":m[:,i],"points":r["points"][:,i],"fg3m":r["fg3m"][:,i]} for i in range(8)}
        self.assertTrue(cbb_team(players.keys(),players,self.team,self.ot)["pass"])
    def test_wrong_composition(self):
        self.team[0]+=1
        with self.assertRaises(Withheld):self.allocate()
    def test_missing_weight(self):
        self.w[:,0]=0
        with self.assertRaises(Withheld):self.allocate()
    def test_invalid_weight(self):
        self.w[0,0]=np.nan
        with self.assertRaises(Withheld):self.allocate()
    def test_deterministic_replay(self):
        m=self.minutes()
        def run():return allocate_scoring(m,self.team,self.tw,self.th,self.ft,self.w,np.random.default_rng(7))
        np.testing.assert_array_equal(run()["points"],run()["points"])


if __name__=="__main__":unittest.main()
