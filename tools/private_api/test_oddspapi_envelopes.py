"""OddsPapi converter: response role, requested fixture and provenance keys (Dot's reproductions, #687
8098435313). PAPER / 0u. Synthetic only."""
import json, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oddspapi_dk_csv as C  # noqa: E402
from test_oddspapi_dk_csv import BASE, CAT, FIX, odds  # noqa: E402


def write(path, tool, body, params=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text(json.dumps({"service": "oddspapi", "tool": tool, "http_status": 200, "params": params or {},
                                      "request_utc": "2026-12-26T14:15:19Z", "response_utc": "2026-12-26T14:15:20Z",
                                      "body": json.dumps(body)}))
    return path


class Envelopes(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        j = lambda *a: os.path.join(self.d, *a)
        self.m = write(j("m.json"), "markets", list(CAT.values()))
        self.f = write(j("f.json"), "fixtures", FIX)
        self.o = write(j("o.json"), "odds", odds(BASE), {"fixtureId": "F1"})
        self.out = j("dk.csv")

    def run_main(self, m=None, f=None, o=None):
        C.main(["--markets", m or self.m, "--fixtures", f or self.f, "--odds", o or self.o, "--out", self.out])

    def test_valid_inputs_convert(self):
        self.run_main()
        self.assertTrue(os.path.exists(self.out))

    def test_wrong_role_refused_for_each_input(self):
        j = lambda n: os.path.join(self.d, n)
        cases = [dict(o=write(j("o_as_fix.json"), "fixtures", odds(BASE), {"fixtureId": "F1"})),
                 dict(m=write(j("m_as_odds.json"), "odds", list(CAT.values()))),
                 dict(f=write(j("f_as_markets.json"), "markets", FIX))]
        for c in cases:
            with self.assertRaises(C.ConvertError, msg=c) as e:
                self.run_main(**c)
            self.assertIn("UNEXPECTED_RESPONSE_ROLE", str(e.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_odds_for_another_fixture_than_requested_refused(self):
        j = lambda n: os.path.join(self.d, n)
        for params in ({"fixtureId": "F2"}, {}):
            o = write(j("o_%d.json" % len(params)), "odds", odds(BASE), params)
            with self.assertRaises(C.ConvertError) as e:
                self.run_main(o=o)
            self.assertIn("ODDS_REQUEST_FIXTURE_MISMATCH", str(e.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_same_basename_in_different_folders_keeps_every_hash(self):
        j = lambda *a: os.path.join(self.d, *a)
        m = write(j("a", "source.json"), "markets", list(CAT.values()))
        f = write(j("b", "source.json"), "fixtures", FIX)
        self.run_main(m=m, f=f)
        prov = json.loads(Path(self.out + ".provenance.json").read_text())
        self.assertEqual(len(prov["inputs"]), 3)
        self.assertNotEqual(prov["inputs"]["markets"]["sha256"], prov["inputs"]["fixtures"]["sha256"])

    def test_conflicting_duplicate_catalog_market_id_refused(self):
        cat = list(CAT.values()) + [dict(CAT[2], handicap=50.5)]
        m = write(os.path.join(self.d, "m2.json"), "markets", cat)
        with self.assertRaises(C.ConvertError):
            self.run_main(m=m)
        same = write(os.path.join(self.d, "m3.json"), "markets", list(CAT.values()) + [CAT[2]])
        self.run_main(m=same)


if __name__ == "__main__":
    unittest.main()
