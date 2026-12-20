"""Synthetic CSV-to-native-card alternate quote provenance tests."""
import copy
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_dk_csv_intake as C
import cfb_alt_lines as A
import cfb_run_it_picks as P
import cfb_run_it as R
from test_cfb_alt_lines import proj
from test_cfb_dk_csv_intake import row
from test_cfb_run_it import fixture


class AltQuoteLineage(unittest.TestCase):
    def setUp(self):
        self.cap = fixture()
        self.now = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
        # Reversed listing tests exact home/away orientation, not real quotes.
        self.raw_rows = [
            row("Michigan @ UCLA", "Spread", "-3.5", "-110", "-110", t="08:00 AM"),
            row("Michigan @ UCLA", "Total", "36.5", "-110", "-110", t="08:01 AM"),
            row("Michigan @ UCLA", "Alt Spread", "0.5", "-150", "+125", t="08:05 AM"),
            row("Michigan @ UCLA", "Alt Total", "40.5", "+160", "-195", t="08:06 AM"),
            row("Michigan @ UCLA", "Alt Total", "40.5", "+160", "-195", t="08:07 AM"),
            row("Michigan @ UCLA", "Alt Total", "50.5", "+200", "", t="08:08 AM"),
        ]

    def cli(self):
        with tempfile.TemporaryDirectory() as d:
            board, games, intake = (Path(d)/n for n in ("board.csv", "games.json", "intake.json"))
            with board.open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(self.raw_rows[0]))
                w.writeheader()
                w.writerows(self.raw_rows)
            games.write_text(json.dumps(self.cap["games"][:1]))
            self.assertEqual(C.main([str(board), "--capture-date", "2026-11-21", "--season", "2026",
                                     "--cfbd-games", str(games), "--out", str(intake)]), 0)
            return board.read_bytes(), json.loads(intake.read_text())

    def test_cli_to_card_reconciles_original_rows_and_anchors(self):
        raw, doc = self.cli()
        source_sha = hashlib.sha256(raw).hexdigest()
        doc.update(injuries=[], props=[])
        line = doc["lines"][0]
        self.assertIn("altQuoteLineage", line)
        rows, _ = A.price_alts(proj(), line, R.quote_sanity)
        self.assertTrue(rows)
        for r in rows:
            evidence = r["quote_lineage"]
            self.assertEqual(evidence["status"], "DECLARED_CSV_ROW_REVIEW_ONLY")
            self.assertEqual(evidence["source_csv_sha256"], source_sha)
            self.assertTrue(evidence["orientation_flipped"])
            is_spread = r["market"] == "Alt Spread"
            self.assertEqual(evidence["main"]["normalized_quote"], [3.5, -110, -110] if is_spread else [36.5, -110, -110])
            self.assertEqual(evidence["rung"]["normalized_quote"], [-0.5, 125, -150] if is_spread else [40.5, 160, -195])
            self.assertEqual([o["source_row_index"] for o in evidence["main"]["observations"]], [1] if is_spread else [2])
            self.assertEqual([o["source_row_index"] for o in evidence["rung"]["observations"]], [3] if is_spread else [4, 5])
            for o in evidence["main"]["observations"] + evidence["rung"]["observations"]:
                rr = self.raw_rows[o["source_row_index"] - 1]
                digest = hashlib.sha256(json.dumps(rr, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                self.assertEqual(o["parsed_row_sha256"], digest)
                self.assertEqual(o["source_clock_ct"], rr["capture_time_ct"])
                self.assertEqual(o["captured_utc"], C.capture_utc("2026-11-21", rr["capture_time_ct"]).isoformat())
            self.assertIn(evidence["offered_side"], ("home", "away") if is_spread else ("over", "under"))
        card, projs, withheld, ctx = R.run(doc, copy.deepcopy(self.cap), self.now, lambda *_: self.cap["_weather"])
        record = R.to_doc(card, projs, withheld, doc, self.now, [],
                          observed_max_utc=ctx["observed_max_utc"])
        ranked = [r for r in record["card"]["rows"] if r["market"].startswith("Alt ")]
        self.assertTrue(ranked)
        for r in ranked:
            self.assertIn(r["quote_lineage"], [x["quote_lineage"] for x in rows])
        self.assertEqual(record["card"]["eligibility"]["approved_stake_u"], 0)
        self.assertEqual(record["card"]["lineage"]["forecast_cutoff_utc"], "2026-11-21T14:07:00+00:00")

    def test_declared_alt_observation_at_forecast_cutoff_holds_game(self):
        self.raw_rows[4]["capture_time_ct"] = "11:00 AM"
        _, doc = self.cli()
        doc.update(injuries=[], props=[])
        card, _, withheld, _ = R.run(doc, self.cap, self.now, lambda *_: self.cap["_weather"])
        self.assertFalse(card)
        self.assertTrue(any("LINE_VINTAGE_UNVERIFIABLE" in reason and "at/after forecast cutoff" in reason
                            for _, reason in withheld), withheld)

    def test_legacy_or_changed_quote_not_presented_as_bound(self):
        _, doc = self.cli()
        line = doc["lines"][0]
        original, _ = A.price_alts(proj(), line, R.quote_sanity)
        legacy = copy.deepcopy(line)
        legacy.pop("altQuoteLineage", None)
        old, _ = A.price_alts(proj(), legacy, R.quote_sanity)
        strip = lambda rs: [{k: v for k, v in r.items() if k != "quote_lineage"} for r in rs]
        self.assertEqual(strip(original), strip(old))
        self.assertTrue(all(r["quote_lineage"]["status"] == "NO_RAW_ROW_LINEAGE_REVIEW_ONLY" for r in old))
        tampered = copy.deepcopy(line)
        tampered["altTotals"][0][1] = 150
        changed, _ = A.price_alts(proj(), tampered, R.quote_sanity)
        totals = [r for r in changed if r["market"] == "Alt Total"]
        self.assertTrue(totals)
        self.assertTrue(all(r["quote_lineage"]["status"] == "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY" for r in totals))
        missing = copy.deepcopy(line)
        missing["altQuoteLineage"]["altTotals"]["rungs"][0]["observations"][0].pop("captured_utc")
        priced, _ = A.price_alts(proj(), missing, R.quote_sanity)
        self.assertTrue(all(r["quote_lineage"]["status"] == "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY"
                            for r in priced if r["market"] == "Alt Total"))

    def native_replay_case(self, *, full=False):
        raw, doc = self.cli()
        games = json.dumps(self.cap["games"][:1]).encode()
        doc.update(injuries=[], props=[])
        card, projs, withheld, ctx = R.run(doc, copy.deepcopy(self.cap), self.now,
                                           lambda *_: self.cap["_weather"])
        result = R.to_doc(card, projs, withheld, doc, self.now, [],
                          observed_max_utc=ctx["observed_max_utc"])
        rows = result["card"]["rows"]
        pins = dict(csv_sha256=hashlib.sha256(raw).hexdigest(),
                    games_sha256=hashlib.sha256(games).hexdigest(),
                    forecast_utc=self.now)
        self.assertTrue(any(r["market"].startswith("Alt ") for r in rows))
        return raw, games, result if full else rows, pins

    def test_native_card_alt_row_readback_matches_pinned_originals(self):
        raw, games, rows, pins = self.native_replay_case()
        result = C.verify_alt_card_rows(raw, games, "2026-11-21", rows, **pins)
        self.assertEqual(result["status"], "REPLAY_MATCH_REVIEW_ONLY")
        self.assertEqual(result["verified_alt_rows"], sum(r["market"].startswith("Alt ") for r in rows))
        self.assertEqual(result["official_counted"], 0)
        self.assertEqual(result["csv_sha256"], pins["csv_sha256"])
        self.assertEqual(result["games_sha256"], pins["games_sha256"])
        self.assertEqual(result["capture_date"], "2026-11-21")
        self.assertEqual(result["forecast_utc"], self.now.isoformat())
        self.assertEqual(C.verify_alt_card_rows(raw, games, "2026-11-21", [], **pins)["status"],
                         "NO_ALT_ROWS_REVIEW_ONLY")

    def test_native_card_readback_refuses_changed_identity_and_lineage(self):
        raw, games, rows, pins = self.native_replay_case()
        alt = next(r for r in rows if r["market"].startswith("Alt "))
        changes = (
            ("gameId", 123456), ("game", "Other @ Game"), ("odds", 101),
            ("line", alt["line"] + 1), ("pick", "wrong side"),
            ("kickoff_utc", "2026-11-21T23:55:00+00:00"),
        )
        for key, value in changes:
            with self.subTest(field=key), self.assertRaises(C.IntakeError):
                C.verify_alt_card_rows(raw, games, "2026-11-21", [dict(alt, **{key: value})], **pins)
        for key, value in (("source_row_index", 1), ("parsed_row_sha256", "0"*64),
                           ("source_clock_ct", "01:23 AM"), ("captured_utc", "2026-11-21T13:00:00+00:00")):
            with self.subTest(origin=key):
                changed = copy.deepcopy(alt)
                changed["quote_lineage"]["rung"]["observations"][0][key] = value
                with self.assertRaises(C.IntakeError):
                    C.verify_alt_card_rows(raw, games, "2026-11-21", [changed], **pins)
        with self.assertRaises(C.IntakeError):
            C.verify_alt_card_rows(raw, games, "2026-11-21", [alt, alt], **pins)
        for field, value in (("source_csv_sha256", "f"*64), ("orientation_flipped", False),
                             ("status", "SOURCE_VERIFIED"),
                             ("main", dict(alt["quote_lineage"]["main"], normalized_quote=[1.5, -110, -110]))):
            with self.subTest(lineage=field), self.assertRaises(C.IntakeError):
                changed = dict(alt, quote_lineage=dict(alt["quote_lineage"], **{field: value}))
                C.verify_alt_card_rows(raw, games, "2026-11-21", [changed], **pins)
        for instant in (dt.datetime.fromisoformat(alt["kickoff_utc"]),
                        max(dt.datetime.fromisoformat(o["captured_utc"])
                            for r in (alt["quote_lineage"]["main"], alt["quote_lineage"]["rung"])
                            for o in r["observations"])):
            with self.subTest(bound=instant), self.assertRaises(C.IntakeError):
                C.verify_alt_card_rows(raw, games, "2026-11-21", [alt],
                                       **dict(pins, forecast_utc=instant))

    def test_readback_refuses_changed_source_pins_and_forecast_bounds(self):
        raw, games, rows, pins = self.native_replay_case()
        for board, schedule, kwargs in (
                (raw+b"\n", games, pins), (raw, games+b" ", pins),
                (raw, games, dict(pins, csv_sha256="0"*64)),
                (raw, games, dict(pins, forecast_utc=dt.datetime(2026, 11, 21, 14, 0, tzinfo=dt.timezone.utc))),
                (raw, games, dict(pins, forecast_utc=dt.datetime(2026, 11, 22, tzinfo=dt.timezone.utc)))):
            with self.subTest(pins=kwargs), self.assertRaises(C.IntakeError):
                C.verify_alt_card_rows(board, schedule, "2026-11-21", rows, **kwargs)
        self.assertRaises(C.IntakeError, C.verify_alt_card_rows, raw, games, "2026-11-20", rows, **pins)
        # Even if newly hash-pinned, conflicting fixture claims cannot authenticate an orientation.
        duplicate = self.cap["games"][:1] + [dict(self.cap["games"][0], id=99999)]
        changed = json.dumps(duplicate).encode()
        with self.assertRaises(C.IntakeError):
            C.verify_alt_card_rows(raw, changed, "2026-11-21", rows,
                                   **dict(pins, games_sha256=hashlib.sha256(changed).hexdigest()))

    def test_native_picks_preserve_declared_and_pinned_replay_evidence(self):
        raw, games, doc, pins = self.native_replay_case(full=True)
        card = doc["card"]
        canonical = lambda v: json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False)
        digest = lambda v: hashlib.sha256(canonical(v).encode()).hexdigest()
        replay = dict(pins, raw_csv=raw, raw_games_json=games, capture_date="2026-11-21",
                      card_sha256=digest(card))
        baseline, skips = P.adapt_doc(doc)
        self.assertFalse(skips)
        mapped, skips = P.adapt_doc(doc, alt_replay=replay)
        self.assertFalse(skips)
        self.assertEqual(len(mapped), len(baseline))
        for native, original, typed in zip(card["rows"], baseline, mapped):
            if native["market"] not in C.ALT_SCOPE:
                self.assertEqual(original, typed)
                continue
            self.assertEqual(typed["native_card_row_sha256"], digest(native))
            self.assertEqual(typed["quote_lineage_sha256"], digest(native["quote_lineage"]))
            self.assertEqual(typed["declared_quote_lineage_status"], "DECLARED_CSV_ROW_REVIEW_ONLY")
            self.assertEqual(typed["declared_run_utc"], self.now.isoformat())
            self.assertEqual(typed["declared_input_cutoff_utc"], card["lineage"]["forecast_cutoff_utc"])
            self.assertNotEqual(typed["declared_run_utc"], typed["declared_input_cutoff_utc"])
            self.assertEqual(original["alt_replay_receipt_json"], "")
            receipt = json.loads(typed["alt_replay_receipt_json"])
            self.assertEqual(receipt["status"], "REPLAY_MATCH_REVIEW_ONLY")
            self.assertEqual(receipt["official_counted"], 0)
            self.assertEqual(receipt["card_sha256"], replay["card_sha256"])
            self.assertEqual(receipt["forecast_utc"], self.now.isoformat())
            self.assertEqual({k:v for k,v in typed.items() if k != "alt_replay_receipt_json"},
                             {k:v for k,v in original.items() if k != "alt_replay_receipt_json"})
        # The ordinary CLI also preserves row pins and explicitly lacks replay.
        with tempfile.TemporaryDirectory() as d:
            source, target = (Path(d) / name for name in ("card.json", "picks.csv"))
            source.write_text(json.dumps(doc))
            self.assertEqual(P.main(["--in", str(source), "--out", str(target)]), 0)
            with target.open() as f:
                saved = list(csv.DictReader(f))
            self.assertEqual(saved, baseline)

    def test_picks_default_path_never_promotes_missing_or_untrusted_lineage(self):
        _, _, doc, _ = self.native_replay_case(full=True)
        alt = next(r for r in doc["card"]["rows"] if r["market"] in C.ALT_SCOPE)
        legacy = copy.deepcopy(alt)
        legacy.pop("quote_lineage")
        forged = dict(alt, quote_lineage={"status": "SOURCE_VERIFIED"})
        main = dict(legacy, market="Total", pick="Over 36.5")
        doc["card"]["rows"] = [legacy, forged, main]
        mapped, skips = P.adapt_doc(doc)
        self.assertFalse(skips)
        self.assertEqual([r["declared_quote_lineage_status"] for r in mapped],
                         ["NO_RAW_ROW_LINEAGE_REVIEW_ONLY", "QUOTE_LINEAGE_MISMATCH_REVIEW_ONLY", ""])
        self.assertEqual(mapped[0]["quote_lineage_sha256"], "")
        self.assertTrue(mapped[1]["quote_lineage_sha256"])
        self.assertTrue(all(r["alt_replay_receipt_json"] == "" for r in mapped))

    def test_picks_replay_refuses_forged_pins_and_wrong_run_clock(self):
        raw, games, doc, pins = self.native_replay_case(full=True)
        digest = lambda v: hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":"),
                                                     allow_nan=False).encode()).hexdigest()
        replay = dict(pins, raw_csv=raw, raw_games_json=games, capture_date="2026-11-21",
                      card_sha256=digest(doc["card"]))
        highwater = dt.datetime.fromisoformat(doc["card"]["lineage"]["forecast_cutoff_utc"])
        for wrong in (dict(replay, card_sha256="0"*64),
                      dict(replay, forecast_utc=highwater),
                      dict(replay, raw_csv=raw+b" "),
                      {k:v for k,v in replay.items() if k != "games_sha256"}):
            with self.subTest(keys=sorted(wrong)), self.assertRaises(P.UnmappedError):
                P.adapt_doc(doc, alt_replay=wrong)
        changed = copy.deepcopy(doc)
        row = next(r for r in changed["card"]["rows"] if r["market"] in C.ALT_SCOPE)
        row["odds"] = 101
        for ctx in (replay, dict(replay, card_sha256=digest(changed["card"]))):
            with self.assertRaises(P.UnmappedError):
                P.adapt_doc(changed, alt_replay=ctx)

    def test_source_digest_mismatch_has_no_declared_csv_link(self):
        _, doc = self.cli()
        doc.update(injuries=[], props=[], source_csv_sha256="0" * 64)
        card, _, _, _ = R.run(doc, self.cap, self.now, lambda *_: self.cap["_weather"])
        alts = [r for r in card if r["market"].startswith("Alt ")]
        self.assertTrue(alts)
        self.assertTrue(all(r["quote_lineage"]["status"] == "QUOTE_LINEAGE_SOURCE_MISMATCH_REVIEW_ONLY"
                            for r in alts))


if __name__ == "__main__":
    unittest.main()
