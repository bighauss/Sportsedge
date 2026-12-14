"""One-shot, provider-offline CBB replay through the canonical CBBD builder."""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys

from sportsedge.control_center import RunRegistry, RunSpec, _utc
from sportsedge.control_center_capture import check_checkout
from sportsedge.control_center_pipeline import (
    _file, _json, _need, _pack, _private, _sha, accept_attempt, read_accepted_receipt,
)

_SOURCES = {"dk_board", "cbbd_ratings_adjusted", "cbbd_games", "cbbd_games_teams",
            "espn_scoreboard", "cbb_context"}
_CHILD = "import sys;sys.path.insert(0,sys.argv.pop(1));from sportsedge.control_center_cbb_worker import _child;_child(*sys.argv[1:])"


def _write(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)


def _read_pins(spec, stage, sources, snapshot):
    _private(stage)
    digest, manifest = _file(stage, "manifest.json", retain=True)
    _need(digest == spec.inputs_sha256)
    doc = _json(manifest)
    _need(isinstance(doc, dict) and set(doc) == {"schema", "model", "files"} and type(doc["schema"]) is int
          and doc["schema"] == 1 and isinstance(doc["files"], list))
    content = {"manifest.json": manifest}
    model = doc["model"]
    _need(isinstance(model, dict) and set(model) == {"file", "sha256"} and _sha(model["sha256"]) == spec.model_sha256)
    digest, raw = _file(stage, model["file"], retain=True)
    _need(digest == spec.model_sha256 and model["file"] not in content)
    content[model["file"]] = raw
    data, hashes = {}, {}
    for f in doc["files"]:
        _need(isinstance(f, dict) and set(f) == {"source", "file", "sha256"} and f["source"] in sources
              and f["source"] not in data and f["file"] not in content)
        dig, b = _file(stage, f["file"], retain=True)
        _need(dig == _sha(f["sha256"]))
        content[f["file"]] = data[f["source"]] = b
        hashes[f["source"]] = dig
    _need(set(data) == sources and hashes[snapshot] == spec.snapshot_sha256)
    return content, data, hashes


def _stage(spec, stage):
    content, data, hashes = _read_pins(spec, stage, _SOURCES, "dk_board")
    ctx = _json(data["cbb_context"])
    _need(isinstance(ctx, dict) and set(ctx) == {"season", "totals_order_verified", "ratings_receipt", "observed"}
          and type(ctx["season"]) is int and 2000 <= ctx["season"] <= 2100
          and type(ctx["totals_order_verified"]) is bool
          and isinstance(ctx["observed"], dict)
          and set(ctx["observed"]) == _SOURCES - {"cbb_context"})
    stamps = {k: _utc(v) for k, v in ctx["observed"].items()}
    _need(all(v <= spec.cutoff_utc for v in stamps.values()), "CBB_POST_FREEZE_SOURCE")
    rating = ctx["ratings_receipt"]
    _need(isinstance(rating, dict) and _sha(rating["sha256"]) == hashes["cbbd_ratings_adjusted"]
          and _utc(rating["observed_utc"]) == stamps["cbbd_ratings_adjusted"])
    stamps["cbb_context"] = spec.cutoff_utc
    return content, data, hashes, ctx, stamps


def _child(spec_json, inputs_path, outputs_path):
    # Call the existing pure builder, not --fixture-dir (which synthesizes clocks)
    # or native live capture (which requires provider credentials).
    from models.cbb import cbb_run_it as native

    spec = RunSpec(**_json(spec_json))
    _, data, hashes, ctx, obs = _stage(spec, Path(inputs_path))
    rd = csv.DictReader(io.StringIO(data["dk_board"].decode("utf-8-sig"), newline=""), strict=True)
    header = rd.fieldnames or []
    _need(len(header) == len(set(header)) and
          {"sport", "away", "home", "market", "line", "price_a", "price_b"} <= set(header))
    board = list(rd)
    _need(all(None not in row and None not in row.values() and row["sport"] == "CBB" for row in board))
    out = Path(outputs_path)
    out.mkdir(mode=0o700)
    card, names, extra = native.build(
        work=out/"work", season=ctx["season"], now_utc=datetime.fromisoformat(spec.cutoff_utc),
        games=_json(data["cbbd_games"]), boxes=_json(data["cbbd_games_teams"]),
        observed_utc=max(obs["cbbd_games"], obs["cbbd_games_teams"]), ratings_body=data["cbbd_ratings_adjusted"],
        ratings_receipt=ctx["ratings_receipt"], espn=_json(data["espn_scoreboard"]),
        espn_sha=hashes["espn_scoreboard"], espn_captured=obs["espn_scoreboard"],
        board_rows=board, board_captured_utc=obs["dk_board"], ledger_path=None,
        totals_order_verified=ctx["totals_order_verified"],
    )
    _write(out/"cbb_card.json", _pack(card))
    _write(out/"cbb_card.md", native.render(card, names, extra).encode())
    _write(out/"receipts.json", _pack([{"source": k, "sha256": hashes[k], "observed_utc": obs[k]}
                                      for k in sorted(hashes)]))


