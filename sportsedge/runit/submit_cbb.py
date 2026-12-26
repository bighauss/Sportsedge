"""Submit one CBB "Run it" through the canonical dispatcher, the same way from any agent.

Every agent in the cross-agent acceptance test runs this with the same private inputs:

    python3 -m sportsedge.runit.submit_cbb --agent claude --bundle bundle.json \
        --season 2027 --board-utc 2026-12-17T23:05:00Z --lane lane.json \
        --screenshot shot1.png --screenshot shot2.png --out ~/private/run1

- The bundle is the decrypted output of the owner-run cbb-private-source workflow.
- The board time is read off the DraftKings screenshot clock; it is also the freeze time,
  so two agents pricing the same board get the same card bytes.
- Screenshots are hashed, never sent: the odds snapshot is the sorted list of their
  SHA-256s, so the order they were attached in does not matter.
- The token comes from SPORTSEDGE_AGENT_TOKEN, never the command line.

The full receipt is written privately (0600) to --out. Only the acceptance block, hold
reasons and commit are printed, and that is all an agent posts publicly.
"""
import argparse
import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from sportsedge.runit import dispatch as D

ROOT = Path(__file__).resolve().parents[2]


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def screenshot_manifest(paths):
    """Order-independent odds snapshot: the sorted SHA-256 of every screenshot."""
    return _canonical({"kind": "SPORTSEDGE_DK_SCREENSHOTS_V1",
                       "screenshot_sha256": sorted(_sha(Path(p).read_bytes()) for p in paths)})


def build_inputs(source, *, season, board_utc, lane, lane_check=None):
    """Canonical dispatch inputs from an unpacked private bundle and a transcribed board."""
    sys.path.insert(0, str(ROOT / "tools"))
    import cbb_private_source_run as P
    data = P.build_inputs(source)
    data["ratings_body"] = {"b64": base64.b64encode(data["ratings_body"]).decode()}
    doc = dict(data, season=season, now_utc=board_utc, captured_utc=board_utc,
               board_captured_utc=board_utc, board_lane=lane)
    if lane_check is not None:
        doc["board_lane_check"] = lane_check
    return _canonical(doc)


def submit(*, agent, token, odds_bytes, inputs_bytes, registry_dir=None):
    return D.dispatch(
        "CBB",
        model_sha256=_sha((ROOT / D.WIRED["CBB"]).read_bytes()),
        odds_snapshot_sha256=_sha(odds_bytes), inputs_sha256=_sha(inputs_bytes), seed=0,
        odds_bytes=odds_bytes, inputs_bytes=inputs_bytes, registry_dir=registry_dir,
        agent_id=agent, agent_token=token,
        code_sha256=D._code_pin("CBB"), commit_sha=D._head_commit())


def public_summary(receipt):
    return {"agent_id": receipt.get("agent_id") or receipt.get("reader_agent_id"),
            "commit_sha": receipt.get("commit_sha"), "hold_reasons": receipt.get("hold_reasons"),
            "duplicate": bool(receipt.get("duplicate")), "acceptance": receipt.get("acceptance")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--agent", required=True)
    ap.add_argument("--bundle", required=True, type=Path)
    ap.add_argument("--season", required=True, type=int)
    ap.add_argument("--board-utc", required=True)
    ap.add_argument("--lane", required=True, type=Path)
    ap.add_argument("--lane-check", type=Path)
    ap.add_argument("--screenshot", action="append", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    token = os.environ.get("SPORTSEDGE_AGENT_TOKEN")
    if not token:
        print("SPORTSEDGE_AGENT_TOKEN is not set", file=sys.stderr)
        return 2
    sys.path.insert(0, str(ROOT / "tools"))
    import cbb_private_source_run as P
    source = P.unpack(a.bundle.read_bytes(), P.checked_time(a.board_utc), a.season)
    inputs = build_inputs(source, season=a.season, board_utc=a.board_utc,
                          lane=json.loads(a.lane.read_text()),
                          lane_check=json.loads(a.lane_check.read_text()) if a.lane_check else None)
    receipt = submit(agent=a.agent, token=token, odds_bytes=screenshot_manifest(a.screenshot),
                     inputs_bytes=inputs)
    a.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = a.out / "receipt.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(receipt, fh, indent=2, sort_keys=True, default=str)
    print(json.dumps(public_summary(receipt), indent=2, sort_keys=True))
    return 0 if receipt.get("acceptance") else 1


if __name__ == "__main__":
    sys.exit(main())
