"""#565 ChatGPT gate (#57, 2026-11-30 01:38 UTC): the runner/chronological entry point fails closed.

``price_props_for_decision`` is the call the runner (cfb_run_it) and chronological replay must use.
It always requires a decision cutoff (no opt-out): a missing cutoff withholds every quote as
DECISION_CUTOFF_MISSING. ``price_props_independent`` keeps its diagnostic default unchanged.
Synthetic fixtures only; not model validation. PAPER / 0u / NON_COUNTED.
"""
import inspect, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_prop_independent as P
from test_cfb_prop_independence import _ctx, _proj, _prop
from test_cfb_prop_decision_cutoff import _proj_cut, _reasons


class RunnerEntryFailsClosed(unittest.TestCase):
    def test_missing_cutoff_withholds_everything(self):
        res = P.price_props_for_decision(_proj(), _ctx(), [_prop(), _prop(line=60.5)])
        self.assertEqual(res["rows"], [])
        self.assertEqual(set(_reasons(res)), {"DECISION_CUTOFF_MISSING"})

    def test_no_opt_out_parameter(self):
        params = inspect.signature(P.price_props_for_decision).parameters
        self.assertNotIn("require_decision_cutoff", params)
        with self.assertRaises(TypeError):
            P.price_props_for_decision(_proj(), _ctx(), [_prop()], require_decision_cutoff=False)

    def test_cutoff_present_matches_required_mode(self):
        for how in ("game", "kwarg"):
            with self.subTest(how=how):
                if how == "game":
                    args, kw = (_proj_cut("2026-11-07T15:30:00Z"), _ctx(), [_prop()]), {}
                else:
                    args, kw = (_proj(), _ctx(), [_prop()]), {"decision_cutoff_utc": "2026-11-07T15:30:00Z"}
                a = P.price_props_for_decision(*args, **kw)
                b = P.price_props_independent(*args, require_decision_cutoff=True, **kw)
                self.assertEqual(len(a["rows"]), 1)
                self.assertEqual(a, b)

    def test_postdecision_and_postkickoff_still_withheld(self):
        a = P.price_props_for_decision(_proj_cut("2026-11-07T14:00:00Z"), _ctx(), [_prop()])
        b = P.price_props_for_decision(_proj_cut("2026-11-07T21:00:00Z"), _ctx(), [_prop()])
        self.assertEqual(_reasons(a), ["POSTDECISION_QUOTE"])
        self.assertEqual(_reasons(b), ["DECISION_CUTOFF_NOT_PREKICKOFF"])

    def test_diagnostic_default_unchanged(self):
        self.assertEqual(len(P.price_props_independent(_proj(), _ctx(), [_prop()])["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
