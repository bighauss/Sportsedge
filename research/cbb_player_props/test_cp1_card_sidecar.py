import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from models.cbb.test_cbb_run_it import run as run_card
from research.cbb_player_props.cp1_card_sidecar import run


class Sidecar(unittest.TestCase):
    def test_canonical_synthetic_card_and_exact_offer_denominator(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            card, *_ = run_card(work / "canonical")
            card_blob = json.dumps(card).encode()
            root = work / "history"
            root.mkdir()
            def box(day):
                return {"gameId": 90 + day, "teamId": 1, "team": "Synthetic 1", "opponentId": 2,
                        "opponent": "Synthetic 2", "season": 2027, "startDate": f"2026-11-{day:02d}T23:00:00Z",
                        "gameMinutes": 40, "gamePace": 68,
                        "players": [{"athleteId": 7, "name": "Synthetic Player", "minutes": 30, "points": 19,
                                     "rebounds": {"total": 3}, "assists": 2, "threePointFieldGoals": {"made": 1},
                                     "steals": 0, "blocks": 0, "turnovers": 1}]}
            raw = json.dumps([box(i) for i in (12, 14, 17)]).encode()
            (root / "synthetic.json").write_bytes(raw)
            (root / "receipts.jsonl").write_text(json.dumps({"file": "synthetic.json", "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(), "observed_utc": "2026-11-21T13:00:00.000001Z"}))
            one = dict(game_id="9001", team_id="1", opponent_id="2", cbbd_player_id="7",
                       dk_event_id="e1", dk_player_id="book-item-7", availability="CONFIRMED",
                       availability_observed_utc="2026-11-21T14:30:50Z", team="Synthetic 1", opponent="Synthetic 2",
                       period="FG", market="Player Points", line="13.5", price_a="-110", price_b="-110",
                       captured_utc="2026-11-21T14:30:00Z", tipoff_utc="2026-11-21T23:00:00Z",
                       offer_type="MAIN", side_a="OVER", side_b="UNDER")
            offers = [
                one, dict(one, line="15.5", offer_type="ALT"),
                dict(one, period="1H", line="7.5"),
                dict(one, line="12.5", captured_utc="2026-11-21T15:00:01Z"),
                dict(one, line="13", opponent_id="3"),
                dict(one, market="Player Points", line="16"), dict(one, market="points", line="16.0"),
                dict(one, line="14", availability="UNKNOWN"),
            ]
            blob = json.dumps(offers).encode()
            receipt = {"source": "DraftKings", "observed_utc": "2026-11-21T14:31:00Z",
                       "sha256": hashlib.sha256(blob).hexdigest()}
            report = run(card_blob, blob, receipt, root)
            self.assertEqual(report["coverage"], {"1H/pts": {"NO_MODEL_PERIOD": 1},
                "FG/pts": {"ALT_PARLAY_ONLY": 1, "DUPLICATE_ALL_COPIES": 2, "EVENT_MISMATCH": 1,
                           "NO_VERIFIED_AVAILABILITY": 1, "OFFER_CLOCK": 1, "SHADOW_PROJECTED": 1}})
            self.assertEqual(len(report["rows"]), len(offers))
            self.assertIn("p_over", report["rows"][0])
            self.assertNotIn("price_a", report["rows"][0])
            history_receipt = root / "receipts.jsonl"
            before = json.loads(history_receipt.read_text())
            history_receipt.write_text(json.dumps(before | {"observed_utc": "2026-11-21T15:00:00.000001Z"}))
            too_late = run(card_blob, blob, receipt, root)
            self.assertEqual(too_late["history_census"], {"FILE_OBSERVED_AFTER_FREEZE": 1})
            self.assertEqual(too_late["rows"][0]["status"], "NO_CURRENT_SEASON_TEAM_HISTORY")
            self.assertEqual(json.loads(card_blob), card)
            with self.assertRaisesRegex(ValueError, "OFFER_RECEIPT_HASH"):
                run(card_blob, blob + b" ", receipt, root)
