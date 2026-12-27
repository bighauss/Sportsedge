"""Synthetic regression: full native run must qualify using final R2 values."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import runit_nfl as R

def run(margin,total=38.,line=40.):
    g=dict(book='DK',away='AAA',home='BBB',spread=-7.,sp_a=-110,sp_h=-110,
           total=line,o=-110,u=-110,ml_a=-110,ml_h=-110)
    base={'AAA@BBB':dict(away_pts=(total-margin)/2,home_pts=(total+margin)/2,
                         source='synthetic',ratings_half_present=True)}
    return R.run({'games':[g],'props':[]},base)

def find(result,market,selection):
    return next(r for r in result['rows'] if r['market']==market and r['selection']==selection)

def test_no_stale_card_eligible_after_reprice():
    result=run(9.75)
    r=find(result,'Spread','BBB -7')
    assert r['blended_ev']<=0 and not r['policy_holds']
    assert not r['card_eligible']
    assert r['status']=='nonpositive_blended_ev'

def test_repriced_numeric_qualifier_not_silently_excluded():
    result=run(4.5)
    r=find(result,'Spread','AAA +7')
    assert R.L.EV_MIN <= r['raw_ev'] <= R.L.EV_MAX and r['blended_ev']>0
    assert not r['policy_holds']
    assert r['status'] in ('on_card','deduped_same_signal')
    assert r['card_eligible'] or r['status']=='deduped_same_signal'

def test_hard_direction_hold_and_stakes_unchanged():
    result=run(4.5,total=40.)
    assert all(r['status']=='filtered_contradicts_projection' and not r['card_eligible']
               for r in result['rows'] if r['market']=='Total')
    assert all(r.get('approved_stake_u',0)==0 for r in result['rows'])

def test_final_native_summary_and_display_reconcile():
    from collections import Counter
    result=run(9.75)
    rows=result['rows']
    summary=result['ledger_summary']
    assert summary['ledger_rows']==summary['attempted_rows']==len(rows)
    assert summary['status_counts']==dict(Counter(r['status'] for r in rows))
    assert summary['card_eligible']==sum(bool(r.get('card_eligible')) for r in rows)
    assert all(not r.get('on_image') or r.get('card_eligible') for r in rows)
    assert summary['on_image']==sum(bool(r.get('on_image')) for r in rows)
