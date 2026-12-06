# Capture integrity checker

Owner priority (#57, 2026-12-06). PAPER / 0u. It checks a DraftKings rendered-page capture CSV in Drive right after its
window, before enrollment or scoring uses it. Output is counts only, never prices. It never edits, renames, deletes or
backfills a capture.

## Run

```
python3 -I capture_check.py --meta DRIVE_META.json --window-start ISO --window-end ISO --capture-date YYYY-MM-DD \
    --file CAPTURE.csv --drive-id ID [--games nflverse_games.csv --expect-kickoff ISO ...] --out RESULT.json
```

`DRIVE_META.json` is a list of `{id, name, createdTime, modifiedTime, fileSize, revisions}` for every Drive file with
the window's name prefix. `revisions` is the length of the Drive revisions list, or -1 if it could not be read.
Exit status: 0 OK, 1 DEGRADED, 2 FAIL.

## Verdicts

FAIL means the file cannot serve as evidence:
- no file was created in the window, or the file was created outside it;
- the downloaded id is not in the listing;
- size mismatch, more than one revision, or overwritten (modifiedTime ≠ createdTime);
- empty file or missing columns;
- a row has a capture time after the Drive receipt, or outside the declared capture window (owner repro
  c7448391705: a 1:00 AM row in a 16:30–17:00Z window used to pass as OK);
- a row's `capture_utc` contradicts its `capture_time_ct`;
- an expected game has no ELIGIBLE row.

Quarantine: any malformed, out-of-window, post-receipt, invalid-priced, off-schedule or post-kickoff row, or any row
in a conflicting duplicate, is excluded from coverage. Coverage (`info.games_eligible`) counts eligible rows only.

SHA-256 receipts (`sha_receipt.py`): Drive metadata is not cryptographic proof. `record` writes hashes only (no
content); commit and push it; `verify` writes a POINTER (repo, branch, full commit SHA, receipts path).

RECEIPT-TRUST-01 (owner #57 c7448530490): a pointer or verify JSON is never trusted as written. Before this fix a
hand-written `{status: VERIFIED, push_utc, sha256}` file passed `verified_before`. Now, with `--sha-verify POINTER`
and `--receipt-repo`, the checker re-reads the committed receipts bytes from the git object store and asks the GitHub
server for the push of that exact commit on that exact branch. A capture is `SHA_VERIFIED_BEFORE_START` only if that
push is **strictly** before the first expected kickoff. Otherwise it is `METADATA_ONLY_UNVERIFIED` and DEGRADED,
with `info.sha_receipt.reasons`.

`verdict` is source integrity only. `evidence_status` is `EVIDENCE_GRADE` only with a non-FAIL verdict **and** a
verified hash before start. Do not treat `verdict: OK` alone as verified evidence.

DEGRADED means usable but flagged:
- several files in the window;
- malformed rows or an unparseable capture time;
- invalid prices or conflicting duplicate rows;
- rows captured at or after kickoff;
- a game not on the schedule, or outside the expected waves;
- a capture span over 30 minutes.

One-sided DK props (for example Anytime TD with no "No" price) are counted in `info.one_sided_rows`, not flagged.

The Drive connector exposes no md5. "These bytes are the original upload" is shown by all of: download by id, size
match, exactly one revision, and modifiedTime == createdTime.

## Real-data smoke (local, aggregates only)

| File | Verdict | Flags |
|---|---|---|
| `nfl_props_20261203_primetime_close.csv` (KC@LA expected) | DEGRADED | 1 conflicting duplicate; 18 one-sided Anytime TD rows; capture 00:45–00:49Z, before the 00:51Z receipt |
| `cbb_lines_20261205_morning.csv` | DEGRADED | 4 conflicting duplicates; capture span 15:04–15:34Z |

## Not built yet

- Daily paired CBB captures.
- MLB opening-line capture.

Both use the same checker once their file names and windows are set.

## Capture-time hash posts (`comment_receipt.py`)
From Dec 6, each capture job posts its file's hash in its #57 post (capture owner's four rules: one line per file with
name, Drive ID, byte count and lowercase SHA-256; hash the final bytes; never edit; post before the first start). Pass
`--comment-receipt OWNER/REPO#ISSUE:COMMENT_ID --comment-author LOGIN [--comment-app SLUG]` to the checker. Each run
re-fetches the comment from the GitHub API and accepts it only if:
- it is on that issue and posted by an allowed author (and app, if given);
- it was never edited (`updated_at == created_at`; any later update fails closed);
- one line holds the file's SHA-256, its exact byte count and its Drive ID;
- GitHub's `created_at` is strictly before the first expected kickoff.

The earliest valid source wins: a git push receipt or an issue comment. `info.sha_receipt.source` names it.
**Author/app:** #57 posts all show the owner's login, but each poster's GitHub App differs. The capture owner posts via
`meta-muse-ai`; this lane posts via `claude-github-mcp-connector`. Pass `--comment-app meta-muse-ai` so that only the
capture jobs' posts count. First live check (Dec 5 late 7:30 CT CBB wave, comment 7449031048): passed. Posted
01:16:01Z, 19 min before the 01:35Z tips; hash, 26016 bytes and Drive ID matched; never edited. The wrong app is
rejected (APP_NOT_ALLOWED).
