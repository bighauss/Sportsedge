import csv, datetime as dt, io, json, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oddspapi_dk_csv as C  # noqa: E402

UTC = dt.timezone.utc
CAT = {
    1: {"marketId": 1, "marketType": "spreads", "period": "result", "handicap": 9.5, "playerProp": False,
        "outcomes": [{"outcomeId": 11, "outcomeName": "1"}, {"outcomeId": 12, "outcomeName": "2"}]},
    2: {"marketId": 2, "marketType": "totals", "period": "result", "handicap": 54.5, "playerProp": False,
        "outcomes": [{"outcomeId": 21, "outcomeName": "Over"}, {"outcomeId": 22, "outcomeName": "Under"}]},
    3: {"marketId": 3, "marketType": "moneyline", "period": "result", "handicap": 0.0, "playerProp": False,
        "outcomes": [{"outcomeId": 31, "outcomeName": "1"}, {"outcomeId": 32, "outcomeName": "2"}]},
    4: {"marketId": 4, "marketType": "spreads", "period": "result", "handicap": -9.5, "playerProp": False,
        "outcomes": [{"outcomeId": 41, "outcomeName": "1"}, {"outcomeId": 42, "outcomeName": "2"}]},
    5: {"marketId": 5, "marketType": "teamtotals-team2", "period": "result", "handicap": 32.5, "playerProp": False,
        "outcomes": [{"outcomeId": 51, "outcomeName": "Over"}, {"outcomeId": 52, "outcomeName": "Under"}]},
    6: {"marketId": 6, "marketType": "racetopoints", "period": "result", "handicap": 10.0, "playerProp": False,
        "outcomes": [{"outcomeId": 61, "outcomeName": "1"}, {"outcomeId": 62, "outcomeName": "2"}]},
}
FIX = [{"fixtureId": "F1", "participant1ShortName": "Indianapolis", "participant2ShortName": "Cincinnati"}]
T = dt.datetime(2026, 12, 26, 14, 15, 19, tzinfo=UTC)


def q(price, main=True, active=True):
    return {"players": {"0": {"active": active, "priceAmerican": str(price), "mainLine": main, "playerName": None}}}


def odds(markets, **dk):
    d = {"bookmakerIsActive": True, "suspended": False, "markets": markets}
    d.update(dk)
    return {"fixtureId": "F1", "bookmakerOdds": {"draftkings": d}}


BASE = {
    "1": {"outcomes": {"11": q(-112), "12": q(-107)}},
    "2": {"outcomes": {"21": q(-106), "22": q(-113)}},
    "3": {"outcomes": {"31": q(358), "32": q(-461)}},
    "4": {"outcomes": {"41": q(1000, False), "42": q(-4762, False)}},
    "5": {"outcomes": {"51": q(-110), "52": q(-115)}},
    "6": {"outcomes": {"61": q(-120), "62": q(100)}},
}


