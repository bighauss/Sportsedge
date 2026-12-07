"""Audit follow-on fixes F1-F3 for cfb_run_it (CFB_662_AUDIT_REPORT.md).

F1: aggregate-vintage channel -- a capture whose content postdates its clock
    is refused whole; an advanced row whose own games claim diverges from the
    point-in-time schedule count withholds its games (and stays out of the
    league means) instead of silently repricing them.
F2: lineage -- runner_id / runner_version / git_sha / run_id /
    forecast_created_at stamped on both doc blocks and every emitted record;
    a record missing any required field does not emit.
F3: card -> picks adapter -- every card market is expressed in the Phase 0
    joiner's vocabulary (the ML pick gains its market marker), with unmapped
    rows reported, never dropped.
"""
import datetime as dt, json, os, subprocess, sys, tempfile, unittest
from unittest.mock import patch
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R
import cfb_run_it_picks as P
from test_cfb_run_it import fixture, INTAKE

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
RECEIPTS = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64, "observed_utc": NOW.isoformat()}]


def go(cap, intake=INTAKE, now=NOW):
    return R.run(intake, cap, now, lambda *_: cap["_weather"])


def digest(card, projs):
    blob = json.dumps({"card": card, "projs": [{k: v for k, v in p.items() if k != "game"} for p in projs]},
                      sort_keys=True, default=str)
    import hashlib
    return hashlib.sha256(blob.encode()).hexdigest()


class F1AggregateVintage(unittest.TestCase):
    def test_completed_game_at_or_after_run_time_refused(self):
        cap = fixture()
        cap["games"].append({"id": 777, "season": 2026, "week": 13, "homeTeam": "Michigan",
                             "awayTeam": "Filler", "neutralSite": False, "venueId": 10,
                             "startDate": "2026-11-21T20:30:00Z", "completed": True,
                             "homePoints": 40, "awayPoints": 3})
        with self.assertRaises(R.Fail) as cm:
            go(cap)
        self.assertIn("CAPTURE_VINTAGE_POST_CUTOFF", str(cm.exception))

    def test_completed_game_without_parseable_kickoff_refused(self):
        cap = fixture()
        cap["games"].append({"id": 778, "homeTeam": "Michigan", "awayTeam": "Filler",
                             "completed": True})
        with self.assertRaises(R.Fail) as cm:
            go(cap)
        self.assertIn("CAPTURE_VINTAGE_UNVERIFIABLE", str(cm.exception))

    def test_aggregate_vintage_poison_withholds_and_changes_nothing_emitted(self):
        # The audit's poison scenario in its faithful form: Michigan's advanced
        # row rewritten as if the not-yet-played target game were already inside
        # the season aggregate -- rates moved AND the games claim incremented.
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
            if r["team"] == "Michigan":
                r["offense"]["ppa"] = 0.45
                r["defense"]["ppa"] = -0.20
                r["games"] = gp["Michigan"] + 1
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertEqual(card, [])
        reasons = " | ".join(f"{a}: {b}" for a, b in wh)
        self.assertIn("UCLA @ Michigan: AGGREGATE_VINTAGE_UNVERIFIABLE", reasons)
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_clean_games_claims_do_not_disturb_baseline(self):
        base_card, base_projs, _, _ = go(fixture())
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
        card, projs, _, ctx = go(cap)
        self.assertEqual(ctx["aggregate_vintage_withheld"], {})
        self.assertEqual(digest(card, projs), digest(base_card, base_projs))

    def test_claim_for_team_with_no_countable_games_withholds(self):
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["games"] = 3  # schedule counts 10 -> divergence, withheld either way
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_cli_fixture_refuses_postdated_capture(self):
        cap = fixture()
        cap["games"].append({"id": 779, "season": 2026, "week": 13, "homeTeam": "Michigan",
                             "awayTeam": "Filler", "neutralSite": False, "venueId": 10,
                             "startDate": "2026-11-21T20:30:00Z", "completed": True,
                             "homePoints": 40, "awayPoints": 3})
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "i.json"); json.dump(INTAKE, open(f, "w"))
            fx = os.path.join(d, "fx.json"); json.dump(cap, open(fx, "w"))
            r = subprocess.run([sys.executable, os.path.join(HERE, "cfb_run_it.py"), f,
                                "--season", "2026", "--out", d, "--fixture", fx,
                                "--now", "2026-11-21T17:00:00+00:00"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("CAPTURE_VINTAGE_POST_CUTOFF", r.stderr)


class F2Lineage(unittest.TestCase):
    def doc(self):
        card, projs, wh, ctx = go(fixture())
        return R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                        prop_coverage=ctx["prop_coverage"])

    def test_lineage_stamped_on_blocks_rows_games_and_coverage(self):
        doc = self.doc()
        lin = doc["card"]["lineage"]
        self.assertEqual(lin, doc["model_projections"]["lineage"])
        self.assertEqual(lin["runner_id"], R.RUNNER_ID)
        self.assertTrue(lin["runner_version"])
        self.assertEqual(len(lin["git_sha"]), 40)
        int(lin["git_sha"], 16)  # hex
        self.assertTrue(lin["run_id"])
        self.assertEqual(lin["forecast_created_at"], doc["card"]["run_utc"])
        records = (doc["card"]["rows"] + doc["model_projections"]["games"]
                   + doc["card"]["prop_coverage"])
        self.assertTrue(records)
        for rec in records:
            for k in R.LINEAGE_FIELDS:
                self.assertEqual(rec[k], lin[k], f"{k} missing/divergent on {rec.get('game')}")

    def test_missing_lineage_field_blocks_emission(self):
        card, projs, wh, ctx = go(fixture())
        with patch.object(R, "RUNNER_ID", ""):
            with self.assertRaises(R.Fail) as cm:
                R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                         prop_coverage=ctx["prop_coverage"])
        self.assertIn("LINEAGE_MISSING:runner_id", str(cm.exception))

    def test_require_lineage_unit(self):
        with self.assertRaises(R.Fail):
            R.require_lineage({})
        full = {k: "x" for k in R.LINEAGE_FIELDS}
        self.assertIs(R.require_lineage(full), full)

    def test_unavailable_git_sha_blocks_emission(self):
        card, projs, wh, ctx = go(fixture())
        with patch.object(R, "_git_sha", return_value=None):
            with self.assertRaises(R.Fail) as cm:
                R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                         prop_coverage=ctx["prop_coverage"])
        self.assertIn("LINEAGE_GIT_SHA_UNAVAILABLE", str(cm.exception))


