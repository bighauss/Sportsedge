"""Module inventory for five public sport files. PAPER / 0u.

This is not the Run it dispatcher and not stage readiness. A failed import
says the probed module did not load. It does not say canonical pricing,
grading, or settlement failed. Those stages are NOT_MEASURED here.
Dispatch entry names are recorded for parity and are not imported or called.
official_counted and approved_stake_u stay 0. card is None.
"""
from __future__ import annotations

import hashlib
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
LABEL = "PAPER_0U"
ROLE = "MODULE_INVENTORY"

# Probed callables. Not the dispatcher entries, and not a second engine.
ENTRIES = {
    "NFL": ("models.nfl.game_model_r2.nfl_game_model", "walk_forward"),
    "CBB": ("models.cbb.sportsedge_cbb_model", "run_card"),
    "CFB": ("models.cfb.sportsedge_cfb_model", "run_card"),
    "MLB": ("models.mlb.sportsedge_mlb_model", "run_card"),
    "PGA": ("models.pga.tournament_sim", "simulate"),
}

# Names only. The same callables the Run it dispatcher uses. Not imported and not called.
DISPATCH_ENTRIES = {
    "NFL": "models.nfl.runit_nfl:run",
    "CBB": "models.cbb.cbb_run_it:build",
    "CFB": "models.cfb.cfb_run_it:run",
    "MLB": "models.mlb.sportsedge_mlb_model:run_card",
    "PGA": "models.pga.snapshot_gate:validate_snapshot",
}

_SINGLE = {
    "CBB": ("models/cbb/sportsedge_cbb_model.py",),
    "CFB": ("models/cfb/sportsedge_cfb_model.py",),
    "MLB": ("models/mlb/sportsedge_mlb_model.py",),
    "PGA": ("models/pga/tournament_sim.py",),
}


def frozen_files(sport):
    """Repo-relative frozen paths for one sport. NFL includes runit_ledger when present."""
    if sport not in SPORTS:
        raise ValueError("UNKNOWN_SPORT")
    if sport != "NFL":
        return _SINGLE[sport]
    base = ROOT / "models" / "nfl" / "game_model_r2"
    found = []
    if base.is_dir():
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            found.append(path.relative_to(ROOT).as_posix())
    ledger = ROOT / "models" / "nfl" / "runit_ledger.py"
    if ledger.is_file():
        found.append("models/nfl/runit_ledger.py")
    return tuple(found)


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _frozen_hashes(sport):
    hashes = {}
    for rel in frozen_files(sport):
        hashes[rel] = _sha256(ROOT / rel)
    return hashes


def _resolve(module_name, attr):
    root = str(ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    module = importlib.import_module(module_name)
    fn = getattr(module, attr)
    if not callable(fn):
        raise TypeError("ENTRY_NOT_CALLABLE")
    return fn


def _record(sport, entry_point, hashes, reason, import_error):
    return {
        "sport": sport,
        "status": "HOLD",
        "role": ROLE,
        "canonical": False,
        "reason": reason,
        "import_error": import_error,
        "entry_point": entry_point,
        "dispatch_entry": DISPATCH_ENTRIES[sport],
        "frozen_sha256": hashes,
        "pricing": "NOT_MEASURED",
        "card": None,
        "grading": "NOT_MEASURED",
        "settlement": "NOT_MEASURED",
        "stage_evidence": "NOT_DISPATCH_EVIDENCE",
        "official_counted": 0,
        "approved_stake_u": 0,
        "market_verified": False,
        "label": LABEL,
    }


def connect(sport):
    """One probed module. Always HOLD. Never calls the probed entry or dispatch."""
    if sport not in SPORTS:
        raise ValueError("UNKNOWN_SPORT")
    module_name, attr = ENTRIES[sport]
    entry_point = module_name + ":" + attr
    hashes = _frozen_hashes(sport)
    try:
        _resolve(module_name, attr)
    except Exception as exc:
        return _record(sport, entry_point, hashes, "IMPORT_FAILED", type(exc).__name__)
    return _record(sport, entry_point, hashes, "MODULE_PRESENT", None)


def connect_all():
    """NFL, CBB, CFB, MLB, PGA in that order. Inventory only. Each card is None."""
    return tuple(connect(sport) for sport in SPORTS)
