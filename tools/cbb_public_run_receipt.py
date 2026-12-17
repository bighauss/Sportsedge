"""Create only public CBB workflow status metadata, never reading private evidence."""
import json
import os
from pathlib import Path
import re
import sys

_OUTCOMES = frozenset(("success", "failure", "cancelled", "skipped"))


def build_public_receipt(run_id, run_attempt, model_outcome, evidence_outcome):
    if not all(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)
               for value in (run_id, run_attempt)):
        raise ValueError("CBB_PUBLIC_RUN_ID_INVALID")
    return {
        "schema": "sportsedge-cbb-public-run-receipt-v1",
        "label": "PAPER_0U",
        "run_id": run_id,
        "run_attempt": run_attempt,
        "model_outcome": model_outcome if model_outcome in _OUTCOMES else "unknown",
        "evidence_outcome": evidence_outcome if evidence_outcome in _OUTCOMES else "unknown",
        "status": ("DIAGNOSTIC_COMPLETE" if model_outcome == evidence_outcome == "success"
                   else "DIAGNOSTIC_INCOMPLETE"),
    }


def main():
    env = os.environ
    try:
        if len(sys.argv) != 2:
            raise ValueError("CBB_PUBLIC_TARGET_REQUIRED")
        receipt = build_public_receipt(env.get("GITHUB_RUN_ID"), env.get("GITHUB_RUN_ATTEMPT"),
                                       env.get("MODEL_OUTCOME"), env.get("EVIDENCE_OUTCOME"))
        with Path(sys.argv[1]).open("x", encoding="utf-8") as out:
            out.write(json.dumps(receipt, sort_keys=True) + "\n")
    except (OSError, ValueError, TypeError):
        raise SystemExit("CBB_PUBLIC_METADATA_UNAVAILABLE") from None


if __name__ == "__main__":
    main()
