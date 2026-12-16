"""Five sports stay HOLD. NFL and CBB are inventory. CFB, MLB, and PGA are called."""
from __future__ import annotations

import hashlib
import importlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sportsedge.engines.connections as connections

# sha256 of the frozen file bytes. A silent edit fails this pin.
PINNED = {
    "models/nfl/game_model_r2/README.md":
        "68f2847478014b83e4d11001dd8dff219c5ab9f0354d3a028cb4439908080670",
    "models/nfl/game_model_r2/dist.json":
        "ce89b4dc3b3f5520393eab194dadff75f8794ddffd19d9ba1ec688fbbf2e5df4",
    "models/nfl/game_model_r2/distributions.py":
        "0ab6bfee7dac30239a824d9e3540d50e57b6c8290576dc5d0204882d5709a5fe",
    "models/nfl/game_model_r2/evaluate.py":
        "2f0fe1f3fb7e5d951421d1fe059f658b9fd3133823126143fa873d5b2ba9c3c9",
    "models/nfl/game_model_r2/holdout_2026.json":
        "1e65b0653a58a2687955a3b6476156105405f0586e741161749974b93195cd23",
    "models/nfl/game_model_r2/nfl_game_model.py":
        "70cee2beed8b312b0461d2eafcbfe67816065c04fa8a15647e92e9ee011fc48b",
    "models/nfl/game_model_r2/results.json":
        "9e7cfa31d0ded9e316b72c147dff66100c42f56068bbecfa4b1198b19ec67fd2",
    "models/nfl/runit_ledger.py":
        "1e31337a00daeb75c18fddd03ceab54733db3402aa1d4a23bf5e29afedf2e547",
    "models/cbb/sportsedge_cbb_model.py":
        "e51727724cab82aa701b925c7cdaa18251eecf97ddb8ef6daead8bcff76eee08",
    "models/cfb/sportsedge_cfb_model.py":
        "1f24cf1a925147a1601d0ba2f04ada30c4cf25173ab6df73bcb16016cff735be",
    "models/mlb/sportsedge_mlb_model.py":
        "fdb80d934ec4db23840103797c2b6a4f243f359cfa1826ea67d0555e8f9c623c",
    "models/pga/tournament_sim.py":
        "8655bcc6b631de7433989970e4df716fe6bd01fd1b33105eb5798c40fef656cc",
}

ENTRY_SOURCE = {
    "NFL": ("models/nfl/game_model_r2/nfl_game_model.py", "def walk_forward("),
    "CBB": ("models/cbb/sportsedge_cbb_model.py", "def run_card("),
    "CFB": ("models/cfb/sportsedge_cfb_model.py", "def run_card("),
    "MLB": ("models/mlb/sportsedge_mlb_model.py", "def run_card("),
    "PGA": ("models/pga/tournament_sim.py", "def simulate("),
}

# Dispatcher callables. Names and source text only. Not imported.
DISPATCH_SOURCE = {
    "NFL": ("models/nfl/runit_nfl.py", "def run("),
    "CBB": ("models/cbb/cbb_run_it.py", "def build("),
    "CFB": ("models/cfb/cfb_run_it.py", "def run("),
    "MLB": ("models/mlb/sportsedge_mlb_model.py", "def run_card("),
    "PGA": ("models/pga/snapshot_gate.py", "def validate_snapshot("),
}


