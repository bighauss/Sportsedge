"""Five probed modules stay HOLD. This is inventory, not dispatch readiness."""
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
            "assert 'models.pga.tournament_sim' not in sys.modules\n"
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
            self.assertEqual(row["role"], "MODULE_INVENTORY")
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
                self.assertEqual(row["reason"], "MODULE_PRESENT")
                self.assertIsNone(row["import_error"])
                self.assertEqual(row["pricing"], "NOT_MEASURED")

    def test_structural_holds_when_the_entry_imports(self):
        for sport in ("CBB", "CFB", "MLB", "PGA"):
            row = connections.connect(sport)
            self.assertIsNone(row["import_error"], sport)
            self.assertEqual(row["status"], "HOLD")
            self.assertEqual(row["reason"], "MODULE_PRESENT", sport)
            self.assertEqual(
                (row["pricing"], row["grading"], row["settlement"]),
                ("NOT_MEASURED", "NOT_MEASURED", "NOT_MEASURED"),
                sport,
            )
            self.assertEqual(row["stage_evidence"], "NOT_DISPATCH_EVIDENCE")
            self.assertIsNone(row["card"])

    def test_inventory_entry_is_not_dispatch_readiness(self):
        rows = {row["sport"]: row for row in connections.connect_all()}
        for sport, (rel, signature) in DISPATCH_SOURCE.items():
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(signature, text, sport)
            row = rows[sport]
            self.assertEqual(row["dispatch_entry"], connections.DISPATCH_ENTRIES[sport])
            self.assertEqual(row["role"], "MODULE_INVENTORY")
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

    def test_unknown_sport_is_refused(self):
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SPORT"):
            connections.connect("SOCCER")
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SPORT"):
            connections.frozen_files("SOCCER")


if __name__ == "__main__":
    unittest.main()
