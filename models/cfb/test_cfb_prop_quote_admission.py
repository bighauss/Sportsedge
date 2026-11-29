"""#565 ChatGPT re-review (#57, 2026-11-29 21:32 UTC): verified DK-only pregame quote admission.

price_props_independent must admit a quote only when it names DraftKings and carries a parseable,
timezone-aware ``captured_utc`` strictly before the game's ``kickoff_utc``. Synthetic fixtures only;
not model validation. PAPER / 0u / NON_COUNTED.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sportsedge_cfb_model as M
import cfb_prop_independent as P
from test_cfb_prop_independence import GAME, _ctx, _proj, _prop


def _reasons(res):
    return [w["reason"] for w in res["withheld"]]


class QuoteAdmission(unittest.TestCase):
    def test_baseline_dk_pregame_priced(self):
        res = P.price_props_independent(_proj(), _ctx(), [_prop()])
        self.assertEqual(len(res["rows"]), 1)
        self.assertEqual(res["rows"][0]["book"], "draftkings")
        self.assertEqual(res["rows"][0]["captured_utc"], "2026-11-07T15:00:00+00:00")

    def test_missing_or_non_dk_book_withheld(self):
        for kw in ({"book": None}, {"book": ""}, {"book": "FanDuel"}, {"book": ["DraftKings"]},
                   {"book": 7}):
            with self.subTest(**{"case": repr(kw)}):
                res = P.price_props_independent(_proj(), _ctx(), [_prop(**kw)])
                self.assertEqual(res["rows"], [])
                self.assertEqual(_reasons(res), ["NON_DK_OR_MISSING_BOOK"])
        d = _prop(); d.pop("book")
        res = P.price_props_independent(_proj(), _ctx(), [d])
        self.assertEqual((res["rows"], _reasons(res)), ([], ["NON_DK_OR_MISSING_BOOK"]))

    def test_dk_spelling_variants_admitted(self):
        for b in ("draftkings", " DraftKings ", "DRAFTKINGS"):
            with self.subTest(book=b):
                self.assertEqual(len(P.price_props_independent(_proj(), _ctx(), [_prop(book=b)])["rows"]), 1)

    def test_missing_naive_or_garbage_timestamp_withheld(self):
        for ts in (None, "", "yesterday", "2026-11-07T15:00:00", 1730991600, ["2026-11-07T15:00:00Z"]):
            with self.subTest(ts=repr(ts)):
                res = P.price_props_independent(_proj(), _ctx(), [_prop(captured_utc=ts)])
                self.assertEqual((res["rows"], _reasons(res)), ([], ["MISSING_OR_INVALID_QUOTE_TIMESTAMP"]))

    def test_at_or_after_kickoff_withheld(self):
        for ts in ("2026-11-07T20:00:00Z", "2026-11-07T20:00:01Z", "2026-11-07T15:00:00-05:00"):
            with self.subTest(ts=ts):
                res = P.price_props_independent(_proj(), _ctx(), [_prop(captured_utc=ts)])
                self.assertEqual((res["rows"], _reasons(res)), ([], ["POSTKICKOFF_QUOTE"]))

    def test_offset_timestamp_before_kickoff_admitted(self):
        res = P.price_props_independent(_proj(), _ctx(), [_prop(captured_utc="2026-11-07T14:59:59-05:00")])
        self.assertEqual(len(res["rows"]), 1)

    def test_missing_or_bad_kickoff_withholds_every_quote(self):
        ctx = _ctx()
        for ko in (None, "", "TBD", "2026-11-07T20:00:00"):
            with self.subTest(ko=repr(ko)):
                g = dict(GAME); g["kickoff_utc"] = ko
                res = P.price_props_independent(M.run_game(g, ctx), ctx, [_prop(), _prop(285.5)])
                self.assertEqual(res["rows"], [])
                self.assertEqual(_reasons(res), ["KICKOFF_UNVERIFIED"] * 2)

    def test_unadmitted_quote_does_not_change_admitted_pricing(self):
        ctx, proj = _ctx(), _proj()
        base = P.price_props_independent(proj, ctx, [_prop()])
        for extra in (_prop(over=-200, under=160, book="FanDuel"),
                      _prop(over=-200, under=160, captured_utc="2026-11-07T21:00:00Z")):
            with self.subTest(extra=extra["book"] + extra["captured_utc"]):
                for order in ([_prop(), extra], [extra, _prop()]):
                    res = P.price_props_independent(proj, ctx, order)
                    self.assertEqual(res["rows"], base["rows"])
                    self.assertEqual(res["distribution_set_sha256"], base["distribution_set_sha256"])


if __name__ == "__main__":
    unittest.main()
