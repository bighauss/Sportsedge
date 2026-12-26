"""OddsPapi converter: Dot's second review of #860 (#687 8098737701), reproduced independently. PAPER / 0u."""
import copy, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oddspapi_dk_csv as C  # noqa: E402
from test_oddspapi_dk_csv import BASE, CAT, FIX, T, odds  # noqa: E402


def run(markets=BASE, cat=CAT, fix=FIX, **dk):
    return C.fixture_rows(odds(markets, **dk), cat, fix, T)


def held(rep, mid):
    return any(s.startswith(f"MARKET_HELD {mid} ") for _, s in rep)


class Review2(unittest.TestCase):
    def test_mainline_none_or_one_holds(self):
        for v in (None, 1, 0):
            m = copy.deepcopy(BASE)
            for o in m["2"]["outcomes"].values():
                o["players"]["0"]["mainLine"] = v
            r, rep = run(m)
            self.assertTrue(held(rep, "2"), v)
            self.assertFalse(any(x["market"] in ("Total", "Alt Total") for x in r), v)

    def test_negative_total_boolean_or_huge_handicap_holds_only_that_market(self):
        for bad in (-54.5, True, 10 ** 400):
            cat = copy.deepcopy(CAT); cat[2]["handicap"] = bad
            r, rep = run(cat=cat)
            self.assertTrue(held(rep, "2"), bad)
            self.assertTrue(any(x["market"] == "Spread" for x in r), bad)   # other markets still convert

    def test_embedded_plus_price_holds(self):
        m = copy.deepcopy(BASE); m["3"]["outcomes"]["31"]["players"]["0"]["priceAmerican"] = "1+10"
        self.assertTrue(held(run(m)[1], "3"))

    def test_string_false_bookmaker_or_market_active_does_not_price(self):
        r, rep = run(bookmakerIsActive="false")
        self.assertEqual(r, [])
        m = copy.deepcopy(BASE); m["2"]["marketActive"] = "false"
        r, rep = run(m)
        self.assertTrue(held(rep, "2"))
        self.assertFalse(any(x["market"] == "Total" for x in r))

    def test_missing_fixture_id_cannot_match_a_fixture_without_one(self):
        o = odds(BASE); o.pop("fixtureId")
        fix = [dict(FIX[0])]; fix[0].pop("fixtureId")
        with self.assertRaises(C.ConvertError):
            C.fixture_rows(o, CAT, fix, T)

    def test_extra_draw_side_on_moneyline_holds(self):
        cat = copy.deepcopy(CAT); cat[3]["outcomes"].append({"outcomeId": 33, "outcomeName": "X"})
        r, rep = run(cat=cat)
        self.assertTrue(held(rep, "3"))
        self.assertFalse(any(x["market"] == "Moneyline" for x in r))


if __name__ == "__main__":
    unittest.main()
