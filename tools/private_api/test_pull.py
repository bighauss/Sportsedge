import base64, io, json, tempfile, unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pull as P  # noqa: E402


class FakeResp(io.BytesIO):
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False


class Vault(unittest.TestCase):
    def setUp(self):
        self.priv, self.pub = P.new_keypair()

    def test_seal_roundtrip_and_manifest_has_no_data(self):
        seen = []
        def opener(req, timeout):
            seen.append((req.full_url, req.get_header("X-api-key")))
            return FakeResp(b'{"secret_data": 42}')
        d = tempfile.mkdtemp()
        m = P.run_seal("endzone", [{"tool": "get_schedule", "params": {"season": 2026}}], d, self.pub, "K", opener)
        self.assertEqual(seen, [("https://mcp.endzoneapi.com/v1/get_schedule", "K")])
        folder = next(Path(d, "endzone").iterdir())
        manifest_text = (folder / "manifest.json").read_text()
        self.assertNotIn("secret_data", manifest_text)
        self.assertNotIn("K", json.loads(manifest_text)["calls"][0]["file"])
        sealed = (folder / m["calls"][0]["file"]).read_bytes()
        self.assertNotIn(b"secret_data", sealed)
        env = json.loads(P.unseal(sealed, self.priv))
        self.assertEqual(base64.b64decode(env["body_b64"]), b'{"secret_data": 42}')
        self.assertEqual((env["http_status"], env["tool"]), (200, "get_schedule"))

    def test_rejects_bad_calls_missing_key_and_unknown_service(self):
        for calls in ([], [{"tool": "../x"}], [{"tool": "ok_tool", "params": "x"}], [{"tool": "a1"}] * 21):
            with self.assertRaises(ValueError):
                P.validate_calls(calls)
        with self.assertRaises(ValueError):
            P.run_seal("endzone", [{"tool": "get_schedule"}], tempfile.mkdtemp(), self.pub, "")
        with self.assertRaises(ValueError):
            P.run_seal("kalshi", [{"tool": "x1"}], tempfile.mkdtemp(), self.pub, "K")

    def test_committed_public_key_is_valid(self):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
        X25519PublicKey.from_public_bytes(base64.b64decode(Path(P.__file__).with_name("vault_public_key.txt").read_bytes().strip()))

    def test_tampered_or_wrong_key_fails_closed(self):
        from cryptography.exceptions import InvalidTag
        sealed = P.seal(b"x", self.pub)
        with self.assertRaises(InvalidTag):
            P.unseal(sealed[:-1] + bytes([sealed[-1] ^ 1]), self.priv)
        other, _ = P.new_keypair()
        with self.assertRaises(InvalidTag):
            P.unseal(sealed, other)


    def test_long_inline_calls_json_is_not_treated_as_a_path(self):
        from unittest import mock
        calls = [{"tool": "get_odds", "params": {"league": "ncaaf", "pad": "x" * 300}}]
        with mock.patch.object(P, "run_seal", return_value={"calls": []}) as rs, \
                mock.patch.dict("os.environ", {"ENDZONE_API_KEY": "K"}):
            self.assertEqual(P.main(["seal", "--service", "endzone", "--calls", json.dumps(calls),
                                     "--out", tempfile.mkdtemp()]), 0)
        self.assertEqual(rs.call_args.args[1], calls)



class ApiSportsGet(unittest.TestCase):
    def test_get_query_header_and_no_body(self):
        seen = {}
        def opener(req, timeout):
            seen.update(url=req.full_url, method=req.get_method(), data=req.data,
                        key=req.get_header("X-apisports-key"))
            class R:
                status = 200
                def read(self): return b"{}"
                def __enter__(self): return self
                def __exit__(self, *a): return False
            return R()
        status, body = P.call("apisports_football", "odds", {"season": 2026, "league": 1, "bookmaker": "dk"}, "K", opener)
        self.assertEqual((status, seen["method"], seen["data"], seen["key"]), (200, "GET", None, "K"))
        self.assertEqual(seen["url"], "https://v1.american-football.api-sports.io/odds?bookmaker=dk&league=1&season=2026")

    def test_get_refuses_nested_params(self):
        with self.assertRaises(ValueError):
            P.call("apisports_football", "odds", {"x": {"y": 1}}, "K", lambda *a, **k: None)
        with self.assertRaises(ValueError):
            P.call("apisports_football", "odds", {"x": True}, "K", lambda *a, **k: None)

    def test_workflow_passes_only_the_chosen_secret(self):
        wf = (Path(__file__).resolve().parents[2] / ".github/workflows/private-api-pull.yml").read_text()
        self.assertIn("apisports_football", wf)
        self.assertIn("API_SPORTS_KEY: ${{ inputs.service == 'apisports_football' && secrets.API_SPORTS_KEY || '' }}", wf)
        self.assertNotIn("schedule:", wf)


class OddsPapiGet(unittest.TestCase):
    def _opener(self, seen):
        def opener(req, timeout):
            seen.update(url=req.full_url, method=req.get_method(), headers=dict(req.header_items()))
            class R:
                status = 200
                def read(self): return b"[]"
                def __enter__(self): return self
                def __exit__(self, *a): return False
            return R()
        return opener

    def test_key_in_query_only_and_not_in_sealed_envelope(self):
        seen = {}
        P.call("oddspapi", "fixtures", {"tournamentId": 31}, "SECRETK", self._opener(seen))
        self.assertEqual(seen["url"], "https://api.oddspapi.io/v4/fixtures?tournamentId=31&apiKey=SECRETK")
        self.assertEqual(seen["method"], "GET")
        self.assertNotIn("SECRETK", " ".join(seen["headers"].values()))
        pub = Path(__file__).with_name("vault_public_key.txt").read_bytes().strip()
        with tempfile.TemporaryDirectory() as d:
            m = P.run_seal("oddspapi", [{"tool": "sports", "params": {}}], d, pub, "SECRETK", self._opener({}))
            self.assertNotIn("SECRETK", json.dumps(m))
            self.assertNotIn("SECRETK", (Path(d) / "oddspapi" / m["request_utc"] / "manifest.json").read_text())

    def test_calls_cannot_supply_the_key_param(self):
        with self.assertRaises(ValueError):
            P.call("oddspapi", "sports", {"apiKey": "x"}, "K", self._opener({}))

    def test_workflow_passes_oddspapi_secret_only_for_its_service(self):
        wf = (Path(__file__).resolve().parents[2] / ".github/workflows/private-api-pull.yml").read_text()
        self.assertIn("ODDSPAPI_KEY: ${{ inputs.service == 'oddspapi' && secrets.ODDSPAPI_KEY || '' }}", wf)


class Pacing(unittest.TestCase):
    def test_oddspapi_calls_are_spaced_and_others_are_not(self):
        def opener(req, timeout):
            class R:
                status = 200
                def read(self): return b"{}"
                def __enter__(self): return self
                def __exit__(self, *a): return False
            return R()
        pub = Path(__file__).with_name("vault_public_key.txt").read_bytes().strip()
        for service, want in (("oddspapi", [1.0, 1.0]), ("endzone", [])):
            naps = []
            with tempfile.TemporaryDirectory() as d:
                P.run_seal(service, [{"tool": "odds", "params": {}}] * 3, d, pub, "K", opener, sleep=naps.append)
            self.assertEqual(naps, want, service)

if __name__ == "__main__":
    unittest.main()
