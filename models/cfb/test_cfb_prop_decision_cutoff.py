"""#565 ChatGPT review (#57, 2026-11-29 22:33 UTC): decision cutoff + chronological capture time.

(1) A declared forecast ``decision_cutoff_utc`` withholds quotes captured after it
    (POSTDECISION_QUOTE); an unparseable cutoff withholds every quote (DECISION_CUTOFF_INVALID).
(2) The priced row's ``captured_utc`` is the chronologically earliest capture, normalized to UTC,
    not the lexicographic min of ISO strings with differing offsets.
Synthetic fixtures only; not model validation. PAPER / 0u / NON_COUNTED.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_prop_independent as P
from test_cfb_prop_independence import GAME, _ctx, _proj, _prop


def _reasons(res):
    return [w["reason"] for w in res["withheld"]]


def _proj_cut(cut):
    pr = _proj()
    g = dict(pr["game"]); g["decision_cutoff_utc"] = cut
    pr = dict(pr); pr["game"] = g
    return pr


class DecisionCutoff(unittest.TestCase):
    def test_no_cutoff_unchanged(self):
        self.assertEqual(len(P.price_props_independent(_proj(), _ctx(), [_prop()])["rows"]), 1)

    def test_quote_after_cutoff_before_kickoff_withheld(self):
        # captured 15:00Z, kickoff 20:00Z; decision at 14:00Z -> quote is from the future of the forecast
        for how in ("game", "kwarg"):
            with self.subTest(how=how):
                if how == "game":
                    res = P.price_props_independent(_proj_cut("2026-11-07T14:00:00Z"), _ctx(), [_prop()])
                else:
                    res = P.price_props_independent(_proj(), _ctx(), [_prop()],
                                                    decision_cutoff_utc="2026-11-07T14:00:00Z")
                self.assertEqual((res["rows"], _reasons(res)), ([], ["POSTDECISION_QUOTE"]))

    def test_quote_at_or_before_cutoff_admitted(self):
        for cut in ("2026-11-07T15:00:00Z", "2026-11-07T10:00:00-05:00", "2026-11-07T19:00:00Z"):
            with self.subTest(cut=cut):
                self.assertEqual(len(P.price_props_independent(_proj_cut(cut), _ctx(), [_prop()])["rows"]), 1)

    def test_invalid_cutoff_withholds_everything(self):
        for cut in ("", "garbage", "2026-11-07T14:00:00", 1700000000, ["2026-11-07T14:00:00Z"]):
            with self.subTest(cut=repr(cut)):
                res = P.price_props_independent(_proj_cut(cut), _ctx(), [_prop(), _prop(line=60.5)])
                self.assertEqual(res["rows"], [])
                self.assertEqual(set(_reasons(res)), {"DECISION_CUTOFF_INVALID"})

    def test_postdecision_quote_does_not_taint_admitted_one(self):
        late = _prop(over=-200, under=160, captured_utc="2026-11-07T16:00:00Z")
        for order in ((_prop(), late), (late, _prop())):
            with self.subTest(first=order[0]["captured_utc"]):
                res = P.price_props_independent(_proj_cut("2026-11-07T15:30:00Z"), _ctx(), list(order))
                self.assertEqual(len(res["rows"]), 1)
                self.assertEqual(res["rows"][0]["over_odds"], _prop()["overOdds"])
                self.assertEqual(_reasons(res), ["POSTDECISION_QUOTE"])


class ChronologicalCapture(unittest.TestCase):
    def test_earliest_capture_by_time_not_string(self):
        # 10:30-05:00 == 15:30Z (later); 15:10Z is earlier but sorts after "...10:30-05:00" lexically
        a = _prop(captured_utc="2026-11-07T10:30:00-05:00")
        b = _prop(captured_utc="2026-11-07T15:10:00Z")
        for order in ((a, b), (b, a)):
            with self.subTest(first=order[0]["captured_utc"]):
                res = P.price_props_independent(_proj(), _ctx(), list(order))
                self.assertEqual(len(res["rows"]), 1)
                self.assertEqual(res["rows"][0]["captured_utc"], "2026-11-07T15:10:00+00:00")

    def test_offset_capture_emitted_as_utc(self):
        res = P.price_props_independent(_proj(), _ctx(), [_prop(captured_utc="2026-11-07T09:00:00-05:00")])
        self.assertEqual(res["rows"][0]["captured_utc"], "2026-11-07T14:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
