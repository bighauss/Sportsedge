"""Workflow entry point for run-it-bridge.yml. No shell ever sees request text.

Usage: python tools/run_it_bridge_main.py EVENT_JSON COMMENTS_JSON OUT_DIR
Writes OUT_DIR/{status.json, board.csv | lines.json, exclusions.json} and GITHUB_OUTPUT keys.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_it_bridge as B  # noqa: E402

ALLOWED_AUTHORS = {"bighauss"}
BOT = "github-actions[bot]"


def decide(event, comments, now):
    c = event.get("comment") or {}
    author = (c.get("user") or {}).get("login", "")
    if author == BOT or (c.get("user") or {}).get("type") == "Bot":
        return {"state": "IGNORED", "reason": "BOT_AUTHOR"}
    try:
        req = B.parse_comment(c.get("body", ""))
    except B.BridgeError as e:
        return {"state": "BLOCKED", "reason": str(e), "author_ok": author in ALLOWED_AUTHORS}
    if req is None:
        return {"state": "IGNORED", "reason": "NO_REQUEST"}
    rid = req["request_id"]
    if author not in ALLOWED_AUTHORS:
        return {"state": "BLOCKED", "reason": "UNAUTHORIZED_AUTHOR", "request_id": rid, "author_ok": False}
    for prior in comments:
        if (prior.get("user") or {}).get("login") == BOT and f"request `{rid}`" in prior.get("body", "") \
                and ("ACCEPTED" in prior.get("body", "") or "DONE" in prior.get("body", "")):
            return {"state": "IGNORED", "reason": "ALREADY_PROCESSED", "request_id": rid}
    parts = []
    for prior in comments:
        if (prior.get("user") or {}).get("login") not in ALLOWED_AUTHORS:
            continue
        try:
            p = B.parse_comment(prior.get("body", ""))
        except B.BridgeError:
            continue
        if p and p["request_id"] == rid:
            parts.append(p)
    if not any(p == req for p in parts):
        parts.append(req)
    try:
        full = B.assemble(parts)
        if full is None:
            got = sorted({p.get("part", 1) for p in parts})
            return {"state": "WAITING", "reason": "PARTS_MISSING", "request_id": rid,
                    "have": got, "parts": req.get("parts", 1)}
        if full["sport"] == "CBB":
            text, excl, counts = B.normalize_cbb(full["board_csv"], full["captured_utc"], now)
        else:
            text, excl, counts = B.normalize_cfb(full["lines_json"], full["captured_utc"], now)
    except B.BridgeError as e:
        return {"state": "BLOCKED", "reason": str(e), "request_id": rid, "author_ok": True}
    return {"state": "ACCEPTED", "request_id": rid, "sport": full["sport"],
            "capture_source": full["capture_source"], "captured_utc": full["captured_utc"],
            "capture_sha256": B.capture_sha(text), "counts": counts,
            "_input": text, "_exclusions": excl}


def main(argv):
    event = json.loads(Path(argv[1]).read_text())
    comments = json.loads(Path(argv[2]).read_text())
    out = Path(argv[3])
    out.mkdir(parents=True, exist_ok=True)
    st = decide(event, comments, B.now_utc())
    if st["state"] == "ACCEPTED":
        name = "board.csv" if st["sport"] == "CBB" else "lines.json"
        (out / name).write_text(st.pop("_input"))
        (out / "exclusions.json").write_text(json.dumps(st.pop("_exclusions"), indent=1))
    (out / "status.json").write_text(json.dumps(st, indent=1, sort_keys=True))
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"state={st['state']}\n")
        f.write(f"sport={st.get('sport', '')}\n")
        f.write(f"request_id={st.get('request_id', '')}\n")
        f.write(f"captured_utc={st.get('captured_utc', '')}\n")
        f.write(f"post={'true' if st['state'] in ('BLOCKED', 'WAITING') and st.get('author_ok', True) else 'false'}\n")
    print(json.dumps({k: v for k, v in st.items()}, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv)