class F3PicksAdapter(unittest.TestCase):
    GAME = "UCLA @ Michigan"
    LIN = {"run_id": "r1", "git_sha": "a" * 40}

    def row(self, market, pick, **kw):
        return {"game": self.GAME, "market": market, "pick": pick,
                "odds": -110, "p_model": 0.55, "gameId": 1, **kw}

    def test_every_card_market_maps_to_joiner_vocabulary(self):
        cases = [
            (self.row("ML", "Michigan"), "Michigan ML", "ML"),
            (self.row("ML", "UCLA"), "UCLA ML", "ML"),
            (self.row("Spread", "Michigan +3.5"), "Michigan +3.5", "SPREAD"),
            (self.row("Total", "Over 36.5"), "Over 36.5", "TOTAL"),
            (self.row("Michigan TT", "Over 24.5"), "Michigan Over 24.5", "HOME_TT"),
            (self.row("UCLA TT", "Under 13.5"), "UCLA Under 13.5", "AWAY_TT"),
            (self.row("1H Total", "Over 17.5"), "Over 17.5", "1H_TOTAL"),
            (self.row("1H Spread", "Michigan -1.5"), "Michigan -1.5", "1H_SPREAD"),
        ]
        for row, want_pick, want_bt in cases:
            out = P.convert_row(row, "CFB", self.LIN)
            self.assertEqual(out["pick"], want_pick)
            self.assertEqual(out["bet_type"], want_bt)
            self.assertEqual(out["player"], "")
            self.assertEqual(out["cfbd_game_id"], "1")
            self.assertEqual(out["run_id"], "r1")

    def test_unmapped_rows_are_reported_never_dropped(self):
        doc = {"card": {"lineage": self.LIN, "rows": [
            self.row("ML", "Michigan"),
            self.row("Prop rush_yds", "Wayne Knight Over 69.5"),
            self.row("Michigan TT", "Over 24.5"),
        ]}}
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(len(mapped), 2)
        self.assertEqual(len(unmapped), 1)
        self.assertEqual(unmapped[0]["market"], "Prop rush_yds")
        self.assertIn("no picks-CSV representation", unmapped[0]["reason"])

    def test_adapter_on_real_runner_doc(self):
        card, projs, wh, ctx = go(fixture())
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                       prop_coverage=ctx["prop_coverage"])
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(unmapped, [])
        self.assertEqual(len(mapped), len(doc["card"]["rows"]))
        ml = [m for m in mapped if m["runner_market"] == "ML"]
        self.assertTrue(ml)
        for m in ml:
            self.assertTrue(m["pick"].endswith(" ML"))  # was the bare team name (UNPARSEABLE)
            self.assertEqual(m["git_sha"], doc["card"]["lineage"]["git_sha"])


if __name__ == "__main__":
    unittest.main()
