"""Synthetic CBB scope-only admission; not proof of orientation or source."""
import csv,io
from datetime import datetime,timezone
import pytest
import run_it_bridge as B
NOW=datetime(2026,11,28,18,0,tzinfo=timezone.utc)
CAP="2026-11-28T17:30:00Z"

def row(**kw):
    x=dict(sport="CBB",away="A",home="B",market="SPREAD",line="4.5",
           price_a="-110",price_b="-110",period="FG",player="",dk_event_id="123",
           tip_utc="2026-11-28T23:00:00Z",captured_utc=CAP,source="screenshot",note="")
    x.update(kw);return x

def board(rows):
    f=io.StringIO(); w=csv.DictWriter(f,fieldnames=B.CBB_HEADER);w.writeheader();w.writerows(rows);return f.getvalue()

def test_current_scope_excludes_alt_and_explicit_hold_before_reconciliation():
    rs=[row(),row(market="ALT_SPREAD",line="6.5"),
        row(market="ALT_TOTAL",line="140.5",tip_utc="bad"),
        row(market="TOTAL",line="140.5",note="HELD_ORIENTATION_UNVERIFIED"),
        row(market="TOTAL",line="141.5",note="ALT"),
        row(market="PLAYER_POINTS_AT_LEAST",line="10.5",player="Synthetic Player",price_b="")]
    _,excluded,counts=B.normalize_cbb(board(rs),CAP,NOW,mainline_only=True)
    assert counts["rows_kept"]==1
    assert sum(e["reason"]=="ROW_ALTERNATE_OUT_OF_SCOPE" for e in excluded)==4
    assert any(e["reason"]=="HELD_ORIENTATION_UNVERIFIED" for e in excluded)

def test_legacy_ladder_inventory_unchanged():
    rs=[row(),row(market="ALT_SPREAD",line="6.5")]
    _,_,counts=B.normalize_cbb(board(rs),CAP,NOW)
    assert counts["rows_kept"]==2

def test_unknown_note_not_scope_proof_or_false_hold():
    _,_,counts=B.normalize_cbb(board([row(note="ordinary display note")]),CAP,NOW,mainline_only=True)
    assert counts["rows_kept"]==1

def test_current_mode_strict_csv_rejects_unclosed_quotes():
    text=board([row()])+'unclosed,"'
    with pytest.raises(B.BridgeError,match="BOARD_CSV"):
        B.normalize_cbb(text,CAP,NOW,mainline_only=True)
