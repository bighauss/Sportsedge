"""Synthetic U1 display-label boundary. Labels do not authenticate quotes or widen projection input."""
import csv
import io
import sys
import unittest
from pathlib import Path

import cli as C
import usage_props as U

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import nfl_muse_to_bridge as M

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nfl_experimental_card"))
import render as R

MEANS = dict(att=30., cmp=20., pyd=250., ptd=2., int=.4,
             car=10., ryd=50., rtd=.4, tgt=7., rec=5., ycd=55., ctd=.3)

class Projection:
    meta={"id":{"name":"Synthetic Player","team":"BAL"}}
    def project(self,pid,team):
        return MEANS,{}

def offer(market, original=None, **updates):
    row = dict(player="Synthetic Player",team="BAL",market=market,
               line="3.5",price_over="-110",price_under="+105")
    if original is not None:
        row["original_market"] = original
    row.update(updates)
    return row

class DisplayMarketBoundary(unittest.TestCase):
    def test_every_explicit_producer_display_alias_has_same_model_market(self):
        # Existing converter contract, not an inferred tolerance or new market.
        labels=dict(M.PROPS, **{"2+ TDs":"2+ tds","2+ Touchdowns":"2+ tds"})
        for original, market in labels.items():
            with self.subTest(label=original):
                row=offer(market,original)
                actual=C.price_rows(Projection(),[row],U.DEFAULT)[0]
                control=C.price_rows(Projection(),[offer(market)],U.DEFAULT)[0]
                self.assertEqual(actual["status"],"PROJECTED")
                self.assertEqual(actual["u1_market"],U.market_of(market))
                self.assertEqual(actual["original_market"],original)
                self.assertEqual({k:v for k,v in actual.items() if k!="original_market"},control)
        self.assertEqual(C._MUSE_DISPLAY_MARKETS, {label:U.market_of(m) for label,m in labels.items()})
        self.assertNotIn("original_market",C.CAPTURE_COLUMNS)

    def test_all_known_label_cross_family_combinations(self):
        labels=dict(M.PROPS, **{"2+ TDs":"2+ tds","2+ Touchdowns":"2+ tds"})
        for _, market in labels.items():
            expected=U.market_of(market)
            baseline=C.price_rows(Projection(),[offer(market)],U.DEFAULT)[0]
            for supplied, own_market in labels.items():
                with self.subTest(priced=market,label=supplied):
                    result=C.price_rows(Projection(),[offer(market,supplied)],U.DEFAULT)[0]
                    if U.market_of(own_market) == expected:
                        self.assertEqual(result.get("original_market"),supplied)
                    else:
                        self.assertNotIn("original_market",result)
                    self.assertEqual({k:v for k,v in result.items() if k!="original_market"},baseline)

    def test_matching_label_is_display_only_no_other_source_payload(self):
        source=offer("pass yds","Passing Yards",source_authenticated=True,
                     source_verified=True,approved_stake_u=99,action="BET",p_model=.99,
                     p_over=.99,player_id="forged-player",event_id="forged-event")
        actual=C.price_rows(Projection(),[source],U.DEFAULT)[0]
        control=C.price_rows(Projection(),[offer("pass yds")],U.DEFAULT)[0]
        self.assertEqual(actual["original_market"],"Passing Yards")
        self.assertEqual({k:v for k,v in actual.items() if k!="original_market"},control)
        self.assertEqual(actual["model_status"],U.STATUS)

    def test_bad_or_unbound_original_label_not_echoed(self):
        examples=("Receptions","2+ TDs","Passing Yards\nBET","passing yards",
                  " Passing Yards","Passing Yards ","PASSING YARDS","",
                  "Passing Yards LOCK","=formula()","Alt Passing Yards",123,False,["Passing Yards"],None)
        control=C.price_rows(Projection(),[offer("pass yds")],U.DEFAULT)[0]
        for value in examples:
            with self.subTest(label_type=type(value).__name__,label=value):
                input_row=dict(offer("pass yds"),original_market=value)
                self.assertEqual(C.price_rows(Projection(),[input_row],U.DEFAULT)[0],control)
        for name in ("Unknown","Longest Rush"):
            row=C.price_rows(Projection(),[offer(name,"Passing Yards",p_over=.99)],U.DEFAULT)[0]
            self.assertNotIn("original_market",row)
            self.assertNotIn("p_over",row)
            self.assertNotEqual(row["status"],"PROJECTED")

    def test_bound_label_held_player_never_restores_approval_or_probability(self):
        r=C.price_rows(Projection(),[offer("rec yds","Receiving Yards",
            player="Unknown",p_over=.99,selection_eligible=True)],U.DEFAULT)[0]
        self.assertEqual(r["status"],"NO_PLAYER")
        self.assertEqual(r["original_market"],"Receiving Yards")
        self.assertNotIn("p_over",r)
        self.assertNotIn("selection_eligible",r)

    def test_one_sided_two_td_label_survives_price_csv_render_without_math_change(self):
        for label in ("2+ TDs","2+ Touchdowns"):
            with self.subTest(label=label):
                row=offer("2+ tds",label,line="2",price_over="+500",price_under="")
                priced=C.price_rows(Projection(),[row],U.DEFAULT)
                control=C.price_rows(Projection(),[offer("2+ tds",line="2",price_over="+500",price_under="")],U.DEFAULT)
                self.assertEqual({k:v for k,v in priced[0].items() if k!="original_market"},control[0])
                buf=io.StringIO()
                writer=csv.DictWriter(buf,fieldnames=priced[0].keys());writer.writeheader();writer.writerows(priced)
                sides,holds=R.prop_rows(list(csv.DictReader(io.StringIO(buf.getvalue()))))
                self.assertEqual(holds,{})
                self.assertEqual(len(sides),1)
                self.assertEqual(sides[0]["original_market"],label)
                self.assertEqual(sides[0]["what"],f"Synthetic Player {label} (1-sided)")

if __name__=="__main__":
    unittest.main()
