"""Five-sport probe. PAPER / 0u.

NFL and CBB stay module inventory: the probed file is imported, not called.
CFB, MLB, and PGA call the existing run-it or forecast entry with empty or
incomplete public input and store the refusal that entry already raises.
This is not the Run it dispatcher and not a second one. A refusal is not a
measured price, grade, or settlement. official_counted and approved_stake_u
stay 0. card is None. No quote is written.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
LABEL = "PAPER_0U"
ROLE = "MODULE_INVENTORY"
CALLED_ROLE = "CALLED_HOLD"

# Probed callables. Not the dispatcher entries. NFL and CBB are not called.
ENTRIES = {
    "NFL": ("models.nfl.game_model_r2.nfl_game_model", "walk_forward"),
    "CBB": ("models.cbb.sportsedge_cbb_model", "run_card"),
    "CFB": ("models.cfb.sportsedge_cfb_model", "run_card"),
    "MLB": ("models.mlb.sportsedge_mlb_model", "run_card"),
    "PGA": ("models.pga.tournament_sim", "simulate"),
}

# Existing run-it or forecast callables. Called with incomplete public input only.
# Not a dispatcher: no slate routing, no odds client, no credentials.
CALLED_ENTRIES = {
    "CFB": ("models.cfb.cfb_run_it", "run"),
    "MLB": ("models.mlb.sportsedge_mlb_model", "run_card"),
    "PGA": ("models.pga.tournament_sim", "simulate"),
}

# Names only. The same callables the Run it dispatcher uses. This table is not imported.
DISPATCH_ENTRIES = {
    "NFL": "models.nfl.runit_nfl:run",
    "CBB": "models.cbb.cbb_run_it:build",
    "CFB": "models.cfb.cfb_run_it:run",
    "MLB": "models.mlb.sportsedge_mlb_model:run_card",
    "PGA": "models.pga.snapshot_gate:validate_snapshot",
}

# How many times each called entry was actually invoked. Import does not increment.
CALLS = {"CFB": 0, "MLB": 0, "PGA": 0}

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


def incomplete_input(sport):
    """Empty or incomplete public input. No prices, no credentials, no capture bytes."""
    if sport == "CFB":
        # Empty games and advanced rows, no lines and no injuries. The runner's
        # own clock is required by the signature; it is not a capture receipt.
        now = dt.datetime.now(dt.timezone.utc)
        return (({}, {"games": [], "advanced": []}, now), {})
    if sport == "MLB":
        return (({},), {})
    if sport == "PGA":
        return (([],), {})
    raise ValueError("UNKNOWN_SPORT")


def observed_code(exc):
    """Refusal token the entry already raised. Not a synthesized price."""
    arg = exc.args[0] if exc.args else None
    if isinstance(arg, str):
        token = arg.split(":", 1)[0].strip()
        if (token and token.replace("_", "").isalnum() and token.upper() == token
                and any(c.isalpha() for c in token)):
            return token
        if arg.isidentifier():
            return type(exc).__name__ + ":" + arg
    return type(exc).__name__


def _call_entry(sport):
    """Invoke one existing entry. Returns its refusal code. Does not keep a quote."""
    module_name, attr = CALLED_ENTRIES[sport]
    fn = _resolve(module_name, attr)
    args, kwargs = incomplete_input(sport)
    CALLS[sport] += 1
    try:
        result = fn(*args, **kwargs)
    except Exception as exc:
        return observed_code(exc)
    if isinstance(result, dict):
        status = result.get("status")
        reasons = result.get("reasons")
        if isinstance(reasons, list) and len(reasons) == 1 and isinstance(reasons[0], str):
            return reasons[0]
        if isinstance(status, str) and status.isupper() and " " not in status:
            return status
    return type(result).__name__


def _record(sport, entry_point, hashes, reason, import_error, *,
            role, called_entry, observed_code_value, attempted):
    return {
        "sport": sport,
        "status": "HOLD",
        "role": role,
        "canonical": False,
        "reason": reason,
        "import_error": import_error,
        "entry_point": entry_point,
        "called_entry": called_entry,
        "observed_code": observed_code_value,
        "attempted": attempted,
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
    """One sport. NFL and CBB are inventory. CFB, MLB, and PGA attempt the real entry."""
    if sport not in SPORTS:
        raise ValueError("UNKNOWN_SPORT")
    module_name, attr = ENTRIES[sport]
    entry_point = module_name + ":" + attr
    hashes = _frozen_hashes(sport)
    if sport not in CALLED_ENTRIES:
        try:
            _resolve(module_name, attr)
        except Exception as exc:
            return _record(sport, entry_point, hashes, "IMPORT_FAILED", type(exc).__name__,
                           role=ROLE, called_entry=None, observed_code_value=None, attempted=False)
        return _record(sport, entry_point, hashes, "MODULE_PRESENT", None,
                       role=ROLE, called_entry=None, observed_code_value=None, attempted=False)
    called_mod, called_attr = CALLED_ENTRIES[sport]
    called_entry = called_mod + ":" + called_attr
    try:
        code = _call_entry(sport)
    except Exception as exc:
        return _record(sport, entry_point, hashes, "IMPORT_FAILED", type(exc).__name__,
                       role=ROLE, called_entry=called_entry, observed_code_value=None,
                       attempted=False)
    return _record(sport, entry_point, hashes, code, None,
                   role=CALLED_ROLE, called_entry=called_entry, observed_code_value=code,
                   attempted=True)


def connect_all():
    """NFL, CBB, CFB, MLB, PGA in that order. Each card is None."""
    return tuple(connect(sport) for sport in SPORTS)
