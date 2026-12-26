"""Synthetic eval sample and clustered-power integrity regression tests."""
import csv, tempfile, pathlib, unittest
import harness as H

def record(**changes):
    x=dict(event_id="g1",date="2026-11-10",sport="CBB",period="FG",market="spread",
           selection="home",line="-3.5",model_p=".6",push_p="0",price="100",opp_price="-110",outcome="W")
    x.update(changes)
    return x

def load(rows):
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"input.csv"
        f=list(dict.fromkeys(k for r in rows for k in r))
        with p.open("w",newline="") as out:
            w=csv.DictWriter(out,fieldnames=f);w.writeheader();w.writerows(rows)
        return H.load(p)

class HarnessIntegrity(unittest.TestCase):
    def test_alias_duplicate_rejected_even_if_one_bad(self):
        a=record(model_p="NaN")
        b=record(event_id="g1 ",market="Spreads",selection=" HOME ",line="-3.50")
        with self.assertRaisesRegex(ValueError,"DUPLICATE_SELECTION_ROWS"):
            load([a,b])
    def test_sport_and_period_identity_distinct(self):
        rows,_=load([record(),record(sport="NFL"),record(period="1H")])
        self.assertEqual(len(rows),3)
        result=H.run(rows,reps=20)
        self.assertEqual(result["paired_brier_model_minus_market"]["blocks"],2)
    def test_missing_push_mass_no_fake_ev(self):
        rows,rejected=load([record(line="-3",push_p=""),record(event_id="g2",sport="NFL",market="ML",line="",push_p="")])
        self.assertEqual(rows,[])
        self.assertEqual(rejected.get("MISSING_PUSH_PROBABILITY"),2)
    def test_brier_endpoints_not_clipped(self):
        rows,_=load([record(model_p="0",outcome="W"),record(event_id="g2",model_p="1",outcome="L")])
        self.assertEqual(H.run(rows,reps=20)["model"]["brier"],1.0)
    def test_unequal_cluster_size_reduces_effective_n(self):
        # Perfect within-event correlation: 9 winning selections in one
        # event and 1 losing selection in another. Kish bound 100/82.
        rows,_=load([record(selection=f"s{i}") for i in range(9)]+[record(event_id="g2",outcome="L")])
        report=H.mde(rows,lambda x:x.event)
        self.assertAlmostEqual(report["n_effective"],100/82)
        self.assertEqual(report["blocks"],2)
    def test_zero_return_variance_not_zero_mde_claim(self):
        rows,_=load([record(),record(event_id="g2")])
        report=H.mde(rows,lambda x:x.event)
        self.assertIsNone(report["mde_roi"])
        self.assertEqual(report["state"],"INSUFFICIENT_RETURN_VARIATION")
    def test_no_qualifying_rows_not_powered_by_nonqualifiers(self):
        rows,_=load([record(model_p=".3"),record(event_id="g2",model_p=".3",outcome="L")])
        out=H.run(rows,reps=20)
        self.assertEqual(out["flat_stake_ev_gt_threshold"]["n"],0)
        self.assertEqual(out["power"]["n"],0)
        self.assertEqual(out["power"]["state"],"NO_QUALIFYING_ROWS")
