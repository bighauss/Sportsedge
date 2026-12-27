# Recovery runbook

PAPER / 0u. `tools/recover.py` reads, checks and rebuilds on this machine. It has no push, upload or download command.

## Make a backup you can check later
1. Copy the folder (warehouse, private captures, patches) to the backup place.
2. `python tools/recover.py snapshot --root BACKUP --out BACKUP.manifest.json`, and keep the manifest somewhere else.
   Write down the printed `manifest_sha256`. A manifest is never overwritten.

## Check a backup
`python tools/recover.py verify --root BACKUP --manifest BACKUP.manifest.json`
- `missing` or `changed`: stop, that copy is damaged. Use another copy. Do not make a new manifest from the damaged one.
- `extra` files are listed and do not fail the check.
- Each warehouse table also re-checks its own hash when it is read (`sportsedge/data/warehouse.py as_of`).

## Get lost commits back from patch files
`python tools/recover.py patches --repo REPO --base BASE_COMMIT --patches PATCH_DIR --into NEW_DIR --expect-tree TREE`
- `TREE` is `git rev-parse BRANCH^{tree}`, written down when the patches were made.
- The replay runs in a new detached worktree. No branch moves. Remove it with `git worktree remove NEW_DIR`.

## Rebuild outputs
`python tools/recover.py rebuild --plan docs/recovery/rebuild_plan.json --repo . --inputs INPUT_DIR --out NEW_DIR`

| state | meaning |
|---|---|
| `REBUILT` | every output has the pinned hash |
| `INPUTS_NOT_PINNED` | an input is missing or has other bytes; the step was not run |
| `OUTPUT_NOT_REPRODUCED` | it ran, but an output differs or was not written |
| `UNPINNED` | it ran, but no hash was recorded to compare with |
| `STEP_FAILED` | the script failed |

Add a step for each output worth keeping, with the hash of the original output. Steps that read private DraftKings
prices belong in a private plan file, not in this repo.

## What cannot be rebuilt
- Captures not taken at the time (lines, splits, injury status). A download today is a new observation, not the old one.
- Release files that nflverse or SportsDataverse have since revised. Only the stored bytes show what was known then.
- The November 9 originals listed as missing in `DRIVE_SOURCE_INDEX_20261115.md`.
