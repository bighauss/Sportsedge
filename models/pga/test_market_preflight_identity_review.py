"""Synthetic exact-main identity regression, no provider data or pricing."""
import pytest
from market_preflight import preflight
from test_market_preflight import row

@pytest.mark.parametrize("changes",[{"line":"70.50"},{"captured_utc":"2026-11-15T12:00:00.000Z"},{"line":70.5,"captured_utc":"2026-11-15T12:00:00.000Z"}])
def test_equivalent_line_and_clock_aliases(changes):
    a=row(line="70.5",market="round_score")
    b=dict(a,**changes)
    for rows in ([a,b],[b,a]):
        r=preflight(rows)
        assert r["accepted"]==[] and len(r["blocked"])==2
        assert all("DUPLICATE_SNAPSHOT_COLLISION" in x["reasons"] for x in r["blocked"])

def test_distinct_capture_seconds_remain_separate():
    a=row(line="70.5",market="round_score")
    assert len(preflight([a,dict(a,captured_utc="2026-11-15T12:00:01Z")])["accepted"])==2

@pytest.mark.parametrize("bad",[True,False])
def test_boolean_line_invalid(bad):
    assert "INVALID_LINE" in preflight([row(line=bad)])["blocked"][0]["reasons"]

@pytest.mark.parametrize("bad",[True,False," "])
def test_malformed_round_invalid(bad):
    assert "INVALID_ROUND" in preflight([row(round=bad)])["blocked"][0]["reasons"]
