"""Synthetic five-sport reproducibility. PAPER / 0u. Not a live certification.

Two calls with the same pinned input must share one canonical sha256.
NFL projections come from build_forecasts and are not priced.
CBB is the existing synthetic fixture card.
CFB checks lane-cap ranking on a fixed row list, not a full slate.
MLB checks no-vig probabilities only.
PGA checks the snapshot gate, which blocks an unverified feed.
None of these are a private DraftKings card, and none are official.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "models" / "cbb", ROOT / "models" / "nfl",
              ROOT / "models" / "cfb", ROOT / "models" / "mlb", ROOT / "models" / "pga"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import cbbd_paper_card as PC
import test_cbb_run_it as FX
import runit_nfl as NFL
import cfb_run_it as CFB
import sportsedge_mlb_model as MLB
import snapshot_gate as PGA


def _sha(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _paper(sport, scope, body):
    return {
        "sport": sport,
        "scope": scope,
        "certification": "SYNTHETIC_NOT_LIVE",
        "official_counted": 0,
        "approved_stake_u": 0,
        "body": body,
    }


def _nfl():
    forecasts, _audit = NFL.build_forecasts(
        {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}})
    projections = {game: [pts[0], pts[1]] for game, pts in sorted(forecasts.items())}
    return _paper("NFL", "FORECAST_ONLY", {
        "projections": projections,
        "probabilities": None,
        "ranking": [],
        "card": None,
        "hold": "PRICING_NOT_WIRED",
    })


def _cbb():
    with tempfile.TemporaryDirectory() as directory:
        card, _, _ = FX.run(Path(directory) / "out")
    return _paper("CBB", "SYNTHETIC_FIXTURE_CARD", {
        "card_sha256": card["card_sha256"],
        "canonical_sha256": hashlib.sha256(PC.canonical_bytes(card)).hexdigest(),
        "official_counted": card["official_counted"],
        "approved_stake_u": card["approved_stake_u"],
    })


def _cfb():
    rows = [
        {"gameId": "g", "signal": "a", "game": "A @ B", "market": "Spread", "pick": "A"},
        {"gameId": "g", "signal": "b", "game": "A @ B", "market": "Total", "pick": "Over"},
        {"gameId": "g", "signal": "a", "game": "A @ B", "market": "Spread", "pick": "A again"},
    ]
    kept, refused = CFB.lane_caps(copy.deepcopy(rows))
    ranking = [{"rank": row["rank"], "market": row["market"], "pick": row["pick"]} for row in kept]
    return _paper("CFB", "LANE_CAP_RANK_ONLY", {
        "projections": None,
        "probabilities": None,
        "ranking": ranking,
        "refused": [reason for _game, reason in refused],
        "hold": "FULL_SLATE_NOT_FIXTURED",
    })


def _mlb():
    away, home = MLB.no_vig(0.54, 0.50)
    return _paper("MLB", "NO_VIG_ONLY", {
        "projections": None,
        "probabilities": {"away": away, "home": home},
        "ranking": [],
        "card": None,
        "hold": "FULL_SLATE_NOT_FIXTURED",
    })


def _pga():
    source = b"synthetic-pga-no-prices"
    snapshot = {
        "provider": "SYNTHETIC",
        "event_id": "fixture",
        "captured_utc": "2026-12-15T12:00:00Z",
        "event_start_utc": "2026-12-15T18:00:00Z",
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "players": [{"player_id": "p1"}, {"player_id": "p2"}],
    }
    gated = PGA.validate_snapshot(snapshot, source, provider_verified=False)
    return _paper("PGA", "SNAPSHOT_GATE", {
        "projections": None,
        "probabilities": None,
        "ranking": [],
        "card": None,
        "gate": gated,
    })


RUNNERS = {"NFL": _nfl, "CBB": _cbb, "CFB": _cfb, "MLB": _mlb, "PGA": _pga}

# Literal pins. Two runs matching each other is not enough: a drift must fail.
# Synthetic only. Not a live DraftKings card.
EXPECTED_SHA256 = {
    "NFL": "5a3b44fa73d67750b18404a8cc339145d52651096e5e23c21a88779f3a79118b",
    "CBB": "ea9a2bb958ff9f48452e1173f94909aaafd610480995d69da0cd05b97ca73c36",
    "CFB": "b990b77f209875794795df3d5ac81489b1eb183c235ad36c0578a2a5354b10ea",
    "MLB": "e6e10de02f05b3a47ee02ac3258dd414a38451962e7848f6206b1d41e6898d37",
    "PGA": "fbe48d4ed8fba11bb8562f7de798aed6cc276c5401a00e2e58eef644d96e865e",
}
EXPECTED_CBB_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
EXPECTED_CBB_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"


class FiveSportSyntheticRepro(unittest.TestCase):
    def test_each_sport_matches_itself_and_refuses_an_official_claim(self):
        digests = {}
        for sport, run in RUNNERS.items():
            first, second = run(), run()
            self.assertEqual(first["official_counted"], 0)
            self.assertEqual(first["approved_stake_u"], 0)
            self.assertEqual(first["certification"], "SYNTHETIC_NOT_LIVE")
            self.assertEqual(_sha(first), _sha(second))
            self.assertNotEqual(_sha({**first, "official_counted": 1}), _sha(first))
            digests[sport] = _sha(first)
        self.assertEqual(digests, EXPECTED_SHA256)

    def test_nfl_projection_and_cbb_card_are_deterministic(self):
        nfl = _nfl()["body"]
        self.assertEqual(nfl["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertIsNone(nfl["probabilities"])
        self.assertEqual(nfl["ranking"], [])
        self.assertIsNone(nfl["card"])
        cbb = _cbb()["body"]
        self.assertEqual(cbb["official_counted"], 0)
        self.assertEqual(cbb["approved_stake_u"], 0)
        self.assertEqual(cbb["card_sha256"], EXPECTED_CBB_CARD_SHA256)
        self.assertEqual(cbb["canonical_sha256"], EXPECTED_CBB_CANONICAL_SHA256)

    def test_cfb_rank_mlb_probability_and_pga_block_are_stable(self):
        cfb = _cfb()["body"]
        self.assertEqual([row["rank"] for row in cfb["ranking"]], [1, 2])
        self.assertEqual(len(cfb["refused"]), 1)
        mlb = _mlb()["body"]["probabilities"]
        self.assertAlmostEqual(mlb["away"] + mlb["home"], 1.0)
        gate = _pga()["body"]["gate"]
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertIn("PROVIDER_NOT_VERIFIED", gate["reasons"])


if __name__ == "__main__":
    unittest.main()
