"""OddsPapi DK converter: identity, flag and price guards (Dot's Dec 26 audit, independently reproduced).
PAPER / 0u. Synthetic only."""
import copy, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oddspapi_dk_csv as C  # noqa: E402
from test_oddspapi_dk_csv import BASE, CAT, FIX, T, odds, q  # noqa: E402


def rows(markets=BASE, cat=CAT, fix=FIX):
    return C.fixture_rows(odds(markets), cat, fix, T)


def held(rep, mid):
    return any(s.startswith(f"MARKET_HELD {mid} ") for _, s in rep)


class Identity(unittest.TestCase):
    def test_two_different_active_quotes_for_one_outcome_hold_the_market(self):
        m = copy.deepcopy(BASE)
        m["2"]["outcomes"]["21"]["players"]["1"] = dict(m["2"]["outcomes"]["21"]["players"]["0"], priceAmerican="-120")
        r, rep = rows(m)
        self.assertFalse(any(x["market"] == "Total" for x in r))
        self.assertTrue(held(rep, "2"))

    def test_identical_duplicate_quote_is_kept(self):
        m = copy.deepcopy(BASE)
        m["2"]["outcomes"]["21"]["players"]["1"] = dict(m["2"]["outcomes"]["21"]["players"]["0"])
        r, rep = rows(m)
        self.assertTrue(any(x["market"] == "Total" for x in r))

    def test_catalog_outcome_id_conflict_or_repeated_name_holds(self):
        for outs in ([{"outcomeId": 21, "outcomeName": "Over"}, {"outcomeId": 21, "outcomeName": "Under"},
                      {"outcomeId": 22, "outcomeName": "Under"}],
                     [{"outcomeId": 21, "outcomeName": "Over"}, {"outcomeId": 22, "outcomeName": "Over"}]):
            cat = copy.deepcopy(CAT); cat[2]["outcomes"] = outs
            r, rep = rows(cat=cat)
            self.assertTrue(held(rep, "2"), outs)
            self.assertFalse(any(x["market"] == "Total" for x in r))

    def test_unknown_outcome_id_holds(self):
        m = copy.deepcopy(BASE); m["2"]["outcomes"]["29"] = q(-110)
        self.assertTrue(held(rows(m)[1], "2"))

    def test_string_booleans_hold(self):
        for flag in ("active", "mainLine"):
            m = copy.deepcopy(BASE); m["2"]["outcomes"]["22"]["players"]["0"][flag] = "false"
            r, rep = rows(m)
            self.assertTrue(held(rep, "2"), flag)

    def test_invalid_american_prices_hold(self):
        for bad in ("0", "50", "-99", "abc", "1e3x"):
            m = copy.deepcopy(BASE); m["3"]["outcomes"]["31"]["players"]["0"]["priceAmerican"] = bad
            r, rep = rows(m)
            self.assertTrue(held(rep, "3"), bad)
            self.assertFalse(any(x["market"] == "Moneyline" for x in r))

    def test_nonfinite_or_off_grid_handicap_holds(self):
        for bad in (float("nan"), float("inf"), 54.25):
            cat = copy.deepcopy(CAT); cat[2]["handicap"] = bad
            self.assertTrue(held(rows(cat=cat)[1], "2"), bad)

    def test_missing_or_self_matched_fixture_identity_refused(self):
        for p1, p2 in ((None, "Cincinnati"), ("  ", "Cincinnati"), ("Indianapolis", " indianapolis ")):
            fix = [dict(FIX[0], participant1ShortName=p1, participant2ShortName=p2)]
            with self.assertRaises(C.ConvertError):
                rows(fix=fix)


if __name__ == "__main__":
    unittest.main()
