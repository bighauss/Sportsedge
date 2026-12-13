"""Run the existing NFL bridge from a private, receipt-bound local request; no GitHub delivery."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import run_it_bridge as B
from run_it_bridge_main import prepare, run_model

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from research.nfl_warehouse import warehouse as WH  # noqa: E402

ALIASES = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
ET = ZoneInfo("America/New_York")


def canonical(code):
    return ALIASES.get(code, code)


def verify_kickoffs(acc, warehouse, freeze, clock):
    observation = WH.as_of(warehouse, "schedules", freeze)
    if observation is None:
        raise B.BridgeError("NO_PREGAME_SCHEDULE_RECEIPT")
    receipt, raw = observation
    games = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    boards = json.loads(acc["input"])
    # Player-only rows do not identify a fixture in the existing U1 contract;
    # keep them off this route until roster/inactive receipts are required.
    if boards.get("props_csv"):
        raise B.BridgeError("PRIVATE_PROP_ROSTER_GATE_NOT_WIRED")
    for row in csv.DictReader(io.StringIO(boards["games_csv"])):
        event = [g for g in games if g.get("season") == str(acc["season"])
                 and g.get("week") == str(acc["week"]) and g.get("game_type") == "REG"
                 and (canonical(g.get("away_team")), canonical(g.get("home_team")))
                 == (canonical(row["away"]), canonical(row["home"]))]
        if len(event) != 1:
            raise B.BridgeError("NFL_SCHEDULE_IDENTITY_NOT_UNIQUE")
        g = event[0]
        if g.get("home_score") or g.get("away_score") or not g.get("gametime"):
            raise B.BridgeError("NFL_SCHEDULE_NOT_PREGAME")
        try:
            kickoff = datetime.strptime(f"{g['gameday']} {g['gametime']}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
        except (KeyError, ValueError):
            raise B.BridgeError("NFL_SCHEDULE_NO_KICKOFF") from None
        if clock >= kickoff:
            raise B.BridgeError("NFL_GAME_ALREADY_STARTED")
    return receipt["sha256"]


def execute(request, request_hash, warehouse, output, now=None):
    raw = request.read_bytes()
    if hashlib.sha256(raw).hexdigest() != request_hash:
        raise B.BridgeError("PRIVATE_REQUEST_HASH_MISMATCH")
    request_dict = B.parse_comment("\x60\x60\x60sportsedge-run-it\n" + raw.decode() + "\n\x60\x60\x60")
    if not request_dict or request_dict["sport"] != "NFL":
        raise B.BridgeError("PRIVATE_NFL_REQUEST_REQUIRED")
    clock = now or datetime.now(timezone.utc)
    freeze = clock.isoformat().replace("+00:00", "Z")
    status, acc = prepare([(None, request_dict)], clock)
    if status != "ok":
        raise B.BridgeError(acc if status == "blocked" else "PRIVATE_SINGLE_REQUEST_REQUIRED")
    if not acc["counts"]["games_kept"]:
        raise B.BridgeError("NO_VALID_GAME_ROWS")
    schedule_sha = verify_kickoffs(acc, warehouse, freeze, clock)
    # A new private directory protects intermediate quotes as well as the final result.
    os.umask(0o077)
    output.mkdir(mode=0o700)
    card, codes = run_model(acc, output, REPO, frozen_nfl=(warehouse.resolve(), freeze))
    if card is None:
        raise B.BridgeError(codes[0] if codes else "CARD_NOT_PRODUCED")
    result = {
        "card_sha256": hashlib.sha256((output / "nfl_card.md").read_bytes()).hexdigest(),
        "schedule_sha256": schedule_sha, "request_sha256": request_hash,
        "sha": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True,
                              capture_output=True, text=True).stdout.strip(),
        "freeze_utc": freeze, "counts": acc["counts"], "status": "PAPER_0U",
    }
    (output / "private_run_receipt.json").write_text(json.dumps(result, sort_keys=True) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    parser.add_argument("--warehouse", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    x = parser.parse_args()
    try:
        receipt = execute(x.request, x.request_sha256, x.warehouse, x.out.resolve())
    except (B.BridgeError, WH.Reject) as exc:
        parser.exit(1, f"BLOCKED {str(exc).split(':', 1)[0]}\n")
    except (OSError, ValueError, subprocess.CalledProcessError):
        parser.exit(1, "BLOCKED PRIVATE_RUN_IO_OR_SCHEMA\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
