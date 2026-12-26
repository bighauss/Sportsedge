# Public governance check

This is the public governance check, not a private Sentinel replacement.
The repository has no public Sentinel package and no public branch named
`sentinel`. This checker is not a second monitoring product or dashboard.
It does not page, merge, auto-revert, revert #777 or #778, or lift Isaac's
pause. It only reports stable codes from JSON the caller already has.
PAPER / 0u. No network and no credentials.

## Codes

| Code | Meaning |
| --- | --- |
| `MERGED_WITHOUT_EXACT_HEAD_REVIEW` | Merged PR whose reviews include no formal `APPROVED` review with `commit_id` equal to the merged head SHA. An older SHA does not count. Zero reviews counts. |
| `MERGED_DURING_PAUSE` | `merged_at >= 2026-12-16T05:24:00Z` (Isaac's pause, 11:24 PM CT on Dec 15, 2026). Report only. |
| `SKIP_COUNTED_AS_PASS` | Caller marks the pull_request twin of `trusted-high-risk-manifest` as the verdict when its conclusion is `skipped` or `success`. |
| `SKIP_IS_NOT_THE_VERDICT` | Result code when the caller passes that twin **skip** in as the claimed verdict. |

The verdict is the `pull_request_target` job `trusted-high-risk-manifest`.
The same job on `pull_request` is skipped by design
(`if: github.event_name == 'pull_request_target'` in
`.github/workflows/agent-high-risk-governance.yml`). That skipped twin is
not a pass and not a failure. Leaving it unclaimed is not a violation.

`counts_as_pass` and `counts_as_failure` stay false for that twin.
`auto_revert` and `pause_lifted` stay false on every report. A record
shaped like the public #777 / #778 merges (no exact-head `APPROVED`
review, `merged_at` after the pause) is reported and not reverted.

## Lifecycle

DETECT, CLASSIFY, ASSIGN, REPAIR, TEST, INDEPENDENTLY VERIFY, CLOSE.
`open_case` is DETECT. `advance_case` is the only later step. Both read
the classifiers above. They do not call the network, merge, auto-revert,
or lift the pause. `official_counted` stays 0. `counts_as_pass` stays
false.

The merge pause defaults to on. REPAIR then raises
`REPAIR_REFUSED_MERGE_PAUSE`. CLOSE raises `CLOSE_REFUSED_UNVERIFIED`
unless the recorded test passed and a different verifier has agreed.
Empty input is refused. A request to merge is refused.

## Input

UTC timestamps use a `Z` suffix. `head_sha` is the PR head at merge, not
the merge commit. `claimed_as_verdict: true` means `check_run` is being
offered as the verdict.

```json
{
  "schema": "sportsedge-public-governance-check-v1",
  "pull_request": {
    "merged": true,
    "merged_at": "2026-12-16T05:23:59Z",
    "head_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "reviews": [
      {"state": "APPROVED", "commit_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
    ]
  },
  "check_run": {
    "name": "trusted-high-risk-manifest",
    "event_name": "pull_request",
    "conclusion": "skipped"
  },
  "claimed_as_verdict": false
}
```

## Run

```sh
python3.11 -m unittest tools.test_governance_sentinel -v
```

Tests read local JSON fixtures only. They do not call the network or `gh`.
