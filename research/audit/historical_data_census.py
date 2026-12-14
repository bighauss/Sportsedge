"""Read-only historical CSV census. Counts are descriptive, never PIT proof.

Usage: python research/audit/historical_data_census.py manifest.json
Manifest: {"datasets": [{"sport":"CBB","kind":"player_game","source":"provider",
 "files":["player_games.csv"],"key":["game_id","player_id"],"season":"season",
 "player":"player_id"}]}
Paths resolve relative to manifest. One entry per sport/kind/source; partitions
are deduplicated on the declared native identity. No pooling across providers.
Keep manifests and outputs containing private paths/records outside GitHub.
"""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

SPORTS = ("CBB", "CFB", "NFL")
KINDS = ("game", "player_game", "odds", "play", "team_game")
REQUIRED_KEYS = {"game": 1, "player_game": 2, "odds": 2, "play": 2, "team_game": 2}


def census(manifest_path):
    path = Path(manifest_path)
    spec = json.loads(path.read_text(encoding="utf-8"))
    datasets = spec["datasets"]
    if not isinstance(datasets, list):
        raise ValueError("datasets must be a list")
    reports, groups = [], set()
    for ds in datasets:
        sport, kind, source = (ds[k] for k in ("sport", "kind", "source"))
        group = (sport, kind, source)
        if sport not in SPORTS or kind not in KINDS or not isinstance(source, str) or not source.strip() or group in groups:
            raise ValueError("invalid or duplicate dataset group")
        groups.add(group)
        keys, season = ds["key"], ds["season"]
        player = ds.get("player")
        files = ds["files"]
        if (not isinstance(keys, list) or len(keys) < REQUIRED_KEYS[kind]
                or len(set(keys)) != len(keys) or not isinstance(season, str)
                or not isinstance(files, list) or not files
                or (kind == "player_game" and player not in keys)):
            raise ValueError("invalid identity/season/files specification")
        columns = keys + [season] + ([player] if player else [])
        if any(not isinstance(c, str) or not c.strip() for c in columns):
            raise ValueError("invalid column name")
        seen, players, by_season, hashes = {}, set(), Counter(), set()
        rows, duplicates, invalid, conflicts = 0, 0, 0, 0
        artifacts = []
        for name in files:
            raw = (path.parent / name).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in hashes:
                raise ValueError("duplicate partition bytes")
            hashes.add(digest)
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
            header = reader.fieldnames or []
            if len(header) != len(set(header)) or not set(columns).issubset(header):
                raise ValueError("missing or duplicate CSV headers")
            count = 0
            for row in reader:
                count += 1
                rows += 1
                if None in row or any(v is None for v in row.values()) or any(not row[c].strip() for c in columns):
                    invalid += 1
                    continue
                identity = tuple(row[c].strip() for c in keys)
                yr = row[season].strip()
                pid = row[player].strip() if player else None
                # Different payloads under the same native identity are conflicts,
                # not silently interchangeable revisions.
                fingerprint = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
                if identity in seen:
                    duplicates += 1
                    conflicts += int(seen[identity] != fingerprint)
                    continue
                seen[identity] = fingerprint
                by_season[yr] += 1
                if pid is not None:
                    players.add(pid)
            artifacts.append({"sha256": digest, "rows": count})
        reports.append({"sport": sport, "kind": kind, "source": source,
                        "rows": rows, "unique_keys": len(seen), "duplicates": duplicates,
                        "conflicting_duplicate_rows": conflicts, "invalid_rows": invalid,
                        "unique_players": len(players) if player else None,
                        "by_season": dict(sorted(by_season.items())), "artifacts": artifacts,
                        "status": "REVIEW_REQUIRED" if invalid or conflicts or not seen else "COUNTED",
                        "identity_fields": keys, "pit_verified": False})
    missing = [{"sport": sport, "kind": kind, "status": "NOT_INVENTORIED"}
               for sport in SPORTS for kind in KINDS
               if not any(g[:2] == (sport, kind) for g in groups)]
    return {"datasets": reports, "missing": missing, "source_authentication": False,
            "wager_eligible": False, "stake_u": 0,
            "note": "Native identities only; do not sum sources or treat counts as point-in-time evidence."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    args = parser.parse_args()
    result = census(args.manifest)
    print(json.dumps(result, indent=2))
    return int(any(d["status"] != "COUNTED" for d in result["datasets"]))


if __name__ == "__main__":
    raise SystemExit(main())
