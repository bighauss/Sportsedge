# RUN IT operations — how to read a lane record

PAPER / 0u. This note is for an operator reading GitHub issue
[687](https://github.com/bighauss/Sportsedge/issues/687). It is not a card,
not a merge, and not a stake. It names no private path, key, token, or host.

The read-only status view for this lane is `web/console/status.html` inside
the existing research console. It loads the committed record
`web/console/status.json`: `certified` false, `live_execution` false,
`official_counted` 0, `approved_stake_u` 0, the command list, and no final
card. If that file cannot be read, the page keeps those same zeros and does
not invent a price or a stake. It does not show picks, lines, or stake
recommendations. NBA and NHL are not command targets on that view.

## What a lane record is

Issue 687 is the command center. Each lane posts its own record there.
A record is a status note about one branch of work. It is not a betting
card and it does not authorize execution.

Read these six fields from the record itself. Do not fill a blank from a
different comment, a different pull request, or a short SHA prefix.

| Field | What to copy | What not to assume |
|---|---|---|
| Lane name | The work stream named in that post | That this lane's result belongs to another lane |
| Agent | Who did the work | That a second agent reviewed it |
| Branch | The git branch the commit is on | That the branch was merged |
| Full SHA | The complete commit hash (40 hex characters) | That a 7- or 8-character prefix is enough to review |
| Tests | The command that was run and the result, pass or fail | That a local pass is independent review or a green required check |
| Blockers | What the author says still stops the lane | That "none" clears certification, the merge pause, or a formal review |

If any field is missing, the record is incomplete. Do not treat an incomplete
record as a cleared gate, a final card, or a merge.

## Merge pause

The merge pause stays in force until it is lifted on issue 687 by the owner.

- Drafts stay drafts. A new or updated pull request is not a merge.
- Exact-head review is required. A review, a check, or a test log for any
  other SHA does not cover a later head. Compare the full SHA in the record
  to the pull request head before believing the record.
- A skipped `pull_request` check is not the verdict. Only a check that
  actually ran on that exact head can be cited, and a skip is not a pass.
  A failed check is not a pass.

Nothing in a lane record lifts the pause.

## Separate lanes

**#773 evidence** and **#780** are separate lanes. Do not merge their claims
into this mobile dashboard record, and do not paste this dashboard's SHA
onto either of them.

- **#773 evidence** is the paired-holdout reproduction lane (or a
  demonstration that the public tree cannot reproduce it) and the
  frozen-output parity artifact. Read its branch, full SHA, tests, and
  blockers only from its own record on issue 687.
- **#780** is the dispatcher draft lane (`Run it` through the dispatcher).
  Its head, tests, and blockers are whatever its own record says. This
  status page does not dispatch #780 and does not repeat its receipt work.

The mobile dashboard and operations-doc lane is `web/console/status.html`,
`web/console/status.json`, and this file, on its own branch.

## Command names

The status view lists these names and does not run them:

- Run it
- Run it ALL
- Run it NFL/CBB/CFB/MLB/PGA
- Grade it
- Audit it
- Repair it
- Show me the final card
- Show me system status

`Show me the final card` on that view means no final card is available.
`Show me system status` is the page itself: certified false, live execution
false, official counted 0, approved stake 0u.

## Check

From the repository root:

```bash
python3.11 -m unittest tests.test_console_status_page
```

The check reads `web/console/status.html` and `web/console/status.json`.
It requires `certified` false, `official_counted` 0, and `approved_stake_u` 0,
and it rejects a sample American price written as `-110`.
It does not call a network and it does not grade a slate.
