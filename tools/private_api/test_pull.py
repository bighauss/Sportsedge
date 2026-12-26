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
        sealed = P.seal(b"x", self.pub)
        with self.assertRaises(Exception):
            P.unseal(sealed[:-1] + bytes([sealed[-1] ^ 1]), self.priv)
        other, _ = P.new_keypair()
        with self.assertRaises(Exception):
            P.unseal(sealed, other)


    def test_long_inline_calls_json_is_not_treated_as_a_path(self):
        from unittest import mock
        calls = [{"tool": "get_odds", "params": {"league": "ncaaf", "pad": "x" * 300}}]
        with mock.patch.object(P, "run_seal", return_value={"calls": []}) as rs, \
                mock.patch.dict("os.environ", {"ENDZONE_API_KEY": "K"}):
            self.assertEqual(P.main(["seal", "--service", "endzone", "--calls", json.dumps(calls),
                                     "--out", tempfile.mkdtemp()]), 0)
        self.assertEqual(rs.call_args.args[1], calls)


if __name__ == "__main__":
    unittest.main()
