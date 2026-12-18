"""Cross-agent Run it gate. Two calls are the stand-in for two agents.

PAPER / 0u. No private capture is written. Official results stay refused.
"""
import hashlib
import io
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sportsedge.runit.dispatch import ROOT, WIRED, dispatch

SECRET = b"DK-PRIVATE-LINE-DO-NOT-STORE-+110"
TOKENS = {
    "grok-build": "grok-build-test-token",
    "muse": "muse-test-token-value",
    "chatgpt": "chatgpt-test-token-xx",
    "grok-bot": "grok-bot-test-token-x",
    "rocky": "rocky-test-token-xxxx",
    "claude": "claude-run-test-token-1",
    "dot": "dot-run-test-token-0001",
}
AUDIT_TOKENS = {
    "chatgpt": "chatgpt-audit-token-1",
    "dot": "dot-audit-token-000001",
    "claude": "claude-audit-token-01",
    "grok-engineering": "grok-eng-audit-token1",
    "grok-build": "grok-build-audit-token",
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _model(sport):
    return _sha((ROOT / WIRED[sport]).read_bytes())


def _pins(sport, odds, inputs, seed=0):
    import sportsedge.runit.dispatch as D
    return dict(
        sport=sport,
        model_sha256=_model(sport) if sport in WIRED else "a" * 64,
        odds_snapshot_sha256=_sha(odds),
        inputs_sha256=_sha(inputs),
        seed=seed,
        odds_bytes=odds,
        inputs_bytes=inputs,
        agent_id="grok-build",
        agent_token=TOKENS["grok-build"],
        code_sha256=D._code_pin(sport) if sport in WIRED else "a" * 64,
        commit_sha=D._head_commit(),
    )


_REAL_GETPWUID = pwd.getpwuid
_OPERATOR_PREFIX = os.path.abspath(
    os.path.join(_REAL_GETPWUID(os.getuid()).pw_dir, ".local", "share", "sportsedge", "runit")
)


def _operator_prefix() -> str:
    """Captured before any password-lookup patch. Path string only."""
    return _OPERATOR_PREFIX


def _under_operator(path) -> bool:
    if isinstance(path, int):
        return False
    try:
        raw = os.path.abspath(os.fspath(path))
    except (TypeError, ValueError):
        return False
    prefix = _OPERATOR_PREFIX
    return raw == prefix or raw.startswith(prefix + os.sep)


_GUARD_HITS = []
_REAL_IO_OPEN = io.open
_REAL_SCANDIR = os.scandir
_REAL_LISTDIR = os.listdir


def _guard_open(file, *args, **kwargs):
    if _under_operator(file):
        _GUARD_HITS.append(os.fspath(file))
        raise PermissionError("OPERATOR_STORE_BLOCKED")
    return _REAL_IO_OPEN(file, *args, **kwargs)


def _guard_scandir(path="."):
    if _under_operator(path):
        _GUARD_HITS.append(os.fspath(path))
        raise PermissionError("OPERATOR_STORE_BLOCKED")
    return _REAL_SCANDIR(path)


def _guard_listdir(path="."):
    if _under_operator(path):
        _GUARD_HITS.append(os.fspath(path))
        raise PermissionError("OPERATOR_STORE_BLOCKED")
    return _REAL_LISTDIR(path)


io.open = _guard_open
os.scandir = _guard_scandir
os.listdir = _guard_listdir


class _Identity:
    def __init__(self, home):
        self.pw_dir = home
        self.pw_uid = os.getuid()


class IsolatedHome:
    """A password-database home that is not the operator account."""

    def __init__(self):
        import sportsedge.runit.dispatch as D
        self.module = D
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = D.pwd.getpwuid
        home = self.tmp.name
        D.pwd.getpwuid = lambda uid, home=home: _Identity(home)
        self.root = D._service_root()
        if not str(self.root).startswith(home):
            raise AssertionError("isolated store escaped the temporary home")
        if os.path.abspath(str(self.root)) == _operator_prefix() or str(self.root).startswith(_operator_prefix() + os.sep):
            raise AssertionError("isolated store is the operator store")
        for name in ("registry", "anchor"):
            path = self.root / name
            path.mkdir(parents=True, mode=0o700)
            os.chmod(path, 0o700)

    def close(self):
        self.module.pwd.getpwuid = self._saved
        self.tmp.cleanup()
        if _GUARD_HITS:
            raise AssertionError("test touched the operator store")


class Dispatch(unittest.TestCase):
    def setUp(self):
        import sportsedge.runit.dispatch as D
        self.home = IsolatedHome()
        self.reg = str(self.home.root / "registry")
        self.anchor = str(self.home.root / "anchor")
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
        os.environ["SPORTSEDGE_AUDIT_TOKENS"] = json.dumps(AUDIT_TOKENS)
        os.environ["SPORTSEDGE_REPLAY"] = "1"
        os.environ.pop("SPORTSEDGE_ANCHOR_DIR", None)
        self._service_now = D._service_now

    def tearDown(self):
        os.environ.pop("SPORTSEDGE_RECEIPT_KEY", None)
        os.environ.pop("SPORTSEDGE_AGENT_TOKENS", None)
        os.environ.pop("SPORTSEDGE_AUDIT_TOKENS", None)
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        os.environ.pop("SPORTSEDGE_ANCHOR_DIR", None)
        import sportsedge.runit.dispatch as D
        D._service_now = self._service_now
        self.home.close()

    def test_missing_odds_holds_and_does_not_project(self):
        inputs = b"{}"
        got = dispatch("NFL", model_sha256=_model("NFL"), odds_snapshot_sha256=_sha(SECRET),
                       inputs_sha256=_sha(inputs), seed=0, odds_bytes=None,
                       inputs_bytes=inputs, agent_id="grok-build",
                       agent_token=TOKENS["grok-build"])
        self.assertEqual(got["status"], "HOLD")
        self.assertIn("MISSING_ODDS_BYTES", got["hold_reasons"])
        self.assertIsNone(got["projections"])
        self.assertIsNone(got["card"])
        self.assertEqual(got["official_counted"], 0)
        self.assertEqual(got["approved_stake_u"], 0)

    def test_odds_mismatch_does_not_retain_private_bytes(self):
        inputs = b"{}"
        got = dispatch("NFL", model_sha256=_model("NFL"), odds_snapshot_sha256="b" * 64,
                       inputs_sha256=_sha(inputs), seed=0, odds_bytes=SECRET,
                       inputs_bytes=inputs, agent_id="grok-build",
                       agent_token=TOKENS["grok-build"])
        self.assertIn("ODDS_SNAPSHOT_MISMATCH", got["hold_reasons"])
        blob = json.dumps(got).encode()
        self.assertNotIn(b"DK-PRIVATE-LINE", blob)
        self.assertFalse(got["private_bytes_retained"])

    def test_nfl_two_calls_share_one_execution_and_hold_the_card(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        import sportsedge.runit.dispatch as D
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            second = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertTrue(second["duplicate"])
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertEqual(first["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertEqual(second["projections"], first["projections"])
        self.assertIsNone(first["card"])
        self.assertIn("PRICING_NOT_WIRED", first["hold_reasons"])
        self.assertEqual(first["official_counted"], 0)
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(first).encode())
        stored = [path for path in Path(self.reg).iterdir()
                  if path.is_file() and path.name not in {".lock", "audit.jsonl", "audit.head"}]
        self.assertEqual(len(stored), 1)
        self.assertEqual(os.stat(stored[0]).st_mode & 0o777, 0o600)

    def test_bad_model_pin_does_not_project(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        kwargs["model_sha256"] = "c" * 64
        got = dispatch(**kwargs)
        self.assertIn("MODEL_PIN_MISMATCH", got["hold_reasons"])
        self.assertIsNone(got["projections"])
        self.assertFalse(got["model_verified"])

    def test_unused_seed_holds(self):
        inputs = b"{}"
        kwargs = _pins("NFL", SECRET, inputs, seed=1)
        got = dispatch(**kwargs)
        self.assertIn("SEED_UNUSED", got["hold_reasons"])
        self.assertIsNone(got["card"])

    def test_cbb_same_hold_for_two_callers(self):
        inputs = b'{"capture":"absent"}'
        kwargs = _pins("CBB", SECRET, inputs)
        first = dispatch(**kwargs)
        second = dispatch(**kwargs)
        self.assertIn("CBB_PRIVATE_CAPTURE_REQUIRED", first["hold_reasons"])
        self.assertTrue(first["model_verified"])
        self.assertIsNone(first["card"])
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["official_counted"], 0)

    def test_a_screenshot_is_stored_and_not_read_as_a_board(self):
        import base64
        import stat
        import struct
        import zlib
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
        raw = b"\x89PNG\r\n\x1a\n"
        raw += chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        raw += chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        raw += chunk(b"IEND", b"")
        sha = hashlib.sha256(raw).hexdigest()
        body = json.dumps({"screenshot_sha256": sha, "screenshot_b64": base64.b64encode(raw).decode()}).encode()
        got = dispatch(**_pins("CBB", SECRET, body))
        self.assertIn("SCREENSHOT_NOT_TRANSCRIBED", got["hold_reasons"])
        self.assertIsNone(got["card"])
        self.assertEqual(got["screenshot_sha256"], sha)
        self.assertTrue(got["screenshot_stored"])
        blob = json.dumps(got)
        self.assertNotIn("screenshot_b64", blob)
        self.assertNotIn(base64.b64encode(raw).decode(), blob)
        path = self.home.root / "screenshots" / sha
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        bad = json.dumps({"screenshot_sha256": "a" * 64, "screenshot_b64": base64.b64encode(raw).decode()}).encode()
        refused = dispatch(**_pins("CBB", SECRET, bad))
        self.assertIn("SCREENSHOT_REJECTED", refused["hold_reasons"])
        self.assertFalse((self.home.root / "screenshots" / ("a" * 64)).exists())

    def test_every_sport_stores_a_screenshot_and_holds_until_transcribed(self):
        # Shared intake: the same private store and the same hold for NFL, CFB, MLB and PGA as CBB.
        import base64
        import struct
        import zlib
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
        raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        raw += chunk(b"IDAT", zlib.compress(b"\x00\x00\xff\x00")) + chunk(b"IEND", b"")
        sha = hashlib.sha256(raw).hexdigest()
        body = json.dumps({"screenshot_sha256": sha, "screenshot_b64": base64.b64encode(raw).decode()}).encode()
        for sport in ("NFL", "CFB", "MLB", "PGA"):
            with self.subTest(sport=sport):
                got = dispatch(**_pins(sport, SECRET, body))
                self.assertIn("SCREENSHOT_NOT_TRANSCRIBED", got["hold_reasons"])
                self.assertIsNone(got["card"])
                self.assertEqual(got["screenshot_sha256"], sha)
                self.assertNotIn(base64.b64encode(raw).decode(), json.dumps(got))
                self.assertEqual((self.home.root / "screenshots" / sha).read_bytes(), raw)
                bad = json.dumps({"screenshot_sha256": "b" * 64, "screenshot_b64": base64.b64encode(raw).decode()}).encode()
                self.assertIn("SCREENSHOT_REJECTED", dispatch(**_pins(sport, SECRET, bad))["hold_reasons"])

    def test_each_sport_has_one_canonical_engine_and_no_silent_fallback(self):
        # Owner rule (Dec 17): one official execution path per sport. A request that names
        # any other engine holds; it is never rerouted to a different engine.
        import sportsedge.runit.dispatch as D
        self.assertEqual(set(D.CANONICAL_ENGINE), {"NFL", "CBB", "CFB", "MLB", "PGA"})
        for sport in ("NFL", "CBB", "CFB", "MLB", "PGA"):
            with self.subTest(sport=sport):
                body = json.dumps({"engine": "challenger_x"}).encode()
                got = dispatch(**_pins(sport, SECRET, body))
                self.assertEqual(got["hold_reasons"], ["ENGINE_NOT_CANONICAL"])
                self.assertIsNone(got.get("card"))
                self.assertEqual(got["canonical_engine"], D.CANONICAL_ENGINE[sport])
                self.assertNotIn("runner", got)
        named = json.dumps({"engine": D.CANONICAL_ENGINE["PGA"]}).encode()
        got = dispatch(**_pins("PGA", SECRET, named))
        self.assertNotIn("ENGINE_NOT_CANONICAL", got["hold_reasons"])
        self.assertEqual(got["canonical_engine"], D.CANONICAL_ENGINE["PGA"])

    def test_every_receipt_carries_the_acceptance_block_and_a_repeat_returns_it(self):
        from sportsedge.runit import acceptance as A
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        first = dispatch(**kwargs)
        kwargs["agent_id"], kwargs["agent_token"] = "muse", TOKENS["muse"]
        second = dispatch(**kwargs)
        self.assertEqual(set(first["acceptance"]["sections"]), set(A.SECTIONS))
        self.assertEqual(first["acceptance"]["sections"]["receipt_id"], first["request_key"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["acceptance"], second["acceptance"])
        self.assertNotIn("acceptance_card", first)

    def test_cbb_card_rows_keep_the_event_id_and_not_the_price(self):
        import sportsedge.runit.dispatch as D
        card = {"rows": [{
            "game_id": "401234567",
            "season": "2026",
            "tipoff_utc": "2026-12-16T23:00:00Z",
            "status": "PROJECTED",
            "markets": [{
                "market": "spread",
                "status": "PRICED_PAPER",
                "quote": {"price_a": -110, "price_b": -110, "line": -3.5},
            }],
        }]}
        extra = {
            "ladders": [
                {"game_id": "401234567", "kind": "alt_spread", "line": -7.5, "price": (-110, -110)},
                {"game_id": "401234567", "kind": "alt_spread", "line": -1.5, "price": (-110, -110)},
            ],
            "c1h_shadow": {"rows": [{
                "game_id": "401234567", "market": "SPREAD", "line": -1.5,
                "status": "C1H_ON_CARD_UNVALIDATED", "sides": ("home", "away"),
                "price_home": -110, "price_away": -110,
            }]},
        }
        paper, offers = D._cbb_paper(card, extra)
        blob = json.dumps(paper)
        self.assertEqual([row["market"] for row in paper], ["spread", "alt_spread", "alt_spread", "1h_spread"])
        self.assertEqual([row["line"] for row in paper if row["market"] == "alt_spread"], [-7.5, -1.5])
        self.assertTrue(all(row["status"] != "on_card" for row in paper))
        self.assertNotIn("-110", blob)
        self.assertNotIn("quote", blob)
        self.assertNotIn("price_a", blob)
        raw = D._offer_bytes(offers)
        self.assertEqual(len(offers), 4)
        held_card, held_offers = D._cbb_paper({"rows": []}, {
            "quotes_unmatched": [("Away @ Home", "SPREAD",
                                  "UNSUPPORTED_PERIOD: full-game model cannot price period quote")],
            "second_half_projections": [{"game_id": "401234567", "status": "PROJECTED_H2_MEAN_RESEARCH",
                                         "home_points": 34.2, "away_points": 31.1}],
        })
        blob = json.dumps(held_card)
        self.assertEqual([row["status"] for row in held_card], ["HELD", "HELD"])
        self.assertEqual(held_card[1]["market"], "2h")
        self.assertNotIn("34.2", blob)
        self.assertNotIn("-110", blob)
        self.assertEqual(held_offers, [])
        self.assertIn("-110", raw.decode())
        self.assertNotIn(raw.decode(), blob)

    def test_cfb_mlb_pga_call_the_native_gate_and_hold(self):
        inputs = {
            "CFB": b"{}",
            "MLB": b"{}",
            "PGA": b"{}",
        }
        expected = {
            "CFB": "CFB_INTAKE_REQUIRED",
            "MLB": "MLB_INPUT_REQUIRED",
            "PGA": "PGA_SNAPSHOT_REQUIRED",
        }
        for sport, raw in inputs.items():
            kwargs = _pins(sport, SECRET, raw)
            first = dispatch(**kwargs)
            second = dispatch(**kwargs)
            self.assertIn(expected[sport], first["hold_reasons"])
            self.assertIsNone(first["card"])
            self.assertEqual(first["official_counted"], 0)
            self.assertEqual(first["result_sha256"], second["result_sha256"])
            self.assertTrue(second["duplicate"])
            self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(first).encode())

    def test_tampered_registry_does_not_return_a_card(self):
        inputs = b"{}"
        kwargs = _pins("CBB", SECRET, inputs)
        first = dispatch(**kwargs)
        path = next(item for item in Path(self.reg).iterdir()
                    if item.is_file() and item.name not in {".lock", "audit.jsonl", "audit.head"})
        path.write_bytes(path.read_bytes().replace(b"HOLD", b"CARD"))
        second = dispatch(**kwargs)
        self.assertEqual(second["status"], "HOLD")
        self.assertIn("CBB_PRIVATE_CAPTURE_REQUIRED", second["hold_reasons"])
        self.assertIsNone(second["card"])
        self.assertNotIn("CARD", second["status"])
        self.assertEqual(second["result_sha256"], first["result_sha256"])
        self.assertTrue(any((Path(self.reg) / "quarantine").iterdir()))
        self.assertIn("REGISTRY_TAMPER", (Path(self.reg) / "audit.jsonl").read_text())

    def test_unauthorized_agent_does_not_execute(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        kwargs["agent_id"] = "stranger"
        got = dispatch(**kwargs)
        self.assertIn("UNAUTHORIZED_AGENT", got["hold_reasons"])
        self.assertIsNone(got["card"])
        self.assertFalse(Path(self.reg).joinpath("audit.jsonl").exists())
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(got).encode())

    def test_stale_capture_does_not_project(self):
        import sportsedge.runit.dispatch as D
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        D._service_now = lambda: datetime(2026, 12, 15, tzinfo=timezone.utc)
        inputs = json.dumps({
            "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
            "captured_utc": "2026-12-01T00:00:00Z",
        }).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            got = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 0)
        self.assertIn("STALE_CAPTURE", got["hold_reasons"])
        self.assertIsNone(got["projections"])
        self.assertFalse(got["persisted"])

    def test_missing_capture_time_is_not_treated_as_fresh(self):
        import sportsedge.runit.dispatch as D
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        D._service_now = lambda: datetime(2026, 12, 15, tzinfo=timezone.utc)
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            missing = dispatch(**kwargs)
            bad = json.dumps({
                "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                "captured_utc": "not-a-time",
            }).encode()
            bad_pins = _pins("NFL", SECRET, bad)
            invalid = dispatch(**bad_pins)
            future = json.dumps({
                "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                "captured_utc": "2026-12-16T00:00:00Z",
            }).encode()
            future_pins = _pins("NFL", SECRET, future)
            ahead = dispatch(**future_pins)
        finally:
            D._nfl_projections = real
        for got in (missing, invalid, ahead):
            self.assertIn("FRESHNESS_EVIDENCE_MISSING", got["hold_reasons"])
            self.assertNotIn("STALE_CAPTURE", got["hold_reasons"])
            self.assertFalse(got["persisted"])
            self.assertIsNone(got["projections"])
        self.assertEqual(calls["n"], 0)
        self.assertFalse(any(item.name not in {".lock", "audit.jsonl", "audit.head"} for item in Path(self.reg).iterdir()))

    def test_service_replay_is_not_an_agent_argument(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        with self.assertRaises(TypeError):
            dispatch(**kwargs, now_utc=datetime(2026, 12, 15, tzinfo=timezone.utc), max_age_seconds=3600)
        with self.assertRaises(TypeError):
            dispatch(**kwargs, replay_authorized=True)
        got = dispatch(**kwargs)
        self.assertEqual(got["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertNotIn("replay_authorized", got)
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            held = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 0)
        self.assertIn("FRESHNESS_EVIDENCE_MISSING", held["hold_reasons"])
        self.assertIsNone(held["projections"])
        self.assertFalse(held["persisted"])

    def test_nfl_board_is_priced_by_the_native_runner_and_redacted(self):
        board = {"games": [{
            "book": "DK", "away": "ARI", "home": "SEA",
            "spread": -3, "sp_a": -110, "sp_h": -110, "total": 44.5, "o": -110, "u": -110,
            "ml_a": 130, "ml_h": -150, "h1_spread": -1.5, "h1_a": -110, "h1_h": -110,
            "h1_total": 22.5, "h1_o": -110, "h1_u": -110, "h1_ml_a": 120, "h1_ml_h": -140,
        }], "props": []}
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                             "board": board}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        first = dispatch(**kwargs)
        second = dispatch(**kwargs)
        self.assertEqual(first["runner"], "runit_nfl.run")
        self.assertIn("PAPER_NOT_CERTIFIED", first["hold_reasons"])
        self.assertIsNone(first["card"])
        self.assertTrue(first["paper_rows"])
        self.assertTrue(all(set(row) <= {"game", "market", "selection", "status"} for row in first["paper_rows"]))
        self.assertTrue(all("price_sha256" not in row and "odds" not in row for row in first["paper_rows"]))
        self.assertEqual(first["official_counted"], 0)
        self.assertGreater(len(first["probabilities"]), 0)
        self.assertEqual(first["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertTrue(second["duplicate"])
        blob = json.dumps(first)
        self.assertNotIn("-110", blob)
        self.assertNotIn("DK-PRIVATE-LINE", blob)
        self.assertNotIn("\"odds\"", blob)
        self.assertTrue(first["private_bytes_retained"])
        offer = self.home.root / "offers" / first["request_key"]
        self.assertTrue(offer.is_file())
        self.assertEqual(offer.stat().st_mode & 0o777, 0o600)
        hidden = offer.read_text()
        self.assertIn("-110", hidden)
        self.assertNotIn("DK-PRIVATE-LINE", hidden)
        self.assertNotIn(hidden, blob)

    def test_a_stored_receipt_is_not_a_graded_card(self):
        from sportsedge.runit.grade import grade
        board = {"games": [{
            "book": "DK", "away": "ARI", "home": "SEA",
            "spread": -3, "sp_a": -110, "sp_h": -110, "total": 44.5, "o": -110, "u": -110,
            "ml_a": 130, "ml_h": -150, "h1_spread": -1.5, "h1_a": -110, "h1_h": -110,
            "h1_total": 22.5, "h1_o": -110, "h1_u": -110, "h1_ml_a": 120, "h1_ml_h": -140,
        }], "props": []}
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                             "board": board}).encode()
        first = dispatch(**_pins("NFL", SECRET, inputs))
        raw = (Path(self.reg) / first["request_key"]).read_bytes()
        espn = json.dumps({"sport": "NFL", "source": "espn"}).encode()
        other = json.dumps({"sport": "NFL", "source": "nflverse"}).encode()

        def pins(card):
            return {
                "agent_id": "grok-build", "agent_token": TOKENS["grok-build"],
                "card_sha256": hashlib.sha256(card).hexdigest(), "card_bytes": card,
                "primary_sha256": hashlib.sha256(espn).hexdigest(), "primary_bytes": espn,
                "second_sha256": hashlib.sha256(other).hexdigest(), "second_bytes": other,
            }

        stored = grade("NFL", **pins(raw))
        self.assertIn("PRIVATE_PRICE_HELD", stored["hold_reasons"])
        self.assertNotIn("-110", json.dumps(stored))
        self.assertEqual(stored["official_counted"], 0)
        self.assertFalse(stored["persisted"])
        self.assertIsNone(stored["card"])
        cbb_primary = json.dumps({"sport": "CBB", "source": "espn"}).encode()
        cbb_second = json.dumps({"sport": "CBB", "source": "cbbd"}).encode()
        wrong = grade("CBB", **dict(
            pins(raw),
            primary_bytes=cbb_primary, primary_sha256=hashlib.sha256(cbb_primary).hexdigest(),
            second_bytes=cbb_second, second_sha256=hashlib.sha256(cbb_second).hexdigest()))
        self.assertIn("RECEIPT_SPORT_MISMATCH", wrong["hold_reasons"])
        self.assertEqual(wrong["graded"], 0)
        self.assertNotIn("-110", json.dumps(wrong))
        self.assertNotIn("-110", raw.decode())
        self.assertEqual(len(json.loads(raw.decode())["offers_mac"]), 64)
        from sportsedge.runit.dispatch import audit_registry
        clean = audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertEqual(clean["evidence"], "CLEAN")
        self.assertNotIn("-110", json.dumps(clean))
        offer = self.home.root / "offers" / first["request_key"]
        pending = self.home.root / "offers" / (first["request_key"] + ".pending")
        pending.write_bytes(b"pending\n")
        os.chmod(pending, 0o600)
        leftover = audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertIn("AUDIT_OFFER_PENDING", leftover["hold_reasons"])
        self.assertNotIn("-110", json.dumps(leftover))
        pending.unlink()
        flipped_offer = bytearray(offer.read_bytes())
        flipped_offer[-2] ^= 1
        offer.write_bytes(flipped_offer)
        mismatched = grade("NFL", **pins(raw))
        self.assertIn("OFFER_MISMATCH", mismatched["hold_reasons"])
        self.assertNotIn("-110", json.dumps(mismatched))
        self.assertEqual(mismatched["graded"], 0)
        audited = audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertIn("AUDIT_OFFER_MISMATCH", audited["hold_reasons"])
        self.assertNotIn("-110", json.dumps(audited))
        offer.unlink()
        missing = grade("NFL", **pins(raw))
        self.assertIn("PAPER_ROWS_UNPRICED", missing["hold_reasons"])
        self.assertEqual(missing["graded"], 0)
        forged = b'{"selections":[{"sport":"NFL","market":"moneyline","price":-110}]}'
        self.assertIn("RECEIPT_NOT_SIGNED", grade("NFL", **pins(forged))["hold_reasons"])
        flipped = bytearray(raw)
        flipped[-2] ^= 1
        self.assertIn("RECEIPT_NOT_SIGNED", grade("NFL", **pins(bytes(flipped)))["hold_reasons"])
        plain = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        second = dispatch(**_pins("NFL", SECRET, plain))
        raw2 = (Path(self.reg) / second["request_key"]).read_bytes()
        bare = grade("NFL", **pins(raw2))
        self.assertIn("CARD_NOT_IN_RECEIPT", bare["hold_reasons"])
        self.assertEqual(bare["graded"], 0)
        self.assertFalse(bare["persisted"])

    def test_an_offer_left_before_the_receipt_is_not_rerun(self):
        import sportsedge.runit.dispatch as D
        calls = []
        real_execute = D._execute
        real_store = D._store

        def counting(*args, **kwargs):
            calls.append(1)
            return real_execute(*args, **kwargs)

        def interrupt(*args, **kwargs):
            raise RuntimeError("interrupt after the sidecar write")

        board = {"games": [{
            "book": "DK", "away": "ARI", "home": "SEA",
            "spread": -3, "sp_a": -110, "sp_h": -110, "total": 44.5, "o": -110, "u": -110,
            "ml_a": 130, "ml_h": -150, "h1_spread": -1.5, "h1_a": -110, "h1_h": -110,
            "h1_total": 22.5, "h1_o": -110, "h1_u": -110, "h1_ml_a": 120, "h1_ml_h": -140,
        }], "props": []}
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                             "board": board}).encode()
        try:
            D._store = interrupt
            with self.assertRaises(RuntimeError):
                dispatch(**_pins("NFL", SECRET, inputs))
            D._store = real_store
            D._execute = counting
            again = dispatch(**_pins("NFL", SECRET, inputs))
            self.assertIn("OFFER_ORPHAN", again["hold_reasons"])
            self.assertEqual(calls, [])
            self.assertFalse(again["persisted"])
            self.assertEqual(again["official_counted"], 0)
            offer_dir = self.home.root / "offers"
            self.assertTrue(any(offer_dir.iterdir()))
            audited = D.audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
            self.assertIn("AUDIT_OFFER_ORPHAN", audited["hold_reasons"])
            self.assertNotIn("-110", json.dumps(audited))
            self.assertNotIn("-110", json.dumps(again))
        finally:
            D._store = real_store
            D._execute = real_execute

    def test_a_signed_board_settles_once_when_both_finals_agree(self):
        from sportsedge.runit.grade import grade
        board = {"games": [{
            "book": "DK", "away": "ARI", "home": "SEA",
            "spread": -3, "sp_a": -110, "sp_h": -110, "total": 44.5, "o": -110, "u": -110,
            "ml_a": 130, "ml_h": -150, "h1_spread": -1.5, "h1_a": -110, "h1_h": -110,
            "h1_total": 22.5, "h1_o": -110, "h1_u": -110, "h1_ml_a": 120, "h1_ml_h": -140,
        }], "props": []}
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                             "board": board}).encode()
        first = dispatch(**_pins("NFL", SECRET, inputs))
        raw = (Path(self.reg) / first["request_key"]).read_bytes()
        event = {"sport": "NFL", "status": "final", "event_id": "ARI@SEA",
                 "home_team": "SEA", "away_team": "ARI", "home_score": 24, "away_score": 17,
                 "home_periods": [7, 7, 3, 7], "away_periods": [0, 7, 3, 7]}
        espn = json.dumps({"sport": "NFL", "source": "espn", "events": [event]}).encode()
        other = json.dumps({"sport": "NFL", "source": "nflverse", "events": [event]}).encode()

        def pins(card, primary, second):
            return {
                "agent_id": "grok-build", "agent_token": TOKENS["grok-build"],
                "card_sha256": hashlib.sha256(card).hexdigest(), "card_bytes": card,
                "primary_sha256": hashlib.sha256(primary).hexdigest(), "primary_bytes": primary,
                "second_sha256": hashlib.sha256(second).hexdigest(), "second_bytes": second,
            }

        conflict_event = dict(event, home_score=10, home_periods=[3, 7, 0, 0])
        conflict = json.dumps({"sport": "NFL", "source": "nflverse", "events": [conflict_event]}).encode()
        refused = grade("NFL", **pins(raw, espn, conflict))
        self.assertIn("SOURCE_CONFLICT", refused["hold_reasons"])
        self.assertEqual(refused["graded"], 0)
        self.assertFalse((self.home.root / "grades" / first["request_key"]).exists())
        settled = grade("NFL", **pins(raw, espn, other))
        self.assertEqual(settled["status"], "PAPER")
        self.assertEqual(settled["graded"], 0)
        self.assertEqual(settled["shadow"], settled["attempted"])
        self.assertGreater(settled["attempted"], 0)
        self.assertEqual(settled["official_counted"], 0)
        self.assertFalse(settled["certified"])
        self.assertIs(settled["sources_independent"], False)
        self.assertFalse(settled["duplicate"])
        self.assertTrue(all(row.get("status") and row["counted"] is False for row in settled["rows"]))
        self.assertNotIn("profit_units", json.dumps(settled))
        self.assertNotIn("units", json.dumps(settled))
        self.assertNotIn("-110", json.dumps(settled))
        private = json.loads((self.home.root / "grades" / first["request_key"]).read_text())
        self.assertEqual(private["units"], 0)
        spreads = [row for row in private["rows"] if row["market"] == "Spread"]
        self.assertEqual(len(spreads), 2)
        self.assertTrue(all(row["counted"] is False for row in spreads))
        self.assertEqual(sum(row["profit_units"] for row in private["rows"] if row["counted"]), 0)
        again = grade("NFL", **pins(raw, other, espn))
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["graded"], 0)
        self.assertNotIn("profit_units", json.dumps(again))
        other_final = dict(event, home_score=31, home_periods=[7, 7, 7, 10])
        changed = json.dumps({"sport": "NFL", "source": "nflverse", "events": [other_final]}).encode()
        blocked = grade("NFL", **pins(raw, espn, changed))
        # The finals are compared before the stored grade, so two disagreeing finals say so.
        self.assertIn("SOURCE_CONFLICT", blocked["hold_reasons"])
        changed_both = json.dumps({"sport": "NFL", "source": "espn", "events": [other_final]}).encode()
        relisted = grade("NFL", **pins(raw, changed_both, changed))
        self.assertIn("GRADE_ALREADY_RECORDED", relisted["hold_reasons"])
        self.assertNotIn("-110", (self.home.root / "grades" / first["request_key"]).read_text())

    def test_cfb_native_runner_is_called_without_network(self):
        inputs = json.dumps({
            "intake": {"injuries": []},   # availability present, so the runner itself is reached
            "cap": {"games": []},
            "now_utc": "2026-12-15T18:00:00Z",
        }).encode()
        kwargs = _pins("CFB", SECRET, inputs)
        got = dispatch(**kwargs)
        self.assertEqual(got["runner"], "cfb_run_it.run")
        self.assertIn("CFB_RUNNER_REFUSED", got["hold_reasons"])
        self.assertIsNone(got["card"])
        self.assertEqual(got["official_counted"], 0)
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(got).encode())

    def test_mlb_native_runner_on_an_empty_slate_holds(self):
        inputs = json.dumps({"games": []}).encode()
        kwargs = _pins("MLB", SECRET, inputs)
        got = dispatch(**kwargs)
        self.assertEqual(got["runner"], "sportsedge_mlb_model.run_card")
        self.assertIn("MLB_UNPRICED", got["hold_reasons"])
        self.assertEqual(got["row_count"], 0)
        self.assertIsNone(got["card"])
        self.assertEqual(got["official_counted"], 0)

    def test_pga_gate_blocks_unverified_provider(self):
        source = SECRET
        snapshot = {
            "provider": "SYNTHETIC",
            "event_id": "fixture",
            "captured_utc": "2026-12-15T12:00:00Z",
            "event_start_utc": "2026-12-15T18:00:00Z",
            "source_sha256": _sha(source),
            "players": [{"player_id": "p1"}, {"player_id": "p2"}],
        }
        inputs = json.dumps({"snapshot": snapshot}).encode()
        kwargs = _pins("PGA", source, inputs)
        first = dispatch(**kwargs)
        second = dispatch(**kwargs)
        self.assertEqual(first["runner"], "snapshot_gate.validate_snapshot")
        self.assertEqual(first["gate_status"], "BLOCKED")
        self.assertIn("PROVIDER_NOT_VERIFIED", first["gate_reasons"])
        self.assertIsNone(first["card"])
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(first).encode())

    def test_second_agent_reuses_the_first_receipt(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        first = dispatch(**kwargs)
        kwargs["agent_id"] = "muse"
        kwargs["agent_token"] = TOKENS["muse"]
        second = dispatch(**kwargs)
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["agent_id"], "grok-build")
        self.assertEqual(second["reader_agent_id"], "muse")
        self.assertNotIn("reader_agent_id", first)
        events = [json.loads(line) for line in (Path(self.reg) / "audit.jsonl").read_text().splitlines() if line]
        stored = next(event for event in events if event["kind"] == "STORED")
        duplicate = next(event for event in events if event["kind"] == "DUPLICATE")
        self.assertEqual(stored["agent_id"], "grok-build")
        self.assertEqual(duplicate["executor_agent_id"], "grok-build")
        self.assertEqual(duplicate["reader_agent_id"], "muse")
        self.assertEqual(duplicate["agent_id"], "grok-build")

    def test_shared_agent_token_is_refused(self):
        shared = dict(TOKENS)
        shared["muse"] = TOKENS["grok-build"]
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(shared)
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        got = dispatch(**_pins("NFL", SECRET, inputs))
        self.assertIn("AGENT_TOKEN_NOT_UNIQUE", got["hold_reasons"])
        self.assertFalse(got["persisted"])
        self.assertIsNone(got["projections"])
        self.assertIsNone(got["card"])
        self.assertEqual(got["official_counted"], 0)
        self.assertEqual(list(Path(self.reg).iterdir()), [])

    def test_a_shared_audit_token_blocks_execution(self):
        audit = dict(AUDIT_TOKENS)
        audit["dot"] = TOKENS["muse"]
        os.environ["SPORTSEDGE_AUDIT_TOKENS"] = json.dumps(audit)
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        got = dispatch(**_pins("NFL", SECRET, inputs))
        self.assertIn("AUDIT_TOKEN_REUSED", got["hold_reasons"])
        self.assertFalse(got["persisted"])
        self.assertIsNone(got["card"])
        self.assertIsNone(got.get("paper_rows"))
        self.assertEqual(got["official_counted"], 0)
        self.assertEqual([item for item in Path(self.reg).iterdir() if item.name != ".lock"], [])
        os.environ["SPORTSEDGE_AUDIT_TOKENS"] = "{"
        broken = dispatch(**_pins("NFL", SECRET, inputs))
        self.assertIn("AUDIT_AUTH_UNAVAILABLE", broken["hold_reasons"])
        self.assertFalse(broken["persisted"])

    def test_audit_rejects_a_broken_receipt_signature(self):
        import re
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        first = dispatch(**_pins("NFL", SECRET, inputs))
        self.assertFalse(first.get("duplicate", False))
        clean = D.audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertEqual(clean["evidence"], "CLEAN")
        self.assertEqual(clean["verified_receipts"], 1)
        self.assertFalse(clean["certified"])
        self.assertFalse(clean["self_certification"])
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(clean).encode())
        reused = D.audit_registry(agent_id="grok-build", agent_token=TOKENS["grok-build"])
        self.assertIn("AUDIT_TOKEN_REUSED", reused["hold_reasons"])
        refused = D.audit_registry(agent_id="muse", agent_token=TOKENS["muse"])
        self.assertIn("UNAUTHORIZED_AUDIT_AGENT", refused["hold_reasons"])
        path = Path(self.reg) / first["request_key"]
        text = path.read_text()
        flipped = re.sub(
            r'"receipt_mac":"([0-9a-f]+)"',
            lambda match: '"receipt_mac":"' + match.group(1)[:-1] + ("0" if match.group(1)[-1] != "0" else "1") + '"',
            text,
            count=1,
        )
        self.assertNotEqual(flipped, text)
        path.write_text(flipped)
        broken = D.audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertIn("AUDIT_EVIDENCE_CORRUPT", broken["hold_reasons"])
        self.assertNotIn("evidence", broken)
        self.assertIsNone(broken["card"])
        self.assertEqual(broken["official_counted"], 0)
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(broken).encode())
        path.unlink()
        missing = D.audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertIn("AUDIT_RECEIPT_MISSING", missing["hold_reasons"])
        self.assertEqual(missing["official_counted"], 0)
        self.assertIsNone(missing["card"])

    def test_wiped_registry_with_a_kept_anchor_is_not_clean(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        first = dispatch(**_pins("NFL", SECRET, inputs))
        self.assertIn("request_key", first)
        for item in Path(self.reg).iterdir():
            if item.is_file():
                item.unlink()
        wiped = D.audit_registry(agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
        self.assertIn("AUDIT_ANCHOR_ORPHAN", wiped["hold_reasons"])
        self.assertNotIn("evidence", wiped)
        self.assertEqual(wiped["official_counted"], 0)
        self.assertIsNone(wiped["card"])

    def test_concurrent_callers_execute_once(self):
        import threading
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        started = threading.Event()
        release = threading.Event()
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            started.set()
            self.assertTrue(release.wait(2))
            return real(raw)

        D._nfl_projections = wrapped
        results = []

        def go():
            kwargs = _pins("NFL", SECRET, inputs)
            results.append(dispatch(**kwargs))

        first = threading.Thread(target=go)
        second = threading.Thread(target=go)
        try:
            first.start()
            self.assertTrue(started.wait(2))
            second.start()
            release.set()
            first.join(3)
            second.join(3)
        finally:
            release.set()
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["result_sha256"], results[1]["result_sha256"])
        self.assertEqual(sorted(item["duplicate"] for item in results), [False, True])

    def test_missing_bytes_do_not_poison_the_later_valid_run(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        kwargs["odds_bytes"] = None
        missed = dispatch(**kwargs)
        self.assertIn("MISSING_ODDS_BYTES", missed["hold_reasons"])
        self.assertFalse(missed["persisted"])
        kwargs["odds_bytes"] = b"not-the-snapshot"
        mismatched = dispatch(**kwargs)
        self.assertIn("ODDS_SNAPSHOT_MISMATCH", mismatched["hold_reasons"])
        self.assertFalse(mismatched["persisted"])
        kwargs["odds_bytes"] = SECRET
        ran = dispatch(**kwargs)
        self.assertEqual(ran["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertTrue(ran["persisted"])
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(ran).encode())
        again = dispatch(**kwargs)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["result_sha256"], ran["result_sha256"])

    def test_stale_hold_does_not_block_a_corrected_capture(self):
        import sportsedge.runit.dispatch as D
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        old = json.dumps({
            "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
            "captured_utc": "2026-12-01T00:00:00Z",
        }).encode()
        fresh = json.dumps({
            "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
            "captured_utc": "2026-12-15T18:00:00Z",
        }).encode()
        D._nfl_projections = wrapped
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        try:
            stale = _pins("NFL", SECRET, old)
            D._service_now = lambda: datetime(2026, 12, 15, tzinfo=timezone.utc)
            held = dispatch(**stale)
            corrected = _pins("NFL", SECRET, fresh)
            D._service_now = lambda: datetime(2026, 12, 15, 18, 30, tzinfo=timezone.utc)
            ran = dispatch(**corrected)
        finally:
            D._nfl_projections = real
        self.assertIn("STALE_CAPTURE", held["hold_reasons"])
        self.assertIsNone(held["projections"])
        self.assertEqual(ran["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertEqual(calls["n"], 1)

    def test_code_change_does_not_reuse_the_old_receipt(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real_proj = D._nfl_projections
        real_pin = D._code_pin

        def wrapped(raw):
            calls["n"] += 1
            return real_proj(raw)

        D._nfl_projections = wrapped
        D._code_pin = lambda sport: "a" * 64
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            D._code_pin = lambda sport: "b" * 64
            kwargs["code_sha256"] = "b" * 64
            second = dispatch(**kwargs)
        finally:
            D._nfl_projections = real_proj
            D._code_pin = real_pin
        self.assertEqual(calls["n"], 2)
        self.assertFalse(second["duplicate"])
        self.assertEqual(first["result_sha256"], second["result_sha256"])
        self.assertNotEqual(first["code_sha256"], second["code_sha256"])
        self.assertNotEqual(first["receipt_mac"], second["receipt_mac"])

    def test_agent_identity_does_not_change_the_result_hash(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            first = _pins("NFL", SECRET, inputs)
            second = _pins("NFL", SECRET, inputs)
            second["agent_id"] = "muse"
            second["agent_token"] = TOKENS["muse"]
            a = dispatch(**first)
            b = dispatch(**second)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertTrue(b["duplicate"])
        self.assertEqual(a["result_sha256"], b["result_sha256"])
        self.assertEqual(a["agent_id"], "grok-build")
        self.assertEqual(b["agent_id"], "grok-build")

    def test_fresh_registry_and_anchor_do_not_execute(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        fresh = tempfile.TemporaryDirectory()
        fresh_reg = Path(fresh.name) / "registry"
        fresh_anchor = Path(fresh.name) / "anchors"
        fresh_reg.mkdir(mode=0o700)
        fresh_anchor.mkdir(mode=0o700)
        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            dispatch(**kwargs)
            os.environ["SPORTSEDGE_ANCHOR_DIR"] = str(fresh_anchor)
            again = dispatch(**kwargs, registry_dir=str(fresh_reg))
            fresh_reg_names = list(fresh_reg.iterdir())
            fresh_anchor_written = (fresh_anchor / "requests.anchor").exists()
        finally:
            os.environ.pop("SPORTSEDGE_ANCHOR_DIR", None)
            D._nfl_projections = real
            fresh.cleanup()
        self.assertEqual(calls["n"], 1)
        self.assertIn("CALLER_PATH_REJECTED", again["hold_reasons"])
        self.assertIsNone(again["projections"])
        self.assertFalse(again["persisted"])
        self.assertEqual(fresh_reg_names, [])
        self.assertFalse(fresh_anchor_written)

    def test_rewritten_service_file_does_not_retarget(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        fresh = tempfile.TemporaryDirectory()
        fresh_reg = Path(fresh.name) / "registry"
        fresh_anchor = Path(fresh.name) / "anchors"
        fresh_reg.mkdir(mode=0o700)
        fresh_anchor.mkdir(mode=0o700)
        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            planted = Path(D.__file__).resolve().with_name("service.json")
            planted.write_text(json.dumps({
                "registry_dir": str(fresh_reg),
                "anchor_dir": str(fresh_anchor),
            }))
            again = dispatch(**kwargs)
            fresh_reg_names = list(fresh_reg.iterdir())
            fresh_anchor_written = (fresh_anchor / "requests.anchor").exists()
        finally:
            planted = Path(D.__file__).resolve().with_name("service.json")
            planted.unlink(missing_ok=True)
            D._nfl_projections = real
            fresh.cleanup()
        self.assertEqual(calls["n"], 1)
        self.assertTrue(again["duplicate"])
        self.assertEqual(first["result_sha256"], again["result_sha256"])
        self.assertEqual(fresh_reg_names, [])
        self.assertFalse(fresh_anchor_written)

    def test_missing_receipt_key_does_not_store(self):
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "too-short"
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        got = dispatch(**kwargs)
        self.assertIn("RECEIPT_KEY_UNAVAILABLE", got["hold_reasons"])
        self.assertFalse(got["persisted"])
        self.assertEqual([item.name for item in Path(self.reg).iterdir()], [])

    def test_stale_clock_is_not_replayed(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({
            "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
            "captured_utc": "2026-12-01T00:00:00Z",
        }).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            D._service_now = lambda: datetime(2026, 12, 15, tzinfo=timezone.utc)
            stale = dispatch(**kwargs)
            D._service_now = lambda: datetime(2026, 12, 1, 0, 10, tzinfo=timezone.utc)
            later = dispatch(**kwargs)
            inside = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertIn("STALE_CAPTURE", stale["hold_reasons"])
        self.assertFalse(stale["persisted"])
        self.assertNotIn("STALE_CAPTURE", later["hold_reasons"])
        self.assertEqual(later["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertTrue(inside["duplicate"])
        self.assertEqual(calls["n"], 1)

    def test_a_fresh_receipt_is_not_returned_to_a_later_stale_clock(self):
        inputs = json.dumps({
            "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
            "captured_utc": "2026-12-15T18:00:00Z",
        }).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        import sportsedge.runit.dispatch as D
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        D._service_now = lambda: datetime(2026, 12, 15, 18, 10, tzinfo=timezone.utc)
        fresh = dispatch(**kwargs)
        D._service_now = lambda: datetime(2026, 12, 20, tzinfo=timezone.utc)
        stale = dispatch(**kwargs)
        self.assertEqual(fresh["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertIn("STALE_CAPTURE", stale["hold_reasons"])
        self.assertIsNone(stale["projections"])
        self.assertFalse(stale.get("duplicate", False))

    def test_moved_receipt_is_not_another_requests_result(self):
        first_inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        second_inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 10, "home_pts": 27, "source": "PINNED"}}}).encode()
        one = _pins("NFL", SECRET, first_inputs)
        two = _pins("NFL", SECRET, second_inputs)
        original = dispatch(**one)
        other = dispatch(**two)
        receipt = next(item for item in Path(self.reg).iterdir()
                       if item.is_file() and item.name not in {".lock", "audit.jsonl", "audit.head"} and item.name == original["request_key"])
        target = Path(self.reg) / other["request_key"]
        target.write_bytes(receipt.read_bytes())
        again = dispatch(**two)
        self.assertEqual(again["projections"], {"ARI@SEA": [10.0, 27.0]})
        self.assertNotEqual(again["inputs_sha256"], original["inputs_sha256"])
        self.assertNotEqual(again["projections"], original["projections"])
        self.assertTrue((Path(self.reg) / "quarantine").is_dir())

    def test_name_alone_is_not_authentication(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        kwargs["agent_id"] = "rocky"
        kwargs["agent_token"] = TOKENS["grok-build"]
        got = dispatch(**kwargs)
        self.assertIn("UNAUTHORIZED_AGENT", got["hold_reasons"])
        self.assertFalse(got["persisted"])

    def test_wrong_code_pin_does_not_count_as_verified(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            kwargs["code_sha256"] = "ab" * 32
            got = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertIn("CODE_PIN_MISMATCH", got["hold_reasons"])
        self.assertFalse(got["model_verified"])
        self.assertFalse(got["persisted"])
        self.assertEqual(calls["n"], 0)

    def test_helper_modules_are_in_the_code_pin(self):
        import sportsedge.runit.dispatch as D
        files = D._closure_files("NFL")
        for name in ("models/common/owner_price_scope.py", "research/risk/v22_configs.py",
                     "models/nfl/game_model_r2/nfl_game_model.py", "models/nfl/game_model_r2/dist.json",
                     "models/nfl/runit_ledger.py"):
            self.assertIn(name, files)
        self.assertIn("sportsedge/runit/dispatch.py", files)
        self.assertNotIn("models/cbb/cbb_run_it.py", files)
        cbb = D._closure_files("CBB")
        self.assertIn("models/cbb/cbb_run_it.py", cbb)
        self.assertNotIn("models/nfl/runit_nfl.py", cbb)
        self.assertIn("research/cbb_hca/evidence_io.py", cbb)
        self.assertIn("research/cbb_hca/cbb_score_factorial.py", cbb)
        self.assertIn("research/cbb_calibration/cal_r1.py", cbb)
        cfb = D._closure_files("CFB")
        self.assertIn("models/cfb/cfb_ledger.py", cfb)
        self.assertIn("models/cfb/cfb_capture_store.py", cfb)

    def test_a_symlink_outside_the_checkout_is_not_pinned(self):
        import ast
        import sportsedge.runit.dispatch as D
        outside = tempfile.NamedTemporaryFile(delete=False)
        outside.write(b"outside\n")
        outside.close()
        link = D.ROOT / "research" / "cbb_hca" / "_pin_probe_link.py"
        link.symlink_to(outside.name)
        try:
            node = ast.parse("from ._pin_probe_link import thing").body[0]
            missing = []
            pending = []
            D._resolve_relative(
                D.ROOT / "research" / "cbb_hca" / "collect_sidecar.py",
                node, pending, set(), missing,
            )
        finally:
            link.unlink(missing_ok=True)
            os.unlink(outside.name)
        self.assertEqual(pending, [])
        self.assertTrue(any(item.endswith(":OUTSIDE_CHECKOUT") for item in missing))

    def test_editing_evidence_io_changes_the_cbb_pin(self):
        import sportsedge.runit.dispatch as D
        path = D.ROOT / "research" / "cbb_hca" / "evidence_io.py"
        original = path.read_bytes()
        before = D._code_pin("CBB")
        try:
            path.write_bytes(original + b"\n")
            self.assertNotEqual(D._code_pin("CBB"), before)
        finally:
            path.write_bytes(original)
        self.assertEqual(D._code_pin("CBB"), before)

    def test_dirty_pinned_file_does_not_execute(self):
        import sportsedge.runit.dispatch as D
        path = D.ROOT / "research" / "cbb_hca" / "evidence_io.py"
        original = path.read_bytes()
        inputs = b'{"captured_utc":"2026-12-16T12:00:00Z"}'
        try:
            path.write_bytes(original + b"\n# dirty-pin-probe\n")
            kwargs = _pins("CBB", SECRET, inputs)
            kwargs["code_sha256"] = D._code_pin("CBB")
            kwargs["commit_sha"] = D._head_commit()
            got = dispatch(**kwargs)
        finally:
            path.write_bytes(original)
        self.assertIn("DIRTY_PINNED_TREE", got["hold_reasons"])
        self.assertFalse(got["model_verified"])
        self.assertFalse(got["persisted"])
        self.assertIsNone(got["card"])

    def test_unresolved_relative_import_does_not_execute(self):
        import ast
        import sportsedge.runit.dispatch as D
        node = ast.parse("from .missing_pin_module import thing").body[0]
        missing = []
        D._resolve_relative(D.ROOT / "research" / "cbb_hca" / "collect_sidecar.py", node, [], set(), missing)
        self.assertTrue(any(item.endswith(":1:missing_pin_module") for item in missing))
        inputs = b'{"captured_utc":"2026-12-16T12:00:00Z"}'
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        def boom(sport):
            raise D.PinUnresolved(("research/cbb_hca/collect_sidecar.py:1:missing_pin_module",))

        saved = D._closure_files
        kwargs = _pins("NFL", SECRET, inputs)
        D._nfl_projections = wrapped
        D._closure_files = boom
        try:
            got = dispatch(**kwargs)
        finally:
            D._closure_files = saved
            D._nfl_projections = real
        self.assertIn("CODE_PIN_UNRESOLVED", got["hold_reasons"])
        self.assertEqual(calls["n"], 0)
        self.assertFalse(got["persisted"])

    def test_a_different_key_does_not_replay_or_discard(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        first = dispatch(**kwargs)
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "another-receipt-key"
        try:
            blocked = dispatch(**kwargs)
        finally:
            os.environ["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
        self.assertIn("KEY_ID_MISMATCH", blocked["hold_reasons"])
        self.assertFalse(blocked["persisted"])
        self.assertTrue((Path(self.reg) / first["request_key"]).is_file())
        again = dispatch(**kwargs)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["result_sha256"], first["result_sha256"])

    def test_deleted_receipt_is_logged_and_held(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            (Path(self.reg) / first["request_key"]).unlink()
            second = dispatch(**kwargs)
            third = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertIn("RECEIPT_MISSING", second["hold_reasons"])
        self.assertIn("RECEIPT_MISSING", third["hold_reasons"])
        self.assertFalse(second["persisted"])
        self.assertFalse(second.get("duplicate", False))
        self.assertIsNone(second["projections"])
        self.assertFalse((Path(self.reg) / first["request_key"]).exists())
        self.assertIn("RECEIPT_MISSING", (Path(self.reg) / "audit.jsonl").read_text())

    def test_deleted_receipt_and_audit_tail_does_not_rerun(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            dispatch(**kwargs)
            (Path(self.reg) / first["request_key"]).unlink()
            log = Path(self.reg) / "audit.jsonl"
            kept = log.read_bytes().splitlines()[:-1]
            log.write_bytes(b"\n".join(kept) + (b"\n" if kept else b""))
            again = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertIn("AUDIT_CHAIN_BROKEN", again["hold_reasons"])
        self.assertIsNone(again["projections"])
        self.assertFalse(again["persisted"])
        self.assertFalse((Path(self.reg) / first["request_key"]).exists())

    def test_wiped_receipt_log_and_head_does_not_rerun(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            dispatch(**kwargs)
            (Path(self.reg) / first["request_key"]).unlink()
            (Path(self.reg) / "audit.jsonl").unlink()
            (Path(self.reg) / "audit.head").unlink()
            again = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        anchor = Path(self.anchor) / "requests.anchor"
        self.assertEqual(calls["n"], 1)
        self.assertIn("AUDIT_ANCHOR_BROKEN", again["hold_reasons"])
        self.assertIsNone(again["projections"])
        self.assertFalse(again["persisted"])
        self.assertTrue(anchor.is_file())
        self.assertNotIn(b"DK-PRIVATE-LINE", anchor.read_bytes())

    def test_deleted_anchor_does_not_rerun(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            dispatch(**kwargs)
            anchor = Path(self.anchor) / "requests.anchor"
            anchor.unlink()
            again = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertIn("AUDIT_ANCHOR_BROKEN", again["hold_reasons"])
        self.assertIsNone(again["projections"])
        self.assertFalse(again["persisted"])

    def test_deleted_registry_directory_does_not_rerun(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            dispatch(**kwargs)
            shutil.rmtree(self.reg)
            Path(self.reg).mkdir(mode=0o700)
            again = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertIn("AUDIT_ANCHOR_BROKEN", again["hold_reasons"])
        self.assertIsNone(again["projections"])
        self.assertFalse(again["persisted"])
        self.assertTrue((Path(self.anchor) / "requests.anchor").is_file())

    def test_missing_anchor_dir_does_not_execute(self):
        import sportsedge.runit.dispatch as D
        shutil.rmtree(self.anchor)
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            got = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 0)
        self.assertIn("ANCHOR_UNAVAILABLE", got["hold_reasons"])
        self.assertFalse(got["persisted"])
        self.assertFalse(Path(self.anchor).exists())

    def test_anchor_inside_registry_tree_is_rejected(self):
        import sportsedge.runit.dispatch as D
        registry = Path(self.reg).resolve()
        anchor = Path(self.anchor).resolve()
        self.assertFalse(D._anchor_rejected(registry, anchor))
        self.assertFalse(str(anchor).startswith(str(registry) + os.sep))
        nested = registry / "nested-anchor"
        self.assertTrue(D._anchor_rejected(registry, nested))

    def test_world_writable_anchor_dir_is_rejected(self):
        import sportsedge.runit.dispatch as D
        os.chmod(self.anchor, 0o777)
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            got = dispatch(**kwargs)
        finally:
            os.chmod(self.anchor, 0o700)
            D._nfl_projections = real
        self.assertEqual(calls["n"], 0)
        self.assertIn("ANCHOR_NOT_INDEPENDENT", got["hold_reasons"])
        self.assertFalse(got["persisted"])

    def test_second_worktree_does_not_execute(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        first = dispatch(**kwargs)
        parent = Path(tempfile.mkdtemp(prefix="se-store-checkout-"))
        checkout = parent / "checkout"
        added = False
        try:
            created = subprocess.run(
                ["git", "-C", str(D.ROOT), "worktree", "add", "--detach", str(checkout), "HEAD"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            added = True
            status = subprocess.run(
                ["git", "-C", str(checkout), "status", "--porcelain"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(status.stdout, "")
            blob = subprocess.run(
                ["git", "-C", str(checkout), "rev-parse", "HEAD:sportsedge/runit/dispatch.py"],
                capture_output=True, text=True, check=False,
            )
            hashed = subprocess.run(
                ["git", "-C", str(checkout), "hash-object", "sportsedge/runit/dispatch.py"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(blob.stdout.strip(), hashed.stdout.strip())
            env = os.environ.copy()
            env["PYTHONPATH"] = str(checkout)
            env["SPORTSEDGE_REPLAY"] = "1"
            env.pop("SPORTSEDGE_ANCHOR_DIR", None)
            env.pop("HOME", None)
            script = (
                "import io,json,os,pwd,sys\n"
                "real_home = pwd.getpwuid(os.getuid()).pw_dir\n"
                "forbidden = os.path.abspath(os.path.join(real_home, '.local', 'share', 'sportsedge', 'runit'))\n"
                "def blocked(path):\n"
                "    if isinstance(path, int):\n"
                "        return False\n"
                "    try:\n"
                "        raw = os.path.abspath(os.fspath(path))\n"
                "    except (TypeError, ValueError):\n"
                "        return False\n"
                "    return raw == forbidden or raw.startswith(forbidden + os.sep)\n"
                "real_open = io.open\n"
                "def guard_open(file, *args, **kwargs):\n"
                "    if blocked(file):\n"
                "        raise PermissionError('OPERATOR_STORE_BLOCKED')\n"
                "    return real_open(file, *args, **kwargs)\n"
                "io.open = guard_open\n"
                "real_scan = os.scandir\n"
                "def guard_scan(path='.'):\n"
                "    if blocked(path):\n"
                "        raise PermissionError('OPERATOR_STORE_BLOCKED')\n"
                "    return real_scan(path)\n"
                "os.scandir = guard_scan\n"
                "home = sys.argv[2]\n"
                "class Identity:\n"
                "    def __init__(self, directory):\n"
                "        self.pw_dir = directory\n"
                "        self.pw_uid = os.getuid()\n"
                "pwd.getpwuid = lambda uid, home=home: Identity(home)\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import sportsedge.runit.dispatch as D\n"
                "secret = b'DK-PRIVATE-LINE-DO-NOT-STORE-+110'\n"
                "inputs = json.dumps({'base': {'ARI@SEA': {'away_pts': 20, 'home_pts': 17, 'source': 'PINNED'}}}).encode()\n"
                "def sha(raw):\n"
                "    import hashlib\n"
                "    return hashlib.sha256(raw).hexdigest()\n"
                "got = D.dispatch('NFL', model_sha256=sha((D.ROOT / D.WIRED['NFL']).read_bytes()), "
                "odds_snapshot_sha256=sha(secret), inputs_sha256=sha(inputs), seed=0, "
                "odds_bytes=secret, inputs_bytes=inputs, agent_id='grok-build', "
                "agent_token='grok-build-test-token', code_sha256=D._code_pin('NFL'), "
                "commit_sha=D._head_commit())\n"
                "sys.stdout.write(json.dumps({'duplicate': got['duplicate'], 'result_sha256': got['result_sha256'], "
                "'persisted': got['persisted'], 'hold': got['hold_reasons']}))\n"
            )
            proc = subprocess.run(
                [sys.executable, "-c", script, str(checkout), self.home.tmp.name],
                cwd=str(checkout), env=env, capture_output=True, text=True, timeout=120, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            second = json.loads(proc.stdout)
            self.assertTrue(second["duplicate"])
            self.assertEqual(second["result_sha256"], first["result_sha256"])
            self.assertNotIn("DK-PRIVATE-LINE", proc.stdout)
            kinds = [json.loads(line)["kind"] for line in (Path(self.reg) / "audit.jsonl").read_text().splitlines() if line]
            self.assertEqual(kinds.count("STORED"), 1)
        finally:
            if added:
                subprocess.run(
                    ["git", "-C", str(D.ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
            shutil.rmtree(parent, ignore_errors=True)
        self.assertEqual(_GUARD_HITS, [])

    def test_operator_store_is_not_used(self):
        sentinel_home = tempfile.TemporaryDirectory()
        try:
            registry = Path(sentinel_home.name) / ".local" / "share" / "sportsedge" / "runit" / "registry"
            registry.mkdir(parents=True)
            sentinel = registry / "SENTINEL"
            sentinel.write_bytes(b"operator-sentinel")
            for path in (Path(self.reg), Path(self.anchor)):
                if path.exists():
                    shutil.rmtree(path)
                path.mkdir(mode=0o700)
                os.chmod(path, 0o700)
            self.assertEqual(sentinel.read_bytes(), b"operator-sentinel")
            self.assertFalse(str(self.reg).startswith(_operator_prefix()))
            self.assertEqual(_GUARD_HITS, [])
        finally:
            sentinel_home.cleanup()

    def test_deleting_checkout_service_var_does_not_execute(self):
        import sportsedge.runit.dispatch as D
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        checkout_store = Path(D.__file__).resolve().parent / "service-var"
        D._nfl_projections = wrapped
        try:
            if checkout_store.exists():
                shutil.rmtree(checkout_store)
            checkout_store.mkdir(mode=0o700)
            kwargs = _pins("NFL", SECRET, inputs)
            first = dispatch(**kwargs)
            shutil.rmtree(checkout_store)
            again = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
            if checkout_store.exists():
                shutil.rmtree(checkout_store)
        self.assertEqual(calls["n"], 1)
        self.assertFalse(first["duplicate"])
        self.assertTrue(again["duplicate"])
        self.assertEqual(first["result_sha256"], again["result_sha256"])
        self.assertFalse(checkout_store.exists())
        kinds = [json.loads(line)["kind"] for line in (Path(self.reg) / "audit.jsonl").read_text().splitlines() if line]
        self.assertEqual(kinds.count("STORED"), 1)

    def test_truncated_audit_chain_blocks_execution(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        dispatch(**kwargs)
        (Path(self.reg) / "audit.jsonl").write_text('{"kind":"STORED"}\n')
        got = dispatch(**kwargs)
        self.assertIn("AUDIT_CHAIN_BROKEN", got["hold_reasons"])
        self.assertIsNone(got["card"])


if __name__ == "__main__":
    unittest.main()
