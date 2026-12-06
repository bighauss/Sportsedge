"""EV-doubt diagnostic tests (A3). Synthetic rows only."""
import csv, json, tempfile, unittest
from pathlib import Path

import ev_doubt as D
import test_c1_calibration as T                               # fixture helpers (module import: no duplicate tests)


class EvDoubt(unittest.TestCase):
    def test_threshold_recomputed_not_trusted(self):
        self.assertTrue(D.ev_doubt(dict(model_p=0.369, price=259, ev=-1)))         # NAU ML +259: EV +32%
        self.assertFalse(D.ev_doubt(dict(model_p=0.632, price=-166, ev=0.9)))      # Colorado ML -166: EV +1.3%
        self.assertTrue(D.ev_doubt(dict(model_p=0.55, price=100)))                 # exactly +10%: flagged
        self.assertFalse(D.ev_doubt(dict(model_p=0.5499, price=100)))

    def test_directional_stack(self):
        rows = [dict(sport="CBB", game="ISU @ UT", pick="Under 152.5"), dict(sport="CBB", game="ISU @ UT", pick="Utah Tech Under 78.5"),
                dict(sport="CBB", game="ISU @ UT", pick="1H Under 72.5"), dict(sport="CBB", game="X @ Y", pick="Over 140.5"),
                dict(sport="CBB", game="X @ Y", pick="Y -3.5"), dict(sport="CBB", game="X @ Y", pick="Overton ML")]
        self.assertEqual(D.stacks(rows), {0, 1, 2})

    def test_annotate_counts(self):
        d = Path(tempfile.mkdtemp()); f = d / "picks.csv"
        f.write_text("sport,game,pick,price,model_p\nCBB,A @ B,Under 150.5,-106,0.643\nCBB,A @ B,B Under 75.5,-125,0.66\n"
                     "CBB,C @ D,D -3.5,-110,0.53\nCBB,C @ D,bad,abc,0.5\n")
        cnt = D.annotate(type("A", (), dict(card=str(f), out=str(d / "o.csv")))())
        self.assertEqual(dict(cnt), {"EV_GE_10PCT": 2, "DIRECTIONAL_STACK": 2, "NONE": 1, "UNPRICEABLE": 1})
        self.assertEqual([r["doubt_flags"] for r in csv.DictReader(open(d / "o.csv"))],
                         ["EV_GE_10PCT;DIRECTIONAL_STACK", "EV_GE_10PCT;DIRECTIONAL_STACK", "", "UNPRICEABLE"])


class ScorerA3(unittest.TestCase):
    def test_ev_doubt_block_in_scorer(self):
        h = T.C1("test_params_pinned"); h.setUp()                      # reuse the C1 fixture helpers only
        s = h.slate([h.r("E1", "2026-12-06T19:00Z", price=259, mp=0.369, y=0.0),
                     h.r("E2", "2026-12-06T19:00Z", price=-166, mp=0.632, y=1.0)],
                       T.rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))
        o = h.score([s])["ev_doubt_test"]
        self.assertEqual(o["status"], "DIAGNOSTIC_NOT_ADOPTED")
        a = o["all_rows_including_unverified"]
        self.assertEqual((a["EV_DOUBT"]["n"], a["NOT_EV_DOUBT"]["n"]), (1, 1))
        self.assertAlmostEqual(a["EV_DOUBT_won_minus_model"]["value"], -0.369, places=4)
        self.assertEqual(o["primary_sha_verified"]["EV_DOUBT"], dict(n=0))
        self.assertFalse(o["stop"]["reached"])
        json.dumps(o)


if __name__ == "__main__":
    unittest.main()
