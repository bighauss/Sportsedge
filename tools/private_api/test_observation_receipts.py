"""Per-call request/response receipts and OddsPapi observation time (Dot's Dec 26 P0 chronology audit;
ChatGPT boundary cases). PAPER / 0u. Synthetic only, no provider calls."""
import base64, csv, io, json, os, sys, tempfile, unittest
import datetime as dt
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pull as P  # noqa: E402
import oddspapi_dk_csv as C  # noqa: E402
from test_oddspapi_dk_csv import BASE, CAT, FIX, odds  # noqa: E402

UTC = dt.timezone.utc


def opener(req, timeout):
    class R:
        status = 200
        def read(self): return b"{}"
        def __enter__(self): return self
        def __exit__(self, *a): return False
    return R()


class Receipts(unittest.TestCase):
    def test_each_call_gets_its_own_request_and_rounded_up_response_time(self):
        ticks = iter([dt.datetime(2026, 12, 26, 18, 30, 0, tzinfo=UTC),            # batch start
                      dt.datetime(2026, 12, 26, 18, 30, 0, 200000, tzinfo=UTC),     # call 0 sent
                      dt.datetime(2026, 12, 26, 18, 30, 0, 900000, tzinfo=UTC),     # call 0 done
                      dt.datetime(2026, 12, 26, 18, 30, 2, 100000, tzinfo=UTC),     # call 1 sent (after pacing)
                      dt.datetime(2026, 12, 26, 18, 30, 3, 0, tzinfo=UTC)])         # call 1 done (exact second)
        pub = (HERE / "vault_public_key.txt").read_bytes().strip()
        seen = []
        real_seal = P.seal
        try:
            P.seal = lambda env, key: (seen.append(json.loads(env)), b"x")[1]
            with tempfile.TemporaryDirectory() as d:
                m = P.run_seal("oddspapi", [{"tool": "odds", "params": {}}] * 2, d, pub, "K", opener,
                               sleep=lambda s: None, clock=lambda: next(ticks))
        finally:
            P.seal = real_seal
        self.assertEqual(m["request_utc"], "20261226T183000Z")
        self.assertEqual([(e["batch_utc"], e["request_utc"], e["response_utc"]) for e in seen],
                         [("2026-12-26T18:30:00Z", "2026-12-26T18:30:00Z", "2026-12-26T18:30:01Z"),
                          ("2026-12-26T18:30:00Z", "2026-12-26T18:30:02Z", "2026-12-26T18:30:03Z")])


class Observation(unittest.TestCase):
    def env(self, **k):
        return dict({"request_utc": "2026-12-26T18:30:00Z"}, **k)

    def test_response_time_is_the_observation(self):
        t = C.observation(self.env(response_utc="2026-12-26T18:30:59Z"))
        self.assertEqual(t, dt.datetime(2026, 12, 26, 18, 30, 59, tzinfo=UTC))

    def test_response_before_request_refused(self):
        with self.assertRaises(C.ConvertError):
            C.observation(self.env(response_utc="2026-12-26T18:29:59Z"))

    def test_legacy_batch_clock_refused(self):
        with self.assertRaises(C.ConvertError):
            C.observation(self.env())

    def test_minute_is_rounded_up_never_down(self):
        f = lambda s: C.ct_minute_up(dt.datetime.fromisoformat(s))
        self.assertEqual(f("2026-12-26T18:30:00+00:00"), "12:30 PM")       # exact minute stays
        self.assertEqual(f("2026-12-26T18:30:01+00:00"), "12:31 PM")       # any second rounds up
        self.assertEqual(f("2026-12-26T18:30:00-06:00"), f("2026-12-27T00:30:00+00:00"))  # offsets reconcile

    def test_round_up_across_ct_midnight_refused(self):
        with self.assertRaises(C.ConvertError):
            C.ct_minute_up(dt.datetime(2026, 12, 27, 5, 59, 30, tzinfo=UTC))   # 23:59:30 CT

    def test_response_after_cutoff_minute_now_fails_the_intake_cutoff(self):
        # Request 18:59:58Z, response 19:00:01Z: the old floor would read 12:59 PM; now 1:01 PM CT (19:01Z),
        # which a 19:00Z kickoff / as-of cutoff refuses.
        t = C.observation(self.env(request_utc="2026-12-26T18:59:58Z", response_utc="2026-12-26T19:00:01Z"))
        self.assertEqual(C.ct_minute_up(t), "1:01 PM")

    def test_cli_refuses_legacy_envelope_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            def w(name, tool, body):
                p = os.path.join(d, name)
                Path(p).write_text(json.dumps({"service": "oddspapi", "tool": tool, "http_status": 200,
                                               "params": {"fixtureId": "F1"} if tool == "odds" else {},
                                               "request_utc": "2026-12-26T14:15:19Z", "body": json.dumps(body)}))
                return p
            m, f, o = w("m.json", "markets", list(CAT.values())), w("f.json", "fixtures", FIX), w("o.json", "odds", odds(BASE))
            with self.assertRaises(C.ConvertError):
                C.main(["--markets", m, "--fixtures", f, "--odds", o, "--out", os.path.join(d, "a.csv")])
            self.assertFalse(os.path.exists(os.path.join(d, "a.csv")))
            with self.assertRaises(SystemExit):   # the escape hatch is gone
                C.main(["--markets", m, "--fixtures", f, "--odds", o, "--out", os.path.join(d, "b.csv"),
                        "--allow-legacy-batch-clock"])

    def test_fall_back_hour_rows_carry_the_exact_instant(self):
        # 07:30:10Z on 2026-11-01 is the SECOND 1:30 AM CT (CST). The minute text alone would read 06:31Z.
        t = dt.datetime(2026, 11, 1, 7, 30, 10, tzinfo=UTC)
        rows, _ = C.fixture_rows(odds(BASE), CAT, FIX, t)
        self.assertEqual({(r["capture_time_ct"], r["observed_utc"]) for r in rows}, {("1:31 AM", "2026-11-01T07:30:10Z")})


if __name__ == "__main__":
    unittest.main()
