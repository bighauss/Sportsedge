import unittest
from research.nfl_usage_props.shared_board_intake import normalize_capture

FIXTURE={"game_id":"2026_14_BUF_GB","home":"GB","away":"BUF"}
ROSTER={"GB":{"00-0000001":("Josh Jacobs","RB")},"BUF":{"00-0000002":("James Cook","RB")}}
def row(market, **kw):
    return dict(game="BUF @ GB",market=market,over_price="-110",under_price="-110",line="3",
                book="DK",**kw)

class Intake(unittest.TestCase):
    def test_preserve_all_rows_and_identity(self):
        r=normalize_capture([row("Spread"),row("Alt Spread")|{"line":"4"},row("Rushing Attempts",player="Josh Jacobs",team="GB"),
                             row("First TD",player="James Cook",team="BUF")],
                            fixture=FIXTURE,roster=ROSTER)
        self.assertEqual(len(r["games"]),2)
        self.assertEqual(r["props"][0]["player_gsis_id"],"00-0000001")
        self.assertEqual(r["props"][0]["source_index"],2)
        self.assertEqual(r["held"][0]["source_index"],3)
        self.assertEqual(r["attempted"],4)

    def test_wrong_fixture_period_and_ambiguous_player_hold(self):
        roster={"GB":{"00-0000001":("Josh Jacobs","RB"),"00-0000003":("Josh Jacobs","RB")},"BUF":{}}
        rows=[row("Spread")|{"game":"CHI @ GB"}, row("Total",period="1H"),
              row("Rushing Attempts",player="Josh Jacobs",team="GB")]
        r=normalize_capture(rows,fixture=FIXTURE,roster=roster)
        self.assertEqual([x["reason"] for x in r["held"]],
                         ["FIXTURE_MISMATCH","PERIOD_UNSUPPORTED_BY_CAPTURE_CONVERTER","PLAYER_ID_AMBIGUOUS"])

    def test_book_and_duplicate_main_spread_hold(self):
        r=normalize_capture([row("Spread"),row("Spread"),row("Alt Spread"),
                             row("Total")|{"book":"MGM"}],fixture=FIXTURE,roster=ROSTER)
        self.assertEqual(len(r["games"]),0)
        self.assertEqual(len(r["held"]),4)

    def test_decimal_duplicate_identity_is_held(self):
        r=normalize_capture([row("Total"),row("Total")|{"line":"3.00"}],fixture=FIXTURE,roster=ROSTER)
        self.assertEqual(len(r["games"]),0)
        self.assertEqual([x["reason"] for x in r["held"]],["DUPLICATE_MARKET_IDENTITY"]*2)
