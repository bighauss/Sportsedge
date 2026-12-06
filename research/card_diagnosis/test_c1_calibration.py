"""C1 fit / card forward scorer tests (amendment A1). Synthetic rows only."""
import json, random, shutil, tempfile, unittest
from pathlib import Path

import c1_calibration as C

HERE = Path(__file__).resolve().parent


def rows(n, informative, seed=1):
    rng, out = random.Random(seed), []
    for i in range(n):
        truth = rng.uniform(0.2, 0.8); mk = min(max(truth + rng.gauss(0, 0.08), 0.05), 0.95)
        md = truth if informative else min(max(mk + rng.gauss(0, 0.1), 0.02), 0.98)
        out.append(dict(model_p=md, market_p=mk, y=float(rng.random() < truth)))
    return out


def rc(date, card, created, modified=None, size=100, revisions=1, basis="drive_single_revision"):
    return dict(slate_date=date, card_sha256=card, card_bytes=100, basis=basis, drive_fileSize=size,
                drive_revisions=revisions, drive_createdTime=created, drive_modifiedTime=modified or created)


class C1(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.n = 0
        shutil.copy(HERE / "c1_params.json", self.d / "p.json")

    def test_fit_recovers_signal_and_noise(self):
        self.assertGreater(C.fit_w(rows(4000, True))[0], 0.5)
        self.assertLess(C.fit_w(rows(4000, False))[0], 0.2)

    def slate(self, rs, receipt, card="c1"):
        self.n += 1
        f, g = self.d / f"r{self.n}.json", self.d / f"rc{self.n}.json"
        f.write_text(json.dumps(dict(grader_census={card: {"PUSH": 1}}, rows=rs))); g.write_text(json.dumps(receipt))
        return f"{f}:{g}"

    def score(self, specs):
        C.main(["score", "--params", str(self.d / "p.json"), "--out", str(self.d / "o.json")] + sum([["--slate", s] for s in specs], []))
        return json.loads((self.d / "o.json").read_text())

    def r(self, ev, tip, bet="ML|0|", price=-110, y=1.0, card="c1", mp=0.6):
        return dict(sport="CBB", game=ev, event_id=ev, tip_utc=tip, bet=bet.split("|")[0], bet_type=bet, pick=f"{ev} ML",
                    price=price, model_p=mp, market_p=0.5, y=y, card_sha256=card)

    def test_owner_repro_same_slate_twice_counts_once(self):
        s = self.slate([self.r("E1", "2026-12-06T19:00Z")], rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))
        o = self.score([s, s])                     # old scorer: SCORED=2, n=2, games=1
        self.assertEqual(o["census"]["SCORED"], 1); self.assertEqual(o["census"]["SLATE_FILE_DUPLICATE_DROPPED"], 1)
        self.assertTrue(o["c1"].startswith("RETIRED_AS_EDGE_CHALLENGER"))
        self.assertEqual(o["grader_census"], {"PUSH": 1})

    def test_same_identity_in_two_card_revisions_earliest_wins(self):
        a = self.slate([self.r("E1", "2026-12-06T19:00Z", card="c1")], rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))
        b = self.slate([self.r("E1", "2026-12-06T19:00Z", card="c2")], rc("2026-12-06", "c2", "2026-12-06T16:00:00Z"))
        o = self.score([b, a])
        self.assertEqual(o["census"]["SCORED"], 1); self.assertEqual(o["census"]["LATER_REVISION_SAME_IDENTITY_DROPPED"], 1)

    def test_in_card_repeat_and_conflict(self):
        o = self.score([self.slate([self.r("E1", "2026-12-06T19:00Z"), self.r("E1", "2026-12-06T19:00Z"),
                                    self.r("E2", "2026-12-06T19:00Z"), self.r("E2", "2026-12-06T19:00Z", mp=0.7)],
                                   rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))])
        self.assertEqual(o["census"], {"IDENTICAL_REPEAT_IN_CARD_DROPPED": 1, "IDENTITY_CONFLICT_IN_CARD": 2, "SCORED": 1,
                                       "METADATA_ONLY_UNVERIFIED": 1})

    def test_receipt_binding(self):
        r = [self.r("E1", "2026-12-06T19:00Z")]
        for kw, why in ((dict(modified="2026-12-06T18:00:00Z"), "CARD_FILE_OVERWRITTEN_OR_REVISED"),
                        (dict(revisions=2), "CARD_FILE_OVERWRITTEN_OR_REVISED"),
                        (dict(size=99), "RECEIPT_SIZE_MISMATCH"), (dict(basis="UNBOUND"), "RECEIPT_BASIS_UNBOUND")):
            o = self.score([self.slate(r, rc("2026-12-06", "c1", "2026-12-06T15:00:00Z", **kw))])
            self.assertEqual(o["census"], {why: 1})
        o = self.score([self.slate(r, rc("2026-12-06", "cX", "2026-12-06T15:00:00Z"))])
        self.assertEqual(o["census"]["ROWS_FROM_CARD_WITHOUT_RECEIPT"], 1)

    def test_freeze_tip_order_stop_and_validation(self):
        o = self.score([self.slate([self.r("E0", "2026-12-05T20:00Z")], rc("2026-12-05", "c0", "2026-12-05T15:00:00Z")),
                        self.slate([self.r("E1", "2026-12-06T18:00Z"), self.r("E2", "2026-12-06T19:00Z", bet="1H_ML|0|", price=450),
                                    self.r("E3", "2026-12-06T19:00Z", y=0.5)], rc("2026-12-06", "c1", "2026-12-06T18:00:00Z")),
                        self.slate([self.r("E9", "2027-02-02T19:00Z", card="c9")], rc("2027-02-01", "c9", "2027-02-01T15:00:00Z"))])
        self.assertEqual(o["census"], {"SLATE_NOT_AFTER_FREEZE": 1, "TIP_NOT_AFTER_CARD_RECEIPT": 1,
                                       "INVALID_PROBABILITY_OR_OUTCOME": 1, "SLATE_AFTER_STOP_DATE": 1, "SCORED": 1,
                                       "METADATA_ONLY_UNVERIFIED": 1})
        self.assertEqual(o["diagnostics_fixed_universe"]["FIRST_HALF"]["n"], 1)
        self.assertEqual(o["diagnostics_fixed_universe"]["LONGSHOT_PRICE_GE_+400"]["n"], 1)

    def test_sha_verified_split(self):
        (self.d / "v.json").write_text(json.dumps(dict(status="VERIFIED", push_utc="2026-12-06T16:00:00Z", sha256=["c1"])))
        s = self.slate([self.r("E1", "2026-12-06T19:00Z"), self.r("E2", "2026-12-06T15:30Z")],
                       rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))
        C.main(["score", "--params", str(self.d / "p.json"), "--out", str(self.d / "o.json"), "--slate", s,
                "--sha-verify", str(self.d / "v.json")])
        o = json.loads((self.d / "o.json").read_text())
        self.assertEqual(o["census"]["SHA_VERIFIED_BEFORE_TIP"], 1); self.assertEqual(o["census"]["METADATA_ONLY_UNVERIFIED"], 1)
        self.assertEqual(o["primary_sha_verified"]["n"], 1)
        self.assertEqual(o["all_rows_including_metadata_only_unverified"]["n"], 2)

    def test_params_pinned(self):
        (self.d / "p.json").write_text(json.dumps(dict(w=0.3, challenger="C1")))
        with self.assertRaises(ValueError):
            self.score([self.slate([self.r("E1", "2026-12-06T19:00Z")], rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))])

    def test_naive_receipt_rejected(self):
        with self.assertRaises(ValueError):
            self.score([self.slate([self.r("E1", "2026-12-06T19:00Z")], rc("2026-12-06", "c1", "2026-12-06T15:00:00"))])


if __name__ == "__main__":
    unittest.main()
