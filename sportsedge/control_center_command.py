"""Shared owner-local command ingress; providers do not supply pricing pins."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from sportsedge.control_center import SPORTS, RunRegistry, RunSpec, parse_run_command
from sportsedge.control_center_pipeline import PIPELINES, _file, _json, _need, _private

_CATALOG = "approved-paper-runs.json"
_MODE = "PAPER_REPLAY_ONLY"
_PIN_FIELDS = {"commit_sha", "model_sha256", "snapshot_sha256", "inputs_sha256", "cutoff_utc"}


def _resolve(registry):
    root = registry.path.parent
    _private(root)
    _, raw = _file(root, _CATALOG, retain=True)
    _need(len(raw) <= 65536)
    doc = _json(raw)
    _need(set(doc) == {"schema", "mode", "sports"} and type(doc["schema"]) is int
          and doc["schema"] == 1 and doc["mode"] == _MODE and isinstance(doc["sports"], dict))
    specs = {}
    for sport, pins in doc["sports"].items():
        _need(sport in SPORTS and isinstance(pins, dict) and set(pins) == _PIN_FIELDS)
        specs[sport] = RunSpec(sport=sport, **pins)
    return specs


def submit_command(registry: RunRegistry, command: str) -> dict:
    """Resolve one shared catalog snapshot and enqueue once for all requested sports.

    This function is only for an authorized local server/operator. The API
    transport must authenticate callers separately. It never runs a shell,
    accepts provider-specific pins, or returns private odds and artifacts.
    """
    def report(status, **fields):
        return {"schema": 1, "mode": _MODE, "status": status, "runs": [], **fields}

    if not isinstance(command, str) or len(command) > 128:
        return report("COMMAND_UNSUPPORTED")
    if command.upper().split() == ["RUN", "ALL", "SPORTS"]:
        command = "run it all"
    try:
        sports = parse_run_command(command)
    except ValueError:
        return report("COMMAND_UNSUPPORTED")

    # Keep declared integration status explicit. Readiness is not validation.
    blocked = {s: ("NO_CANONICAL_CARD" if PIPELINES[s].card is None else "NATIVE_WORKER_NOT_BOUND")
               for s in sports if s != "NFL"}
    if blocked:
        return report("HELD", blocked=blocked)
    try:
        specs = _resolve(registry)
    except FileNotFoundError:
        return report("HELD", blocked={s: "APPROVED_RUN_NOT_PINNED" for s in sports})
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return report("PIN_CATALOG_REJECTED")
    missing = {s: "APPROVED_RUN_NOT_PINNED" for s in sports if s not in specs}
    if missing:
        return report("HELD", blocked=missing)
    ids = registry.submit(command, [specs[s] for s in sports])
    entries = [{"sport": sport, "run_id": rid, "state": registry.get(rid)["state"]}
               for sport, rid in zip(sports, ids, strict=True)]
    return report("RESOLVED", runs=entries)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("command")
    args = p.parse_args(argv)
    response = submit_command(RunRegistry(args.root), args.command)
    print(json.dumps(response, sort_keys=True))
    return 0 if response["status"] == "RESOLVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
