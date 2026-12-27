"""Synthetic-only current mainline admission (legacy replay remains distinct)."""
from datetime import datetime,timezone
import csv,io,json
import pytest
import run_it_bridge as B
NOW=datetime(2026,11,28,18,0,tzinfo=timezone.utc)
CAP="2026-11-28T17:30:00Z"
HDR="home,away,market,period,side,line,price_a,price_b,selection,original_market,note"
def row(**kw):
    r=dict(home="ABC",away="DEF",market="spread",period="FG",side="home",line="-3",price_a="-110",price_b="-110",selection="",original_market="Spread",note="")
    r.update(kw);return r
def board(rows):
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=HDR.split(","));w.writeheader();w.writerows(rows);return f.getvalue()
def run(rows,**kw):
    return B.normalize_nfl(board(rows),"",CAP,NOW,**kw)

@pytest.mark.parametrize("changes,reason",[
    (dict(line="-3.25"),"GAME_LINE"),(dict(away="ABC"),"GAME_IDENTITY"),
    (dict(period="garbage"),"GAME_PERIOD"),(dict(side="bad"),"GAME_SIDE"),
    (dict(selection="yes",price_b=""),"GAME_ORDINARY_SELECTION_OR_PARAMS"),
    (dict(original_market="Alt Spread"),"OWNER_EXPLICIT_ALT_DIAGNOSTIC_ONLY"),
    (dict(original_market="1H_ALT_SPREAD"),"OWNER_EXPLICIT_ALT_DIAGNOSTIC_ONLY"),
    (dict(price_b=""),"GAME_PRICE"),(dict(market="total",side="game",line="-2.5"),"GAME_LINE")])
def test_invalid_current_ordinary_or_alt_held(changes,reason):
    _,excl,c=run([row(**changes)],current_mainline_preflight=True)
    assert c["games_kept"]==0 and excl[0]["reason"]==reason

def test_note_not_offer_identity_in_current_mainline():
    _,excl,c=run([row(note="A"),row(note="B",price_a="-120",price_b="-105")],current_mainline_preflight=True)
    assert c["games_kept"]==0 and len(excl)==2
    assert all(e["reason"]=="GAME_QUOTE_CONFLICT" for e in excl)

def test_research_multiway_and_mainline_controls():
    # Synthetic special handling retained; not an authorized straight wager.
    a=[row(market="moneyline",line="PK",original_market="Moneyline"),
       row(market="total",period="Q1",side="",line="7.5",original_market="Total"),
       row(market="three_way",side="",line="0",selection="draw",price_b="",original_market="Regulation 3-way"),
       row(line="-2.5")]
    _,excl,c=run(a,current_mainline_preflight=True)
    assert c["games_kept"]==4 and not excl

def test_legacy_replay_not_changed():
    _,excl,c=run([row(original_market="Alt Spread")])
    assert c["games_kept"]==1 and not excl

def test_explicit_alt_prop_label_held():
    props="player,team,market,line,price_over,price_under,original_market\nSynthetic Player,ABC,rec yds,40.5,-110,-110,Alt Receiving Yards\n"
    _,excl,c=B.normalize_nfl(board([row()]),props,CAP,NOW,current_mainline_preflight=True)
    assert c["props_kept"]==0
    assert any(r["reason"]=="OWNER_EXPLICIT_ALT_DIAGNOSTIC_ONLY" for r in excl)
