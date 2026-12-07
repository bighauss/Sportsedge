"""Research-only preflight for the existing market benchmark, not a new harness.

Only exact two-way contracts with explicit opposite selections, W/L/push/void
settlement and an independent expected key manifest are supported. PGA fractional
dead heat, one-sided milestones and multiselect prices must use their own
contracts. Input clocks/hashes are checked for consistency and syntax, NOT
authenticated; the caller must independently bind them to retained source bytes.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
import re
import unittest

SPORTS = {"NFL", "CFB", "CBB", "MLB", "PGA"}
OUTCOMES = {("W","L"), ("L","W"), ("P","P"), ("V","V")}


class Withheld(ValueError):
    pass


def _time(value):
    try:
        d = datetime.fromisoformat(value.replace("Z","+00:00"))
    except (ValueError, TypeError, AttributeError):
        raise Withheld("invalid timestamp") from None
    if d.tzinfo is None or d.utcoffset() != timezone.utc.utcoffset(d):
        raise Withheld("timestamp must be explicit UTC")
    return d


def _price(value):
    # Reject coercion (e.g. +110.5 -> +110) and exponential notation.
    if not isinstance(value,str) or not re.fullmatch(r"[+-]?[0-9]{1,8}",value):
        raise Withheld("invalid American price")
    n=int(value)
    if abs(n)<100:
        raise Withheld("invalid American price magnitude")
    return n


def _line(value):
    if value is None:
        return None
    if not isinstance(value,str) or not re.fullmatch(r"[+-]?[0-9]{1,8}(?:\.[0-9]{1,8})?",value):
        raise Withheld("invalid line")
    try:
        return Decimal(value).normalize()
    except InvalidOperation:
        raise Withheld("invalid line") from None


@dataclass(frozen=True)
class MarketKey:
    sport: str
    event: str
    market: str
    period: str
    subject: str
    canonical_line: str | None  # oriented by the independently defined A side
    settlement: str

    def normalized(self):
        if (self.sport not in SPORTS or self.settlement!="TWO_WAY_WLPV"
                or any(not isinstance(x,str) or not x.strip()
                       for x in (self.event,self.market,self.period,self.subject))):
            raise Withheld("invalid or unsupported market identity")
        return (self.sport,self.event,self.market,self.period,self.subject,
                _line(self.canonical_line),self.settlement)


@dataclass(frozen=True)
class Row:
    key: MarketKey
    side: str
    price: str
    opp_price: str
    win: float
    push: float
    outcome: str
    trained_through: str
    forecast_frozen: str
    captured: str
    starts: str
    settled: str
    forecast_sha: str
    quote_sha: str
    result_sha: str


def preflight(rows, expected_keys, *, holdout_start, evaluation_cutoff, tolerance=1e-8):
    """Reject the entire batch rather than silently shrinking holdout coverage.

    Returns one canonical A row per accepted market for nonduplicate scoring.
    A/B rows remain available to the existing policy-specific selection grader.
    This function does not fit a model, rank plays or certify a true holdout.
    """
    if not 0 <= tolerance <= 1e-6:
        raise Withheld("invalid tolerance")
    h, end = _time(holdout_start), _time(evaluation_cutoff)
    if h>=end:
        raise Withheld("invalid holdout interval")
    expected = [k.normalized() for k in expected_keys]
    if not expected or len(set(expected))!=len(expected):
        raise Withheld("empty or duplicate expected manifest")
    expected_set=set(expected)
    pairs={}
    events={}
    for row in rows:
        k=row.key.normalized()
        if k not in expected_set or row.side not in ("A","B"):
            raise Withheld("unexpected row or side")
        if row.side in pairs.setdefault(k,{}):
            raise Withheld("duplicate canonical selection")
        _price(row.price); _price(row.opp_price)
        for p in (row.win,row.push):
            if (isinstance(p,bool) or not isinstance(p,(int,float))
                    or not math.isfinite(p) or not 0<=p<=1):
                raise Withheld("invalid probability")
        if row.win+row.push>1+tolerance:
            raise Withheld("probability mass exceeds one")
        if any(not isinstance(x,str) or not re.fullmatch(r"[0-9a-f]{64}",x)
               for x in (row.forecast_sha,row.quote_sha,row.result_sha)):
            raise Withheld("missing or malformed receipt hash")
        train, freeze, capture, start, settled = map(_time,(row.trained_through,
            row.forecast_frozen,row.captured,row.starts,row.settled))
        if not (train < h <= start <= end and train <= freeze < start
                and capture < start <= settled <= end):
            raise Withheld("chronological holdout violation")
        e=k[:2]
        if e in events and events[e]!=start:
            raise Withheld("contradictory event clock")
        events[e]=start
        pairs[k][row.side]=row
    if set(pairs)!=expected_set:
        raise Withheld("missing expected market")
    accepted=[]
    for k in expected:
        pair=pairs[k]
        if set(pair)!={"A","B"}:
            raise Withheld("missing opposing selection")
        a,b=pair["A"],pair["B"]
        if (_price(a.price)!=_price(b.opp_price) or _price(b.price)!=_price(a.opp_price)
                or a.captured!=b.captured or a.quote_sha!=b.quote_sha
                or a.forecast_sha!=b.forecast_sha or a.forecast_frozen!=b.forecast_frozen
                or a.trained_through!=b.trained_through
                or a.result_sha!=b.result_sha or a.settled!=b.settled):
            raise Withheld("opposite rows do not bind same forecast/quote/result")
        if (abs(a.push-b.push)>tolerance or abs(a.win+b.win+a.push-1)>tolerance
                or (a.outcome,b.outcome) not in OUTCOMES):
            raise Withheld("incoherent mirrored probabilities or outcomes")
        accepted.append(a)
    return {"canonical_scoring_rows":accepted,
            "expected_markets":len(expected),"accepted_sides":2*len(accepted),
            "events":len(events),"authentication":"CALLER_MUST_VERIFY_SOURCE_BYTES"}


class Tests(unittest.TestCase):
    def setUp(self):
        self.key=MarketKey("CBB","G","TOTAL","FINAL","GAME","145.5","TWO_WAY_WLPV")
        self.a=Row(self.key,"A","-110","-110",.55,0,"W",
                   "2026-11-30T00:00:00Z","2026-12-01T10:00:00Z","2026-12-01T11:00:00Z",
                   "2026-12-01T12:00:00Z","2026-12-01T15:00:00Z","a"*64,"b"*64,"c"*64)
        self.b=replace(self.a,side="B",win=.45,outcome="L")
    def call(self,rows=None,keys=None):
        return preflight([self.a,self.b] if rows is None else rows,
                         [self.key] if keys is None else keys,
                         holdout_start="2026-12-01T00:00:00Z",
                         evaluation_cutoff="2026-12-02T00:00:00Z")
    def test_valid(self):
        self.assertEqual(self.call()["accepted_sides"],2)
        self.assertEqual(len(self.call()["canonical_scoring_rows"]),1)
    def test_all_five_sports(self):
        keys=[replace(self.key,sport=s) for s in sorted(SPORTS)]
        rows=[replace(r,key=k) for k in keys for r in (self.a,self.b)]
        self.assertEqual(self.call(rows,keys)["events"],5)
    def test_economic_duplicate(self):
        duplicate=replace(self.a,key=replace(self.key,canonical_line="145.50"))
        with self.assertRaises(Withheld): self.call([self.a,self.b,duplicate])
    def test_mirror_both_win(self):
        with self.assertRaises(Withheld): self.call([self.a,replace(self.b,outcome="W")])
    def test_mirror_mass(self):
        with self.assertRaises(Withheld): self.call([self.a,replace(self.b,win=.55)])
    def test_missing_opponent(self):
        with self.assertRaises(Withheld): self.call([self.a])
    def test_missing_market(self):
        with self.assertRaises(Withheld): self.call(keys=[self.key,replace(self.key,event="G2")])
    def test_future_training(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,trained_through=self.a.starts),self.b])
    def test_quote_at_tip(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,captured=self.a.starts),self.b])
    def test_future_result(self):
        with self.assertRaises(Withheld):
            self.call([replace(self.a,settled="2026-12-03T00:00:00Z"),self.b])
    def test_naive_clock(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,captured="2026-12-01T11:00:00"),self.b])
    def test_fractional_price(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,price="+110.5"),self.b])
    def test_nan(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,win=float("nan")),self.b])
    def test_wrong_quote(self):
        with self.assertRaises(Withheld): self.call([self.a,replace(self.b,quote_sha="d"*64)])
    def test_wrong_receipt(self):
        with self.assertRaises(Withheld): self.call([replace(self.a,result_sha="bad"),self.b])
    def test_unsupported_settlement(self):
        with self.assertRaises(Withheld): self.call(keys=[replace(self.key,settlement="DEAD_HEAT")])
    def test_push(self):
        a=replace(self.a,win=.4,push=.2,outcome="P")
        b=replace(self.b,win=.4,push=.2,outcome="P")
        self.assertEqual(self.call([a,b])["accepted_sides"],2)


if __name__=="__main__":
    unittest.main()
