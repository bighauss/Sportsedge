"""Shared PIT history primitive for all active sports; research only.

Inputs must be independently authenticated immutable event-level snapshots
for a single explicitly bound entity/stat family. This checks clocks and
receipt syntax, not the truth of source metadata or actual source bytes.
No season-cumulative feature may be called point-in-time merely because its
download timestamp is known; its through-date still has to be established.
"""
from dataclasses import dataclass,replace
from datetime import datetime,timezone,timedelta
from numbers import Real
import math,re,unittest


class Withheld(ValueError):
    pass


def _utc(value):
    try: t=datetime.fromisoformat(value.replace("Z","+00:00"))
    except (AttributeError,TypeError,ValueError):raise Withheld("invalid timestamp") from None
    if t.tzinfo is None or t.utcoffset()!=timezone.utc.utcoffset(t):
        raise Withheld("explicit UTC required")
    return t


@dataclass(frozen=True)
class History:
    entity: str
    event_id: str
    completed_at: str
    published_at: str
    captured_at: str
    sha256: str
    payload: object


def recent_history(rows,entity,*,as_of,target_start,n,min_events=None):
    """Filter before calculating, take latest completed events, not top values.

    Available/captured must both be <= as_of; completed <= published <= captured.
    Multiple revisions of an event are resolved by latest eligible publication
    then capture time. Conflicting same-vintage rows fail closed. Future rows
    are ignored even when their stat values are extreme.
    """
    t,start=_utc(as_of),_utc(target_start)
    if not t<start or type(n) is not int or n<1 or not entity:
        raise Withheld("misordered forecast/start or invalid history window")
    minimum=n if min_events is None else min_events
    if type(minimum) is not int or not 1<=minimum<=n:
        raise Withheld("invalid minimum history")
    versions={}
    completions={}
    for r in rows:
        if r.entity!=entity or not r.event_id:
            raise Withheld("wrong entity or missing event identity")
        c,p,a=map(_utc,(r.completed_at,r.published_at,r.captured_at))
        if not c<=p<=a: raise Withheld("event publication/capture clock contradiction")
        if a>t: continue
        if not re.fullmatch(r"[0-9a-f]{64}",r.sha256 or ""):
            raise Withheld("missing source receipt")
        if r.event_id in completions and completions[r.event_id]!=c:
            raise Withheld("contradictory completion clock")
        completions[r.event_id]=c
        v=(r.event_id,p,a)
        if v in versions and r!=versions[v][0]:
            raise Withheld("conflicting same-vintage event")
        versions[v]=(r,c,p,a)
    eligible={}
    for record in versions.values():
        r,c,p,a=record
        prev=eligible.get(r.event_id)
        if prev is None or (p,a)>(prev[2],prev[3]):
            eligible[r.event_id]=record
    ranked=sorted(eligible.values(),key=lambda z:(z[1],z[0].event_id),reverse=True)
    if len(ranked)<minimum: raise Withheld("insufficient eligible history")
    return [x[0] for x in ranked[:n]]


def recent_mean(rows,entity,field,**kwargs):
    selected=recent_history(rows,entity,**kwargs)
    vals=[]
    for r in selected:
        try:x=r.payload[field]
        except (KeyError,TypeError):raise Withheld("missing data field") from None
        if isinstance(x,bool) or not isinstance(x,Real) or not math.isfinite(x):
            raise Withheld("invalid data field")
        vals.append(x)
    return {"mean":math.fsum(vals)/len(vals),"events":tuple(r.event_id for r in selected)}


class Tests(unittest.TestCase):
    def setUp(self):
        base=datetime(2026,11,1,tzinfo=timezone.utc)
        self.rows=[]
        for i in range(20):
            c=base+timedelta(days=i,hours=2)
            self.rows.append(History("T",str(i),c.isoformat(),(c+timedelta(hours=1)).isoformat(),
                (c+timedelta(hours=2)).isoformat(),"a"*64,{"minutes":225 if i<10 else 200}))
        self.kw=dict(as_of="2026-12-07T10:00:00Z",target_start="2026-12-07T18:00:00Z",n=10)
    def mean(self,rows=None):return recent_mean(self.rows if rows is None else rows,"T","minutes",**self.kw)
    def test_chronological_not_highest(self):self.assertEqual(self.mean()["mean"],200)
    def test_unsorted_input(self):self.assertEqual(self.mean(),self.mean(list(reversed(self.rows))))
    def test_future_poison(self):
        x=History("T","future","2027-01-01T00:00:00Z","2027-01-01T01:00:00Z",
                  "2027-01-01T02:00:00Z","b"*64,{"minutes":1500})
        self.assertEqual(self.mean(),self.mean(self.rows+[x]))
    def test_future_revision(self):
        r=replace(self.rows[-1],published_at="2027-01-01T00:00:00Z",
                  captured_at="2027-01-01T01:00:00Z",payload={"minutes":1500})
        self.assertEqual(self.mean(),self.mean(self.rows+[r]))
    def test_late_capture_ignored(self):
        r=replace(self.rows[-1],event_id="late",captured_at="2027-01-01T01:00:00Z")
        self.assertEqual(self.mean(),self.mean(self.rows+[r]))
    def test_eligible_revision(self):
        r=replace(self.rows[-1],published_at="2026-12-01T00:00:00Z",
                  captured_at="2026-12-01T01:00:00Z",payload={"minutes":225})
        self.assertEqual(self.mean(self.rows+[r])["mean"],202.5)
    def test_same_vintage_conflict(self):
        with self.assertRaises(Withheld):self.mean(self.rows+[replace(self.rows[-1],payload={"minutes":201})])
    def test_conflict_even_if_later_revision_seen_first(self):
        r=replace(self.rows[-1],published_at="2026-12-01T00:00:00Z",
                  captured_at="2026-12-01T01:00:00Z",payload={"minutes":225})
        conflict=replace(self.rows[-1],payload={"minutes":201})
        for rows in (self.rows+[r,conflict],[r,conflict]+self.rows):
            with self.assertRaises(Withheld):self.mean(rows)
    def test_wrong_entity(self):
        with self.assertRaises(Withheld):self.mean(self.rows+[replace(self.rows[-1],entity="X")])
    def test_insufficient(self):
        with self.assertRaises(Withheld):self.mean(self.rows[:3])
    def test_missing_hash(self):
        with self.assertRaises(Withheld):self.mean(self.rows[:-1]+[replace(self.rows[-1],sha256="")])
    def test_no_target_at_forecast(self):
        with self.assertRaises(Withheld):recent_history(self.rows,"T",**{**self.kw,"target_start":self.kw["as_of"]})
    def test_missing_field(self):
        with self.assertRaises(Withheld):self.mean(self.rows[:-1]+[replace(self.rows[-1],payload={})])


if __name__=="__main__":unittest.main()
