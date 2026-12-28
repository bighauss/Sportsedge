import json
import unittest
from urllib.error import HTTPError, URLError

from tools.college_data_health import check


class CollegeDataHealthTest(unittest.TestCase):
    def setUp(self):
        self.key = "fake-fixture-key"
        self.payload = {
            "tierName": "Free", "remainingCalls": 400, "monthlyLimit": 1000,
            "resetAt": "2027-01-01T00:00:00.000Z", "sharedPool": True,
            "ignored": "never emit this",
        }

    def response(self, payload=None, *, kind="application/json", actual=None):
        return lambda req: (
            json.dumps(self.payload if payload is None else payload).encode(),
            kind, actual or req.full_url,
        )

    def test_only_provider_info_bearer_and_allowlisted_fields(self):
        for sport, host in [("CBB", "collegebasketballdata"),
                            ("CFB", "collegefootballdata")]:
            with self.subTest(sport=sport):
                def transport(req):
                    self.assertEqual(req.full_url, f"https://api.{host}.com/info")
                    self.assertEqual(req.get_method(), "GET")
                    self.assertEqual(req.get_header("Authorization"), f"Bearer {self.key}")
                    return self.response()(req)
                result = check(sport, self.key, transport=transport)
                self.assertEqual(result, {
                    "provider": sport, "status": "VALID", "tier": "Free",
                    "remaining_calls": 400, "monthly_limit": 1000,
                    "reset_at": "2027-01-01T00:00:00Z", "shared_pool": True,
                })

    def test_missing_invalid_or_unsupported_input_never_calls_transport(self):
        def never(_):
            self.fail("unexpected outbound request")
        self.assertEqual(check("CBB", "", transport=never)["status"], "KEY_NOT_CONFIGURED")
        self.assertEqual(check("CBB", "a\r\nb", transport=never)["status"], "INVALID_KEY_FORMAT")
        with self.assertRaises(ValueError):
            check("OTHER", self.key, transport=never)

    def test_null_means_not_authenticated_even_with_200(self):
        def transport(req):
            return b"null", "application/json", req.full_url
        self.assertEqual(check("CFB", self.key, transport=transport)["status"], "AUTH_REJECTED")

    def test_quota_zero_and_unlimited_are_distinct(self):
        self.payload["remainingCalls"] = 0
        self.assertEqual(check("CFB", self.key, transport=self.response())["status"], "QUOTA_EXHAUSTED")
        self.payload.update(remainingCalls=None, monthlyLimit=None)
        result = check("CFB", self.key, transport=self.response())
        self.assertEqual(result["status"], "VALID")
        self.assertIsNone(result["remaining_calls"])

    def test_rejects_invalid_schema_non_json_unexpected_url_and_echo(self):
        for value in (True, -1, 3.5, 1001, "400"):
            self.payload["remainingCalls"] = value
            with self.subTest(value=value):
                self.assertEqual(check("CBB", self.key, transport=self.response())["status"], "INVALID_RESPONSE")
        self.payload["remainingCalls"] = 400
        self.assertEqual(check("CBB", self.key, transport=self.response(kind="text/html"))["status"], "INVALID_RESPONSE")
        self.assertEqual(check("CBB", self.key, transport=self.response(actual="https://elsewhere.example/info"))["status"], "REDIRECT_BLOCKED")
        self.payload["ignored"] = self.key
        result = check("CBB", self.key, transport=self.response())
        self.assertEqual(result["status"], "INVALID_RESPONSE")
        self.assertNotIn(self.key, str(result))

    def test_status_classes_no_retry_or_provider_details(self):
        expected = {301: "REDIRECT_BLOCKED", 401: "AUTH_REJECTED", 403: "ACCESS_FORBIDDEN",
                    404: "ENDPOINT_UNAVAILABLE", 429: "RATE_LIMITED", 504: "PROVIDER_UNAVAILABLE"}
        for code, status in expected.items():
            calls = []
            def transport(req):
                calls.append(req)
                raise HTTPError(req.full_url, code, self.key, {}, None)
            result = check("CFB", self.key, transport=transport)
            self.assertEqual(result, {"provider": "CFB", "status": status})
            self.assertEqual(len(calls), 1)
        def network(_):
            raise URLError(self.key)
        self.assertEqual(check("CFB", self.key, transport=network),
                         {"provider": "CFB", "status": "NETWORK_UNAVAILABLE"})

    def test_unrepresentable_utc_reset_is_invalid(self):
        self.payload["resetAt"] = "0001-01-01T00:00:00+23:00"
        result = check("CBB", self.key, transport=self.response())
        self.assertEqual(result, {"provider": "CBB", "status": "INVALID_RESPONSE"})

    def test_duplicate_fields_and_oversized_response_are_invalid(self):
        for raw in (b'{"tierName":"Free", "tierName":"Other"}', b"x"*16385):
            self.assertEqual(check("CFB", self.key, transport=lambda req: (
                raw, "application/json", req.full_url))["status"], "INVALID_RESPONSE")
