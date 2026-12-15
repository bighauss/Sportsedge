"""Shared owner-local command ingress; providers do not supply pricing pins."""
from __future__ import annotations

import argparse
import json
import os
import stat
import sqlite3
from pathlib import Path

from sportsedge.control_center import SPORTS, RunRegistry, RunSpec, parse_run_command
from sportsedge.control_center_capabilities import command_holds
from sportsedge.control_center_pipeline import PIPELINES, _json, _need, _private, read_accepted_receipt

_CATALOG = "approved-paper-runs.json"
_MODE = "PAPER_REPLAY_ONLY"
_PIN_FIELDS = {"commit_sha", "model_sha256", "snapshot_sha256", "inputs_sha256", "cutoff_utc"}


def _resolve(registry):
    root = registry.path.parent
    _private(root)
    fd = os.open(root / _CATALOG, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        st = os.fstat(stream.fileno())
        _need(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
              and not st.st_mode & 0o077 and st.st_nlink == 1 and st.st_size <= 65536)
        raw = stream.read(65537)
        _need(len(raw) <= 65536)
    doc = _json(raw)
    _need(isinstance(doc, dict) and set(doc) == {"schema", "mode", "sports"} and type(doc["schema"]) is int
          and doc["schema"] == 1 and doc["mode"] == _MODE and isinstance(doc["sports"], dict))
    specs = {}
    for sport, pins in doc["sports"].items():
        _need(sport in SPORTS and isinstance(pins, dict) and set(pins) == _PIN_FIELDS)
        specs[sport] = RunSpec(sport=sport, **pins)
    return specs


def submit_command(registry: RunRegistry, command: str, *, allowed_sports=None) -> dict:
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

    if allowed_sports is not None and not set(sports).issubset(allowed_sports):
        return report("AGENT_SCOPE_DENIED")

    # Keep declared integration status explicit. Readiness is not validation.
    blocked = command_holds(sports)
    if blocked:
        return report("HELD", blocked=blocked)
    try:
        specs = _resolve(registry)
    except FileNotFoundError:
        return report("HELD", blocked={s: "APPROVED_RUN_NOT_PINNED" for s in sports})
    except (OSError, TypeError, ValueError, KeyError, AttributeError, RecursionError):
        return report("PIN_CATALOG_REJECTED")
    missing = {s: "APPROVED_RUN_NOT_PINNED" for s in sports if s not in specs}
    if missing:
        return report("HELD", blocked=missing)
    try:
        ids = registry.submit(command, [specs[s] for s in sports])
        entries = []
        holds = {}
        for sport, rid in zip(sports, ids, strict=True):
            row = registry.get(rid)
            state = row["state"]
            if state == "QUARANTINED":
                holds[sport] = row["reason"] or "QUARANTINED"
                entries.append({"sport": sport, "run_id": rid, "state": state,
                                "generation": row["generation"]})
                continue
            entry = {"sport": sport, "run_id": rid, "state": state}
            if state == "DONE":
                try:
                    receipt = read_accepted_receipt(registry, rid, registry.path.parent)
                    card_hash = receipt["artifacts"][PIPELINES[sport].card]
                    entry.update(receipt_sha256=row["artifact_sha256"], card_sha256=card_hash)
                except (OSError, KeyError, ValueError, RuntimeError):
                    holds[sport] = "ACCEPTED_ARTIFACT_DRIFT"
                    entry["state"] = "HELD"
            entries.append(entry)
    except sqlite3.Error:
        return report("REGISTRY_UNAVAILABLE")
    if holds:
        return report("HELD", blocked=holds, runs=entries)
    return report("RESOLVED", runs=entries)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("command", nargs="?")
    p.add_argument("--retry-expired", metavar="RUN_ID")
    p.add_argument("--expected-generation", type=int)
    args = p.parse_args(argv)
    if args.retry_expired is not None:
        if args.command is not None or args.expected_generation is None:
            p.error("--retry-expired requires --expected-generation and no command")
        try:
            retried = RunRegistry(args.root).retry_expired(args.retry_expired, args.expected_generation)
        except (OSError, ValueError, sqlite3.Error):
            retried = False
        print(json.dumps({"status": "REQUEUED" if retried else "RETRY_REFUSED"}))
        return 0 if retried else 1
    if args.command is None or args.expected_generation is not None:
        p.error("provide a run command or an explicit retry")
    response = submit_command(RunRegistry(args.root), args.command)
    print(json.dumps(response, sort_keys=True))
    return 0 if response["status"] == "RESOLVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
