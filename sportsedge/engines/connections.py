"""Connection records for the five native sport engines. PAPER / 0u.

Reads the public entry that already exists in each frozen model. Does not
call it, does not price, grade, or settle, and does not add a simulator.
A failed import is HOLD / IMPORT_FAILED with the exception type name only.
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

# Native callables already defined in the frozen files. Not a second engine.
ENTRIES = {
    "NFL": ("models.nfl.game_model_r2.nfl_game_model", "walk_forward"),
    "CBB": ("models.cbb.sportsedge_cbb_model", "run_card"),
    "CFB": ("models.cfb.sportsedge_cfb_model", "run_card"),
    "MLB": ("models.mlb.sportsedge_mlb_model", "run_card"),
    "PGA": ("models.pga.tournament_sim", "simulate"),
}

_SINGLE = {
    "CBB": ("models/cbb/sportsedge_cbb_model.py",),
    "CFB": ("models/cfb/sportsedge_cfb_model.py",),
    "MLB": ("models/mlb/sportsedge_mlb_model.py",),
    "PGA": ("models/pga/tournament_sim.py",),
}

# Applied only after the native entry imports. Not a market verification.
# NFL walk_forward does not price. runit_nfl.run and runit_grade.prepare need
# a captured board / private folder. settlement.settle needs that captured price.
# CBB price_row requires two captured prices and the frozen module has no grade().
# CFB price_game and cfb_grading.grade need captured lines and a private cards dir.
# MLB run_card prices only paired odds. settlement.SPORT_PERIODS has no MLB,
# and run_card does not call mlb_statsapi_grader.
# PGA simulate takes no odds and records no dead-heat settlement.
_HOLDS = {
    "NFL": {
        "reason": "PRIVATE_CAPTURE_REQUIRED",
        "pricing": "PRIVATE_CAPTURE_REQUIRED",
        "grading": "PRIVATE_CAPTURE_REQUIRED",
        "settlement": "PRIVATE_CAPTURE_REQUIRED",
    },
    "CBB": {
        "reason": "PRIVATE_CAPTURE_REQUIRED",
        "pricing": "PRIVATE_CAPTURE_REQUIRED",
        "grading": "GRADER_NOT_WIRED",
        "settlement": "PRIVATE_CAPTURE_REQUIRED",
    },
    "CFB": {
        "reason": "PRIVATE_CAPTURE_REQUIRED",
        "pricing": "PRIVATE_CAPTURE_REQUIRED",
        "grading": "PRIVATE_CAPTURE_REQUIRED",
        "settlement": "PRIVATE_CAPTURE_REQUIRED",
    },
    "MLB": {
        "reason": "PRIVATE_CAPTURE_REQUIRED",
        "pricing": "PRIVATE_CAPTURE_REQUIRED",
        "grading": "GRADER_NOT_WIRED",
        "settlement": "SETTLEMENT_NOT_WIRED",
    },
    "PGA": {
        "reason": "PRICING_NOT_WIRED",
        "pricing": "PRICING_NOT_WIRED",
        "grading": "GRADER_NOT_WIRED",
        "settlement": "SETTLEMENT_NOT_WIRED",
    },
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


def _record(sport, entry_point, hashes, reason, pricing, grading, settlement, import_error):
    return {
        "sport": sport,
        "status": "HOLD",
        "reason": reason,
        "import_error": import_error,
        "entry_point": entry_point,
        "frozen_sha256": hashes,
        "pricing": pricing,
        "card": None,
        "grading": grading,
        "settlement": settlement,
        "official_counted": 0,
        "approved_stake_u": 0,
        "market_verified": False,
        "label": LABEL,
    }


def connect(sport):
    """One sport's connection. Always HOLD. Never calls the native entry."""
    if sport not in SPORTS:
        raise ValueError("UNKNOWN_SPORT")
    module_name, attr = ENTRIES[sport]
    entry_point = module_name + ":" + attr
    hashes = _frozen_hashes(sport)
    try:
        _resolve(module_name, attr)
    except Exception as exc:
        name = type(exc).__name__
        return _record(sport, entry_point, hashes, "IMPORT_FAILED",
                       "IMPORT_FAILED", "IMPORT_FAILED", "IMPORT_FAILED", name)
    hold = _HOLDS[sport]
    return _record(sport, entry_point, hashes, hold["reason"], hold["pricing"],
                   hold["grading"], hold["settlement"], None)


def connect_all():
    """NFL, CBB, CFB, MLB, PGA in that order. Each card is None."""
    return tuple(connect(sport) for sport in SPORTS)
