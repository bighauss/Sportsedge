"""C1 fit/score tests. Synthetic rows only."""
import json, random, tempfile, unittest
from pathlib import Path

import c1_calibration as C


def rows(n, informative, seed=1):
    rng, out = random.Random(seed), []
    for i in range(n):
        truth = rng.uniform(0.2, 0.8); mk = min(max(truth + rng.gauss(0, 0.08), 0.05), 0.95)
        md = truth if informative else min(max(mk + rng.gauss(0, 0.1), 0.02), 0.98)
        out.append(dict(model_p=md, market_p=mk, y=float(rng.random() < truth)))
    return out


class C1(unittest.TestCase):
    def test_fit_recovers_signal_and_noise(self):
        self.assertGreater(C.fit_w(rows(4000, True))[0], 0.5)
        self.assertLess(C.fit_w(rows(4000, False))[0], 0.2)

    def score(self, slates, w=0.0):
        d = Path(tempfile.mkdtemp()); p = d / "p.json"; p.write_text(json.dumps(dict(w=w, challenger="C1")))
        specs = []
        for i, (date, receipt, rs) in enumerate(slates):
            f = d / f"r{i}.json"; f.write_text(json.dumps(rs)); specs.append(f"{f}:{date}:{receipt}")
        C.main(["score", "--params", str(p), "--out", str(d / "o.json")] + sum([["--slate", s] for s in specs], []))
        return json.loads((d / "o.json").read_text())

    def r(self, game, tip, bet="ML", price=-110, y=1.0):
        return dict(sport="CBB", game=game, tip_utc=tip, bet=bet, price=price, model_p=0.6, market_p=0.5, y=y)

    def test_pre_freeze_slate_and_pregame_receipt(self):
        o = self.score([("2026-12-05", "2026-12-05T15:00:00Z", [self.r("A", "2026-12-05T20:00Z")]),
                        ("2026-12-06", "2026-12-06T18:00:00Z", [self.r("B", "2026-12-06T18:00Z"),      # tip == receipt
                                                                self.r("C", "2026-12-06T19:00Z"),
                                                                self.r("D", "2026-12-06T19:00Z", "1H_ML", 450)])])
        self.assertEqual(o["census"], {"SLATE_NOT_AFTER_FREEZE": 1, "TIP_NOT_AFTER_CARD_RECEIPT": 1, "SCORED": 2})
        self.assertEqual(o["diagnostics_fixed_universe"]["FIRST_HALF"]["n"], 1)
        self.assertEqual(o["diagnostics_fixed_universe"]["LONGSHOT_PRICE_GE_+400"]["n"], 1)
        self.assertEqual(o["primary"]["logloss"]["c1"], o["primary"]["logloss"]["market"])   # w = 0

    def test_naive_receipt_rejected(self):
        with self.assertRaises(ValueError):
            self.score([("2026-12-06", "2026-12-06T18:00:00", [self.r("C", "2026-12-06T19:00Z")])])


if __name__ == "__main__":
    unittest.main()
