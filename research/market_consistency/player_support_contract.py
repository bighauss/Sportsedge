"""Research-only complete-team outcome support checks. No modeling or pricing.

Caller supplies independently verified complete roster, aligned draws, scoring
scope and event linkage. Coverage/provenance are not established by this helper.
"""
import unittest
import numpy as np


class Withheld(ValueError):
    pass


def _array(x,n,integer=True):
    a=np.asarray(x)
    if (a.shape!=(n,) or a.dtype.kind not in "iuf" or not np.isfinite(a).all()
            or np.any(a<0) or np.any(a>1e6) or (integer and np.any(a!=np.rint(a)))):
        raise Withheld("invalid outcome array")
    return a.astype(np.int64 if integer else float)


def _roster(ids, players, min_draws, team):
    ids=tuple(ids)
    if (not ids or len(set(ids))!=len(ids) or set(ids)!=set(players)
            or any(not p for p in ids) or type(min_draws) is not int or min_draws<1):
        raise Withheld("missing or duplicate player")
    x=np.asarray(team)
    if x.ndim!=1 or len(x)<min_draws: raise Withheld("insufficient draws")
    return ids,len(x)


def cbb_team(ids,players,team_points,overtimes,*,min_draws=50000):
    ids,n=_roster(ids,players,min_draws,team_points)
    total=_array(team_points,n); ot=_array(overtimes,n)
    minutes=np.zeros(n); pts=np.zeros(n,dtype=np.int64)
    for p in ids:
        row=players[p]
        if not {"minutes","points","fg3m"}<=set(row):
            raise Withheld("missing CBB stat")
        m=_array(row["minutes"],n,False)
        x,t=_array(row["points"],n),_array(row["fg3m"],n)
        if np.any(m>40+5*ot+1e-8) or np.any(x<3*t) or np.any((m==0)&(x>0)):
            raise Withheld("impossible player scoring or duration")
        minutes+=m;pts+=x
    if not np.allclose(minutes,200+25*ot,rtol=0,atol=1e-7):
        raise Withheld("team minutes not reconciled")
    if not np.array_equal(pts,total): raise Withheld("player points do not reconcile to team")
    return {"draws":n,"players":len(ids),"pass":True}


NFL_STATS=("pass_att","completions","pass_td","receptions","rec_td","rush_att","rush_td")


def nfl_team(ids,players,team,*,min_draws=50000):
    """Full scoring scope required; no assumption that QB is only passer.

    Team total TD may include defensive/special teams TDs. The offensive TD
    total is passing plus rushing (receiving TDs are not counted twice).
    """
    if not {"pass_att","rush_att","td"}<=set(team):
        raise Withheld("missing team opportunities")
    ids,n=_roster(ids,players,min_draws,team["pass_att"])
    team={k:_array(team[k],n) for k in ("pass_att","rush_att","td")}
    sums={k:np.zeros(n,dtype=np.int64) for k in NFL_STATS}
    for p in ids:
        r=players[p]
        if not set(NFL_STATS+("active",))<=set(r): raise Withheld("missing NFL stat")
        active=np.asarray(r["active"])
        if active.shape!=(n,) or active.dtype.kind!="b": raise Withheld("invalid active status")
        s={k:_array(r[k],n) for k in NFL_STATS}
        if (np.any(s["completions"]>s["pass_att"]) or np.any(s["pass_td"]>s["completions"])
                or np.any(s["rec_td"]>s["receptions"]) or np.any(s["rush_td"]>s["rush_att"])
                or any(np.any((~active)&(v>0)) for v in s.values())):
            raise Withheld("player opportunity or availability contradiction")
        for k in NFL_STATS: sums[k]+=s[k]
    if (not np.array_equal(sums["pass_att"],team["pass_att"])
            or not np.array_equal(sums["rush_att"],team["rush_att"])
            or not np.array_equal(sums["completions"],sums["receptions"])
            or not np.array_equal(sums["pass_td"],sums["rec_td"])
            or np.any(sums["pass_td"]+sums["rush_td"]>team["td"])):
        raise Withheld("team opportunity or touchdown budget contradiction")
    return {"draws":n,"players":len(ids),"pass":True}


class Tests(unittest.TestCase):
    def setUp(self):
        self.n=50000
        self.fill=lambda x:np.full(self.n,x)
        self.c={str(i):{"minutes":self.fill(40),"points":self.fill(10),"fg3m":self.fill(2)} for i in range(5)}
        self.f={p:{k:self.fill(0) for k in NFL_STATS} for p in ("QB","WR")}
        for r in self.f.values(): r["active"]=self.fill(True)
        self.f["QB"].update(pass_att=self.fill(30),completions=self.fill(20),pass_td=self.fill(2),
                            rush_att=self.fill(3),rush_td=self.fill(1))
        self.f["WR"].update(receptions=self.fill(20),rec_td=self.fill(2))
        self.team={"pass_att":self.fill(30),"rush_att":self.fill(3),"td":self.fill(4)}
    def cbb(self): return cbb_team(self.c.keys(),self.c,self.fill(50),self.fill(0))
    def nfl(self): return nfl_team(self.f.keys(),self.f,self.team)
    def test_cbb(self): self.assertTrue(self.cbb()["pass"])
    def test_cbb_minutes(self):
        self.c["0"]["minutes"]=self.fill(39)
        with self.assertRaises(Withheld): self.cbb()
    def test_cbb_threes(self):
        self.c["0"]["fg3m"]=self.fill(4)
        with self.assertRaises(Withheld): self.cbb()
    def test_cbb_points(self):
        self.c["0"]["points"]=self.fill(11)
        with self.assertRaises(Withheld): self.cbb()
    def test_cbb_overtime(self):
        for r in self.c.values(): r["minutes"]=self.fill(45)
        self.assertTrue(cbb_team(self.c.keys(),self.c,self.fill(50),self.fill(1))["pass"])
    def test_cbb_missing_player(self):
        with self.assertRaises(Withheld): cbb_team(["0"],self.c,self.fill(50),self.fill(0))
    def test_nfl(self): self.assertTrue(self.nfl()["pass"])
    def test_nfl_completions(self):
        self.f["QB"]["completions"]=self.fill(31)
        with self.assertRaises(Withheld): self.nfl()
    def test_nfl_inactive(self):
        self.f["QB"]["active"]=self.fill(False)
        with self.assertRaises(Withheld): self.nfl()
    def test_nfl_receptions(self):
        self.f["WR"]["receptions"]=self.fill(19)
        with self.assertRaises(Withheld): self.nfl()
    def test_nfl_td_budget(self):
        self.team["td"]=self.fill(2)
        with self.assertRaises(Withheld): self.nfl()
    def test_nfl_td_no_double_count(self):
        self.team["td"]=self.fill(3)
        self.assertTrue(self.nfl()["pass"])
    def test_nfl_missing_draws(self):
        self.f["QB"]["rush_att"]=self.fill(3)[:1]
        with self.assertRaises(Withheld): self.nfl()


if __name__=="__main__": unittest.main()