def run_cbb_once(registry: RunRegistry, run_id: str, stage: Path, checkout: Path,
                 worker: str, *, timeout: int = 120) -> str:
    return _run_offline(registry, run_id, stage, checkout, worker, timeout,
                        "CBB", _stage, _CHILD)


def _run_offline(registry, run_id, stage, checkout, worker, timeout,
                 sport, stage_reader, child):
    if type(timeout) is not int or not 1 <= timeout <= 900:
        raise ValueError("INVALID_TIMEOUT")
    root = registry.path.parent.resolve(strict=True)
    row = registry.get(run_id)
    if not row:
        return "RUN_NOT_FOUND"
    spec = RunSpec(**_json(row["manifest"]))
    if spec.run_id != run_id or spec.sport != sport:
        return "RUN_NOT_SUPPORTED"
    if row["state"] == "DONE":
        try:
            read_accepted_receipt(registry, run_id, root)
            return "ALREADY_ACCEPTED"
        except (OSError, ValueError, RuntimeError):
            return "ACCEPTED_ARTIFACT_DRIFT"
    try:
        checkout = Path(checkout).resolve(strict=True)
        stage = Path(stage).absolute()
        if root.is_relative_to(checkout) or stage.resolve().is_relative_to(checkout):
            return "PRIVATE_ROOT_INSIDE_CHECKOUT"
    except (OSError, ValueError, RuntimeError):
        return "INPUT_REJECTED"
    claim = registry.claim_next(worker, 300, run_id=run_id)
    if not claim:
        return "NOT_CLAIMED"

    def reject(reason, display):
        return display if registry.quarantine(claim, reason) else "LEASE_LOST"

    try:
        check_checkout(checkout, sport, spec.commit_sha, spec.model_sha256)
        content, *_ = stage_reader(spec, stage)
        parent = root/run_id
        parent.mkdir(mode=0o700, exist_ok=True)
        _private(parent)
        attempt = parent/str(claim.generation)
        attempt.mkdir(mode=0o700)
        inputs = attempt/"inputs"
        inputs.mkdir(mode=0o700)
        for name, raw in content.items():
            _write(inputs/name, raw)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        return reject("NO_PROVENANCE", "INPUT_REJECTED")
    if not registry.renew(claim, timeout + 60):
        return "LEASE_LOST"
    try:
        subprocess.run([sys.executable,"-I","-B","-c",child,str(checkout),json.dumps(asdict(spec)),
                        str(inputs),str(attempt/"outputs")], cwd=checkout,
                       env={"PATH":os.defpath,"LANG":"C.UTF-8"}, timeout=timeout, check=True, umask=0o077,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return reject("RUNNER_FAILED", "RUNNER_TIMEOUT")
    except (OSError, subprocess.CalledProcessError):
        return reject("RUNNER_FAILED", "RUNNER_FAILED")
    if not registry.renew(claim, 300):
        return "LEASE_LOST"
    try:
        check_checkout(checkout, sport, spec.commit_sha, spec.model_sha256)
        return "ACCEPTED_PAPER_REPLAY" if accept_attempt(registry, claim, root) else "LEASE_LOST"
    except (OSError, ValueError, RuntimeError):
        return reject("AUDIT_FAILED", "OUTPUT_REJECTED")

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--checkout", type=Path, required=True)
    p.add_argument("--stage", type=Path, required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--worker", default="cbb-replay")
    p.add_argument("--timeout", type=int, default=120)
    args = p.parse_args(argv)
    result = run_cbb_once(RunRegistry(args.root), args.run_id, args.stage, args.checkout,
                          args.worker, timeout=args.timeout)
    print(result)
    return 0 if result in ("ACCEPTED_PAPER_REPLAY", "ALREADY_ACCEPTED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
