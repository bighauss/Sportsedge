"""Vendor CFBD's published OpenAPI schemas for the endpoints cfb_run_it fetches.

Round 7 (audit C1 gap 2): ROW_SCHEMA_KEYS used to be a hand-written field
vocabulary. It did not cover CFBD's documented payload fields, so the round 6
schema closure withheld full-field legitimate rows (advanced / ratings /
returning / teams / venues). The vocabulary is now DERIVED from ground truth:
this script fetches the provider's published OpenAPI document
(https://api.collegefootballdata.com/api-docs.json, no key required), extracts
the GET 200 response schema for every endpoint capture_cfbd() fetches, plus
every component schema reachable from them, and writes the snapshot to
cfbd_api_schemas.json next to this file. cfb_run_it derives CFBD_SCHEMA_KEYS
from that snapshot at import time; CI never needs the network. Re-run this
script (network required) whenever CFBD's published schema changes -- the
vocabulary-completeness test in test_cfb_run_it_audit_fixes.py fails loudly
if the snapshot and the derived vocabulary ever disagree.

Usage: python3 vendor_cfbd_schemas.py [source-url]
"""
import datetime as dt
import hashlib
import json
import os
import sys
import urllib.request

SOURCE_URL = "https://api.collegefootballdata.com/api-docs.json"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cfbd_api_schemas.json")

# The channels capture_cfbd() fetches, mapped to their CFBD paths. The three
# player channels share one path (and therefore one response schema).
ENDPOINTS = {
    "games": "/games",
    "advanced": "/stats/season/advanced",
    "team_stats": "/stats/season",
    "talent": "/talent",
    "returning": "/player/returning",
    "ratings": "/ratings/sp",
    "teams": "/teams/fbs",
    "venues": "/venues",
    "player_rushing": "/stats/player/season",
    "player_passing": "/stats/player/season",
    "player_receiving": "/stats/player/season",
}


def _reachable_components(node, components, acc):
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            name = ref.rsplit("/", 1)[-1]
            if name not in acc:
                acc.add(name)
                _reachable_components(components[name], components, acc)
        for v in node.values():
            _reachable_components(v, components, acc)
    elif isinstance(node, list):
        for v in node:
            _reachable_components(v, components, acc)


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else SOURCE_URL
    req = urllib.request.Request(url, headers={"User-Agent": "sportsedge-vendor/1"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    spec = json.loads(raw)
    components = spec["components"]["schemas"]
    endpoints, reachable = {}, set()
    for channel, path in ENDPOINTS.items():
        schema = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        endpoints[channel] = {"path": path, "response_schema": schema}
        _reachable_components(schema, components, reachable)
    snapshot = {
        "source": url,
        "api_title": spec.get("info", {}).get("title"),
        "api_version": spec.get("info", {}).get("version"),
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "endpoints": endpoints,
        "components": {name: components[name] for name in sorted(reachable)},
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(snapshot, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"wrote {OUT}: {len(endpoints)} endpoints, {len(reachable)} component schemas, "
          f"source sha256 {snapshot['source_sha256']}")


if __name__ == "__main__":
    main()