def _file_sha(rel):
    digest = hashlib.sha256()
    with (ROOT / rel).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _nfl_on_disk():
    base = ROOT / "models" / "nfl" / "game_model_r2"
    found = []
    for path in sorted(base.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            found.append(path.relative_to(ROOT).as_posix())
    ledger = ROOT / "models" / "nfl" / "runit_ledger.py"
    if ledger.is_file():
        found.append("models/nfl/runit_ledger.py")
    return tuple(found)


class SportEngineConnections(unittest.TestCase):
    def test_import_does_not_call_entries(self):
        code = (
            "import sportsedge.engines.connections as c\n"
            "import sys\n"
            "assert c.SPORTS == ('NFL', 'CBB', 'CFB', 'MLB', 'PGA')\n"
            "assert c.CALLS == {'CFB': 0, 'MLB': 0, 'PGA': 0}\n"
            "assert 'models.pga.tournament_sim' not in sys.modules\n"
            "assert 'models.cfb.cfb_run_it' not in sys.modules\n"
            "assert 'models.mlb.sportsedge_mlb_model' not in sys.modules\n"
            "assert 'models.nfl.game_model_r2.nfl_game_model' not in sys.modules\n"
            "assert 'models.cbb.sportsedge_cbb_model' not in sys.modules\n"
        )
        run = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_all_five_hold_and_frozen_hashes_match(self):
        rows = connections.connect_all()
        self.assertEqual(tuple(row["sport"] for row in rows), connections.SPORTS)
        self.assertEqual(len(rows), 5)
        by_sport = {}
        for row in rows:
            sport = row["sport"]
            by_sport[sport] = row
            self.assertEqual(row["status"], "HOLD")
            self.assertIsNone(row["card"])
            self.assertEqual(row["official_counted"], 0)
            self.assertIs(type(row["official_counted"]), int)
            self.assertEqual(row["approved_stake_u"], 0)
            self.assertIs(type(row["approved_stake_u"]), int)
            self.assertIs(row["market_verified"], False)
            self.assertEqual(row["label"], "PAPER_0U")
            if sport in connections.CALLED_ENTRIES:
                self.assertEqual(row["role"], "CALLED_HOLD")
                self.assertIs(row["attempted"], True)
                self.assertEqual(row["reason"], row["observed_code"])
                self.assertTrue(row["observed_code"])
                self.assertNotIn(" ", row["observed_code"])
                called = connections.CALLED_ENTRIES[sport]
                self.assertEqual(row["called_entry"], called[0] + ":" + called[1])
            else:
                self.assertEqual(row["role"], "MODULE_INVENTORY")
                self.assertIs(row["attempted"], False)
                self.assertIsNone(row["observed_code"])
                self.assertIsNone(row["called_entry"])
            self.assertIs(row["canonical"], False)
            self.assertEqual(row["stage_evidence"], "NOT_DISPATCH_EVIDENCE")
            self.assertEqual(row["pricing"], "NOT_MEASURED")
            self.assertEqual(row["grading"], "NOT_MEASURED")
            self.assertEqual(row["settlement"], "NOT_MEASURED")
            self.assertNotIn("simulations", row)
            self.assertNotIn("players", row)
            module_name, attr = connections.ENTRIES[sport]
            self.assertEqual(row["entry_point"], module_name + ":" + attr)
            rel, signature = ENTRY_SOURCE[sport]
            self.assertIn(signature, (ROOT / rel).read_text(encoding="utf-8"))
            self.assertIn(rel, row["frozen_sha256"])
        self.assertEqual(set(by_sport), set(connections.SPORTS))
        pinned_nfl = tuple(rel for rel in PINNED if rel.startswith("models/nfl/"))
        self.assertEqual(connections.frozen_files("NFL"), _nfl_on_disk())
        self.assertEqual(connections.frozen_files("NFL"), pinned_nfl)
        for rel, pin in PINNED.items():
            live = _file_sha(rel)
            self.assertEqual(live, pin, rel)
        for row in rows:
            for rel, digest in row["frozen_sha256"].items():
                self.assertEqual(digest, PINNED[rel], rel)
                self.assertEqual(digest, _file_sha(rel), rel)

    def test_import_failure_is_hold_with_type_name_only(self):
        root = str(ROOT)
        if root not in sys.path:
            sys.path.insert(0, root)
        for sport, (module_name, attr) in connections.ENTRIES.items():
            row = connections.connect(sport)
            blob = json.dumps(row)
            try:
                module = importlib.import_module(module_name)
                getattr(module, attr)
            except Exception as exc:
                self.assertEqual(row["status"], "HOLD")
                self.assertEqual(row["reason"], "IMPORT_FAILED")
                self.assertEqual(row["pricing"], "NOT_MEASURED")
                self.assertEqual(row["grading"], "NOT_MEASURED")
                self.assertEqual(row["settlement"], "NOT_MEASURED")
                self.assertEqual(row["import_error"], type(exc).__name__)
                self.assertNotIn(" ", row["import_error"])
                self.assertNotIn(str(exc), blob)
                self.assertIsNone(row["card"])
            else:
                self.assertEqual(row["status"], "HOLD")
                self.assertIsNone(row["import_error"])
                self.assertEqual(row["pricing"], "NOT_MEASURED")
                if sport in connections.CALLED_ENTRIES:
                    self.assertIs(row["attempted"], True)
                    self.assertEqual(row["reason"], row["observed_code"])
                else:
                    self.assertEqual(row["reason"], "MODULE_PRESENT")
                    self.assertIsNone(row["observed_code"])
                    self.assertIs(row["attempted"], False)

    def test_structural_holds_when_the_entry_imports(self):
        row = connections.connect("CBB")
        self.assertIsNone(row["import_error"])
        self.assertEqual(row["status"], "HOLD")
        self.assertEqual(row["reason"], "MODULE_PRESENT")
        self.assertIs(row["attempted"], False)
        self.assertIsNone(row["card"])
        for sport in ("CFB", "MLB", "PGA"):
            row = connections.connect(sport)
            self.assertIsNone(row["import_error"], sport)
            self.assertEqual(row["status"], "HOLD")
            self.assertEqual(row["role"], "CALLED_HOLD", sport)
            self.assertEqual(row["reason"], row["observed_code"], sport)
            self.assertEqual(
                (row["pricing"], row["grading"], row["settlement"]),
                ("NOT_MEASURED", "NOT_MEASURED", "NOT_MEASURED"),
                sport,
            )
            self.assertEqual(row["stage_evidence"], "NOT_DISPATCH_EVIDENCE")
            self.assertIsNone(row["card"])
            self.assertEqual(row["official_counted"], 0)

    def test_inventory_entry_is_not_dispatch_readiness(self):
        rows = {row["sport"]: row for row in connections.connect_all()}
        for sport, (rel, signature) in DISPATCH_SOURCE.items():
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(signature, text, sport)
            row = rows[sport]
            self.assertEqual(row["dispatch_entry"], connections.DISPATCH_ENTRIES[sport])
            if sport in connections.CALLED_ENTRIES:
                self.assertEqual(row["role"], "CALLED_HOLD")
                self.assertIs(row["attempted"], True)
            else:
                self.assertEqual(row["role"], "MODULE_INVENTORY")
                self.assertIs(row["attempted"], False)
                self.assertIsNone(row["called_entry"])
            self.assertIs(row["canonical"], False)
            if row["reason"] == "IMPORT_FAILED":
                self.assertNotEqual(row["pricing"], "IMPORT_FAILED")
                self.assertNotEqual(row["grading"], "IMPORT_FAILED")
                self.assertNotEqual(row["settlement"], "IMPORT_FAILED")
            probed = connections.ENTRIES[sport]
            probed_name = probed[0] + ":" + probed[1]
            self.assertEqual(row["entry_point"], probed_name)
            if sport == "MLB":
                self.assertEqual(probed_name, row["dispatch_entry"])
            else:
                self.assertNotEqual(probed_name, row["dispatch_entry"], sport)
        source = (ROOT / "sportsedge" / "engines" / "connections.py").read_text(encoding="utf-8")
        self.assertNotIn("sportsedge.runit", source)
        self.assertNotIn("importlib.import_module(DISPATCH", source)

    def test_cfb_mlb_pga_are_called_and_hold(self):
        from models.cfb import cfb_run_it as cfb
        from models.mlb import sportsedge_mlb_model as mlb
        from models.pga import tournament_sim as pga

        originals = {"CFB": cfb.run, "MLB": mlb.run_card, "PGA": pga.simulate}
        seen = []

        def _spy(sport, fn):
            def wrapped(*args, **kwargs):
                seen.append((sport, args, kwargs))
                return fn(*args, **kwargs)
            return wrapped

        cfb.run = _spy("CFB", originals["CFB"])
        mlb.run_card = _spy("MLB", originals["MLB"])
        pga.simulate = _spy("PGA", originals["PGA"])
        before = dict(connections.CALLS)
        try:
            rows = {sport: connections.connect(sport) for sport in ("CFB", "MLB", "PGA")}
            self.assertEqual([sport for sport, _args, _kwargs in seen], ["CFB", "MLB", "PGA"])
            for sport, args, kwargs in seen:
                self.assertEqual(kwargs, {})
                row = rows[sport]
                self.assertEqual(connections.CALLS[sport], before[sport] + 1)
                self.assertIs(row["attempted"], True)
                self.assertEqual(row["official_counted"], 0)
                self.assertIs(type(row["official_counted"]), int)
                self.assertEqual(row["approved_stake_u"], 0)
                self.assertIsNone(row["card"])
                self.assertEqual(row["status"], "HOLD")
                called = connections.CALLED_ENTRIES[sport]
                self.assertEqual(row["called_entry"], called[0] + ":" + called[1])
                try:
                    originals[sport](*args, **kwargs)
                except Exception as exc:
                    self.assertEqual(row["observed_code"], connections.observed_code(exc))
                    self.assertEqual(row["reason"], row["observed_code"])
                else:
                    self.fail(sport + " returned a value; the probe must not keep a quote")
                if sport == "CFB":
                    self.assertEqual(args[0], {})
                    self.assertNotIn("injuries", args[0])
                    self.assertIsNone(args[0].get("lines"))
                    self.assertEqual(args[1], {"games": [], "advanced": []})
                elif sport == "MLB":
                    self.assertEqual(args, ({},))
                else:
                    self.assertEqual(args, ([],))
            nfl_calls = dict(connections.CALLS)
            nfl = connections.connect("NFL")
            cbb = connections.connect("CBB")
            self.assertEqual(connections.CALLS, nfl_calls)
            self.assertIs(nfl["attempted"], False)
            self.assertIs(cbb["attempted"], False)
            self.assertIsNone(nfl["card"])
            self.assertIsNone(cbb["card"])
            self.assertEqual(cbb["official_counted"], 0)
            self.assertEqual(nfl["official_counted"], 0)
        finally:
            cfb.run = originals["CFB"]
            mlb.run_card = originals["MLB"]
            pga.simulate = originals["PGA"]

    def test_calls_do_not_write_a_card(self):
        code = (
            "import os, sys, tempfile\n"
            "from pathlib import Path\n"
            "os.chdir(tempfile.mkdtemp())\n"
            "sys.path.insert(0, " + repr(str(ROOT)) + ")\n"
            "import sportsedge.engines.connections as c\n"
            "for sport in ('CFB', 'MLB', 'PGA'):\n"
            "    row = c.connect(sport)\n"
            "    assert row['card'] is None, sport\n"
            "    assert row['official_counted'] == 0, sport\n"
            "    assert row['attempted'] is True, sport\n"
            "    assert row['observed_code'], sport\n"
            "names = sorted(p.name for p in Path('.').iterdir())\n"
            "assert names == [], names\n"
        )
        run = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_unknown_sport_is_refused(self):
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SPORT"):
            connections.connect("SOCCER")
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SPORT"):
            connections.frozen_files("SOCCER")


if __name__ == "__main__":
    unittest.main()
