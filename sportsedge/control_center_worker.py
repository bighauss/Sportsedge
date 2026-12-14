"""Local, one-shot NFL R2 replay worker. Not a live intake or publication path."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_capture import check_checkout
from sportsedge.control_center_pipeline import (
    PIPELINES, _file, _json, _need, _private, _sha, accept_attempt, read_accepted_receipt,
)


def _read_inputs(stage: Path, spec: RunSpec):
    _private(stage)
    digest, raw = _file(stage, "manifest.json", retain=True)
    _need(digest == spec.inputs_sha256)
    doc = _json(raw)
    _need(set(doc) == {"schema", "model", "files"} and type(doc["schema"]) is int
          and doc["schema"] == 1 and isinstance(doc["files"], list))
    model = doc["model"]
    _need(set(model) == {"file", "sha256"} and _sha(model["sha256"]) == spec.model_sha256)
    contents, sources = {"manifest.json": raw}, {}

    def add(entry, expected):
        name = entry["file"]
        _need(name not in contents)
        digest, data = _file(stage, name, retain=True)
        _need(digest == expected)
        contents[name] = data
        return name

    add(model, spec.model_sha256)
    for entry in doc["files"]:
        _need(set(entry) == {"source", "file", "sha256"})
        source = entry["source"]
        _need(source in ("board", "history") and source not in sources)
        digest = _sha(entry["sha256"])
        _need(source != "board" or digest == spec.snapshot_sha256)
        sources[source] = add(entry, digest)
    _need(set(sources) == {"board", "history"})
    return contents, sources


def run_nfl_once(registry: RunRegistry, run_id: str, stage: Path, checkout: Path,
                 worker: str, *, timeout: int = 120) -> str:
    """Execute only an explicitly named, pinned offline NFL board/history run.

    The trusted local operator supplies previously authorized retained bytes;
    this worker does not authenticate capture provenance or injury coverage.
    """
    if type(timeout) is not int or not 1 <= timeout <= 900:
        raise ValueError("INVALID_TIMEOUT")
    root = registry.path.parent.resolve(strict=True)
    row = registry.get(run_id)
    if not row:
        return "RUN_NOT_FOUND"
    spec = RunSpec(**_json(row["manifest"]))
    if spec.run_id != run_id or spec.sport != "NFL":
        return "RUN_NOT_SUPPORTED"
    if row["state"] == "DONE":
        try:
            read_accepted_receipt(registry, run_id, root)
        except (OSError, ValueError, RuntimeError):
            return "ACCEPTED_ARTIFACT_DRIFT"
        return "ALREADY_ACCEPTED"
    try:
        checkout = Path(checkout).resolve(strict=True)
        stage = Path(stage).absolute()
        # Keep retained odds and artifacts outside the Git checkout.
        if root.is_relative_to(checkout) or stage.resolve().is_relative_to(checkout):
            return "PRIVATE_ROOT_INSIDE_CHECKOUT"
    except (OSError, ValueError, RuntimeError):
        return "INPUT_REJECTED"
    claim = registry.claim_next(worker, 300, run_id=run_id)
    if claim is None:
        return "NOT_CLAIMED"

    def reject(reason, result):
        return result if registry.quarantine(claim, reason) else "LEASE_LOST"

    try:
        check_checkout(checkout, "NFL", spec.commit_sha, spec.model_sha256)
        contents, sources = _read_inputs(stage, spec)
        parent = root / run_id
        parent.mkdir(mode=0o700, exist_ok=True)
        _private(parent)
        attempt = parent / str(claim.generation)
        attempt.mkdir(mode=0o700)
        inputs = attempt / "inputs"
        inputs.mkdir(mode=0o700)
        for name, raw in contents.items():
            fd = os.open(inputs / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return reject("NO_PROVENANCE", "INPUT_REJECTED")

    if not registry.renew(claim, timeout + 60):
        return "LEASE_LOST"
    try:
        subprocess.run(
            [sys.executable, "-I", "-B", str(checkout / PIPELINES["NFL"].runner),
             "--board", str(inputs / sources["board"]), "--history", str(inputs / sources["history"]),
             "--asof-utc", spec.cutoff_utc, "--out", str(attempt / "outputs")],
            cwd=checkout, env={"PATH": os.defpath, "LANG": "C.UTF-8"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=timeout, check=True, umask=0o077,
        )
    except subprocess.TimeoutExpired:
        return reject("RUNNER_FAILED", "RUNNER_TIMEOUT")
    except (OSError, subprocess.CalledProcessError):
        return reject("RUNNER_FAILED", "RUNNER_FAILED")

    if not registry.renew(claim, 300):
        return "LEASE_LOST"
    try:
        check_checkout(checkout, "NFL", spec.commit_sha, spec.model_sha256)
        return "ACCEPTED_PAPER_REPLAY" if accept_attempt(registry, claim, root) else "LEASE_LOST"
    except (OSError, ValueError, RuntimeError):
        return reject("AUDIT_FAILED", "OUTPUT_REJECTED")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--checkout", type=Path, required=True)
    p.add_argument("--stage", type=Path, required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--worker", default="nfl-replay")
    p.add_argument("--timeout", type=int, default=120)
    a = p.parse_args(argv)
    result = run_nfl_once(RunRegistry(a.root), a.run_id, a.stage, a.checkout, a.worker, timeout=a.timeout)
    print(result)
    return 0 if result in ("ACCEPTED_PAPER_REPLAY", "ALREADY_ACCEPTED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
