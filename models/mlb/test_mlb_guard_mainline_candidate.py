"""Synthetic guard-only repair regression; no frozen native model edits."""
from itertools import permutations
import pytest
from models.mlb import mlb_odds_guard as G

def row(**kw):
    r=dict(game_id="G1",book="DK",market="RL",selection="home",line="-1.5",price=-110);r.update(kw);return r

def pair(rows): return G.safe_pair_game_odds(list(rows),"G1")

def test_malformed_price_taints_pair_all_permutations():
    rows=[row(),row(selection="away",line="1.5"),row(line="-1.50",price="bad")]
    for seq in permutations(rows):
        assert pair(seq)=={}

def test_explicit_period_conflict():
    assert pair([row(period="FG"),row(period="F5",selection="away",line="1.5")])=={}

@pytest.mark.parametrize("market,sides",[("ML",("home","away")),("F5_ML",("home","away")),("NRFI",("nrfi","yrfi"))])
def test_nominal_market_nonzero_line_refused(market,sides):
    assert pair([row(market=market,selection=s,line="1.5") for s in sides])=={}

@pytest.mark.parametrize("market",["TOTAL","TT_AWAY","TT_HOME","F5_TOTAL"])
def test_negative_total_refused(market):
    assert pair([row(market=market,selection=s,line="-8.5") for s in ("over","under")])=={}

@pytest.mark.parametrize("market,sides,line,period",[
    ("ML",("home","away"),"","FG"),("F5_ML",("home","away"),"","F5"),
    ("NRFI",("nrfi","yrfi"),"","1I"),("TOTAL",("over","under"),"8.5","full game"),
    ("F5_TOTAL",("over","under"),"4.5","first five innings")])
def test_valid_mainline_period_controls(market,sides,line,period):
    assert len(pair([row(market=market,selection=s,line=line,period=period) for s in sides]))==1

def test_unrelated_valid_market_survives_tainted_pair():
    rs=[row(),row(selection="away",line="1.5"),row(line="-1.50",price="bad")]
    rs += [row(market="TOTAL",selection=s,line="8.5") for s in ("over","under")]
    assert list(pair(rs))==[("TOTAL",8.5,"DK")]
