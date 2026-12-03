"""Risk Lock option B: frozen CBB engine restored to its verified fingerprint; display policy in cbb_card_display.

Goldens were generated from the #630 engine (git blob 40a05593e621965b2ac3b2cbcecbf771933d35a5) on test_cbb's
synthetic slate BEFORE the restore. This test proves that the restored engine + wrapper reproduce them exactly:
projections, probabilities, prices and EV (exact float repr), and both card files byte-for-byte.
A 300-slate randomized proof against the #630 blob is research/cbb_option_b/prove_bit_identity.py.
"""
import hashlib, json, os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import socket  # noqa: E402
_saved_socket = socket.socket
import test_cbb as T  # noqa: E402  (fixture builder; on main it nulls socket.socket at import - GROK-PROJ-D1)
socket.socket = _saved_socket  # do not leak the side effect into other tests in a whole-folder run
import sportsedge_cbb_model as engine  # noqa: E402
import cbb_card_display as display  # noqa: E402

FROZEN_BLOB = "8bbe83b7a17d184b3521094b40e00be66ba0f852"
CARD_SHA256_630 = {"cbb_card.csv": "b95ab8937aa1667b5b5da2c4f86fbbdeb1a6ab97de0ce1216be87ed32c69870a",
                   "cbb_card.md": "c9480db9afc63f676597404b977c75e49ddec3a1d2b9cc3f7e2c319ee1084987"}
NUM = ("type", "game_id", "bet", "side", "line", "price", "proj", "model_p", "market_p", "blend_p", "raw_ev", "blend_ev")


def git_blob_sha1(path):
    data = open(path, "rb").read()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def numeric(res):
    rows = [{k: (repr(r.get(k)) if isinstance(r.get(k), float) else r.get(k)) for k in NUM} for r in res["rows"]]
    projs = {gid: {k: repr(v) for k, v in sorted(p.items()) if isinstance(v, float)} for gid, (g, p) in sorted(res["projections"].items())}
    return dict(rows=rows, projections=projs, dropped=list(res["dropped"]))


class OptionB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        T.SAMPLES = tempfile.mkdtemp()
        cls.inputs = T.make_samples()
        cls.golden = json.load(open(os.path.join(HERE, "option_b_golden_630.json")))

    def test_frozen_engine_fingerprint_restored(self):
        self.assertEqual(git_blob_sha1(os.path.join(HERE, "sportsedge_cbb_model.py")), FROZEN_BLOB)

    def test_engine_numbers_identical_to_630(self):
        self.assertEqual(numeric(engine.run_card(self.inputs, out_dir=tempfile.mkdtemp())), self.golden)

    def test_wrapper_numbers_identical_to_630(self):
        self.assertEqual(numeric(display.run_card(self.inputs, out_dir=tempfile.mkdtemp())), self.golden)

    def test_wrapper_card_files_byte_identical_to_630(self):
        out = tempfile.mkdtemp()
        display.run_card(self.inputs, out_dir=out)
        for f, h in CARD_SHA256_630.items():
            self.assertEqual(hashlib.sha256(open(os.path.join(out, f), "rb").read()).hexdigest(), h, f)

    def test_uncertified_rows_have_no_rating(self):
        res = display.run_card(self.inputs, out_dir=tempfile.mkdtemp())
        self.assertTrue(res["rows"])
        for r in res["rows"]:
            self.assertIsNone(r["stars"]); self.assertEqual(r["confidence_label"], "UNVALIDATED"); self.assertEqual(r["status"], "PAPER_0U")

    def test_documented_thresholds_only_when_certified(self):
        self.assertEqual([display.display_stars(e) for e in (0, .0149, .015, .0299, .03, .05, .08)], [1, 1, 2, 2, 3, 4, 5])
        out = tempfile.mkdtemp()
        res = display.run_card(self.inputs, out_dir=out, rating_certified=True)
        md = open(os.path.join(out, "cbb_card.md")).read()
        for r in res["rows"]:
            self.assertEqual(r["stars"], display.display_stars(r["blend_ev"]))
            self.assertEqual(r["flame"], r["stars"] >= 4)
        self.assertIn("★", md)


if __name__ == "__main__":
    unittest.main()