class Rows(unittest.TestCase):
    def rows(self, markets=BASE, **dk):
        return C.fixture_rows(odds(markets, **dk), CAT, FIX, T)

    def test_muse_conventions_home_is_participant1(self):
        rows, rep = self.rows()
        by = {(r["market"], r["team"], r["line"]): r for r in rows}
        sp = by[("Spread", "", "+9.5")]
        self.assertEqual((sp["game"], sp["over_price"], sp["under_price"]), ("Cincinnati @ Indianapolis", "-112", "-107"))
        self.assertEqual((by[("Moneyline", "", "")]["over_price"], by[("Moneyline", "", "")]["under_price"]), ("358", "-461"))
        self.assertEqual(by[("Team Total", "Cincinnati", "+32.5")]["over_price"], "-110")
        self.assertEqual(by[("Alt Spread", "", "-9.5")]["over_price"], "1000")
        # 14:15:19Z is 8:15:19 CT: rounded UP to the minute, so the intake never reads it as earlier (Dot, Dec 26)
        self.assertEqual(sp["capture_time_ct"], "8:16 AM")
        self.assertNotIn("racetopoints", json.dumps(rows))  # outside the owner pricing scope

    def test_one_sided_or_inactive_quote_is_left_out(self):
        m = dict(BASE, **{"2": {"outcomes": {"21": q(-106), "22": q(-113, active=False)}}})
        rows, _ = self.rows(m)
        self.assertFalse([r for r in rows if r["market"] == "Total"])

    def test_two_different_main_quotes_refuse_that_market(self):
        cat = dict(CAT)
        cat[7] = dict(CAT[1], marketId=7, handicap=8.5)
        m = dict(BASE, **{"7": {"outcomes": {"11": q(-150), "12": q(120)}}})
        rows, rep = C.fixture_rows(odds(m), cat, FIX, T)
        self.assertFalse([r for r in rows if r["market"] == "Spread"])
        self.assertIn(("Cincinnati @ Indianapolis", "CONFLICTING_MAIN Spread"), rep)

    def test_two_different_alt_quotes_refuse_that_rung(self):
        cat = dict(CAT)
        cat[8] = dict(CAT[4], marketId=8)  # a second DK market at the same -9.5 alt rung
        m = dict(BASE, **{"8": {"outcomes": {"41": q(900, False), "42": q(-3000, False)}}})
        rows, rep = C.fixture_rows(odds(m), cat, FIX, T)
        self.assertFalse([r for r in rows if r["market"] == "Alt Spread" and r["line"] == "-9.5"])
        self.assertIn(("Cincinnati @ Indianapolis", "CONFLICTING_ALT Alt Spread -9.5"), rep)
        same = dict(BASE, **{"8": BASE["4"]})  # an identical duplicate is kept once
        rows, _ = C.fixture_rows(odds(same), cat, FIX, T)
        self.assertEqual(len([r for r in rows if r["market"] == "Alt Spread"]), 1)

    def test_refusals(self):
        self.assertEqual(self.rows(suspended=True)[1][0][1], "DRAFTKINGS_INACTIVE_OR_SUSPENDED")
        self.assertEqual(C.fixture_rows({"fixtureId": "F1", "bookmakerOdds": {}}, CAT, FIX, T)[1][0][1], "NO_DRAFTKINGS")
        with self.assertRaises(C.ConvertError):
            C.fixture_rows(odds({"99": BASE["1"]}), CAT, FIX, T)  # unknown market id
        with self.assertRaises(C.ConvertError):
            C.fixture_rows(odds(BASE), CAT, FIX * 2, T)  # fixture not unique
        with self.assertRaises(C.ConvertError):
            C.body({"service": "oddspapi", "http_status": 429, "body": "{}"})


class Cli(unittest.TestCase):
    def test_csv_and_provenance_written_once_0600(self):
        with tempfile.TemporaryDirectory() as d:
            def env(name, tool, body):
                p = os.path.join(d, name)
                Path(p).write_text(json.dumps({"service": "oddspapi", "tool": tool, "http_status": 200,
                                               "params": {"fixtureId": "F1"} if tool == "odds" else {},
                                               "request_utc": "2026-12-26T14:15:19Z", "response_utc": "2026-12-26T14:15:20Z",
                                               "body": json.dumps(body)}))
                return p
            m, f, o = env("m.json", "markets", list(CAT.values())), env("f.json", "fixtures", FIX), env("o.json", "odds", odds(BASE))
            out = os.path.join(d, "dk.csv")
            C.main(["--markets", m, "--fixtures", f, "--odds", o, "--out", out])
            rows = list(csv.DictReader(io.StringIO(Path(out).read_text())))
            self.assertEqual(list(rows[0]), C.COLS)
            self.assertEqual(os.stat(out).st_mode & 0o777, 0o600)
            prov = json.loads(Path(out + ".provenance.json").read_text())
            self.assertEqual(set(prov["inputs"]), {"markets", "fixtures", "odds[0]"})
            self.assertEqual(rows[0]["observed_utc"], "2026-12-26T14:15:20Z")
            self.assertEqual(prov["inputs"]["odds[0]"]["response_utc"], "2026-12-26T14:15:20Z")
            with self.assertRaises(FileExistsError):
                C.main(["--markets", m, "--fixtures", f, "--odds", o, "--out", out])
            o2 = env("o2.json", "odds", odds(BASE))
            with self.assertRaises(C.ConvertError):  # one game from two responses
                C.main(["--markets", m, "--fixtures", f, "--odds", o, o2, "--out", out + "2"])
            with self.assertRaises(C.ConvertError):  # the same input listed twice
                C.main(["--markets", m, "--fixtures", f, "--odds", o, o, "--out", out + "3"])


if __name__ == "__main__":
    unittest.main()
