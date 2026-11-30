"""#565 ChatGPT review (#57, 2026-11-29 23:37 UTC): the decision cutoff fails closed.

(1) A cutoff at or after kickoff is not a pregame decision -> every quote withheld
    (DECISION_CUTOFF_NOT_PREKICKOFF).
(2) The ``decision_cutoff_utc`` kwarg may only tighten a cutoff declared on ``proj["game"]``;
    a later override never relaxes it (the earlier cutoff wins). An invalid value on either side
    withholds everything.
(3) ``require_decision_cutoff=True`` (runner / chronological evaluation mode) withholds every
    quote when no cutoff is supplied (DECISION_CUTOFF_MISSING).
Synthetic fixtures only; not model validation. PAPER / 0u / NON_COUNTED.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_prop_independent as P
from test_cfb_prop_independence import _ctx, _proj, _prop
from test_cfb_prop_decision_cutoff import _proj_cut, _reasons

# fixture: quote captured 15:00Z, kickoff 20:00Z


class CutoffMustPrecedeKickoff(unittest.TestCase):
    def test_cutoff_at_or_after_kickoff_withholds_everything(self):
        for cut in ("2026-11-07T20:00:00Z", "2026-11-07T15:00:00-05:00", "2026-11-08T01:00:00Z"):
            for how in ("game", "kwarg"):
                with self.subTest(cut=cut, how=how):
                    if how == "game":
                        res = P.price_props_independent(_proj_cut(cut), _ctx(), [_prop(), _prop(line=60.5)])
                    else:
                        res = P.price_props_independent(_proj(), _ctx(), [_prop(), _prop(line=60.5)],
                                                        decision_cutoff_utc=cut)
                    self.assertEqual(res["rows"], [])
                    self.assertEqual(set(_reasons(res)), {"DECISION_CUTOFF_NOT_PREKICKOFF"})

    def test_cutoff_just_before_kickoff_admits(self):
        res = P.price_props_independent(_proj_cut("2026-11-07T19:59:59Z"), _ctx(), [_prop()])
        self.assertEqual(len(res["rows"]), 1)


class OverrideCannotRelax(unittest.TestCase):
    def test_later_override_does_not_relax_declared_cutoff(self):
        # declared 14:00Z (quote at 15:00Z is post-decision); override 19:00Z must not readmit it
        res = P.price_props_independent(_proj_cut("2026-11-07T14:00:00Z"), _ctx(), [_prop()],
                                        decision_cutoff_utc="2026-11-07T19:00:00Z")
        self.assertEqual((res["rows"], _reasons(res)), ([], ["POSTDECISION_QUOTE"]))

    def test_earlier_override_tightens_declared_cutoff(self):
        res = P.price_props_independent(_proj_cut("2026-11-07T19:00:00Z"), _ctx(), [_prop()],
                                        decision_cutoff_utc="2026-11-07T14:00:00Z")
        self.assertEqual((res["rows"], _reasons(res)), ([], ["POSTDECISION_QUOTE"]))

    def test_invalid_override_with_valid_declared_withholds_everything(self):
        for bad in ("garbage", "2026-11-07T14:00:00", 5):
            with self.subTest(bad=repr(bad)):
                res = P.price_props_independent(_proj_cut("2026-11-07T19:00:00Z"), _ctx(), [_prop()],
                                                decision_cutoff_utc=bad)
                self.assertEqual((res["rows"], _reasons(res)), ([], ["DECISION_CUTOFF_INVALID"]))


class RequiredCutoff(unittest.TestCase):
    def test_missing_cutoff_withheld_when_required(self):
        res = P.price_props_independent(_proj(), _ctx(), [_prop(), _prop(line=60.5)],
                                        require_decision_cutoff=True)
        self.assertEqual(res["rows"], [])
        self.assertEqual(set(_reasons(res)), {"DECISION_CUTOFF_MISSING"})

    def test_required_cutoff_present_admits(self):
        for how in ("game", "kwarg"):
            with self.subTest(how=how):
                if how == "game":
                    res = P.price_props_independent(_proj_cut("2026-11-07T15:30:00Z"), _ctx(), [_prop()],
                                                    require_decision_cutoff=True)
                else:
                    res = P.price_props_independent(_proj(), _ctx(), [_prop()], require_decision_cutoff=True,
                                                    decision_cutoff_utc="2026-11-07T15:30:00Z")
                self.assertEqual(len(res["rows"]), 1)

    def test_required_mode_still_rejects_postdecision_and_postkickoff_cutoff(self):
        a = P.price_props_independent(_proj_cut("2026-11-07T14:00:00Z"), _ctx(), [_prop()],
                                      require_decision_cutoff=True)
        b = P.price_props_independent(_proj_cut("2026-11-07T21:00:00Z"), _ctx(), [_prop()],
                                      require_decision_cutoff=True)
        self.assertEqual(_reasons(a), ["POSTDECISION_QUOTE"])
        self.assertEqual(_reasons(b), ["DECISION_CUTOFF_NOT_PREKICKOFF"])

    def test_global_cutoff_rejection_does_not_change_frozen_digest(self):
        good = P.price_props_independent(_proj(), _ctx(), [_prop()])["distribution_set_sha256"]
        bad = P.price_props_independent(_proj(), _ctx(), [_prop()], require_decision_cutoff=True)
        self.assertEqual(bad["distribution_set_sha256"], good)


if __name__ == "__main__":
    unittest.main()
