# Control Center — Monday NFL/CBB private capture preflight

This offline slice prepares the existing private execution lanes. It never
contacts DK or a data provider, uses a credential, launches a runner, writes a
card or calls the public issue-comment bridge. PAPER / 0u. The supervisor must
identify the actual approved runner commit and model pin independently.

## Before the capture

Use an owner-controlled clean checkout and a private 0700 directory outside
the repository. `check_checkout(root, sport, approved_commit, approved_model_sha256)`
checks exact HEAD, visible untracked/modified files, current runner/model
bytes against Git blobs and model SHA against the stated approval.
It cannot decide which pin is approved or prove provenance of a future
process; ignored files/dependencies and independently audited runtime remain
separate concerns. Run again immediately before invoking the existing private
runner. Do not retrieve or use secrets from the control center.

Routes are the existing `models/nfl/runit_nfl.py` (R2; separate D2/U1
experimental output) and `models/cbb/cbb_run_it.py` (CBBD paper card).
Do not substitute an unmerged challenger for the approved runner or model;
record its exact pinned SHA separately if used in an authorized shadow study.

## On the first eligible new receipt

1. Check Jetpost/#687 for a new Muse receipt, from the authorized source with
   original filename, SHA-256, byte count, row count, capture interval, posting
   UTC, and declared orientation. Do not infer a receipt from a message
   promising a capture. Read original bytes only from the authorized private
   handoff, retain them unchanged with 0600 permissions. No quotes in issues,
   logs, notes or hosted fixtures.
2. Obtain the exact event crosswalk from an independent current official
   schedule: original capture away/home labels and a unique provider event ID
   and kickoff/tip UTC. The crosswalk must be verified outside this module;
   no fuzzy name matches, guessed tips, copied DK ID or invented schedule.
3. Invoke the offline preflight with actual values. Example interface only:

   ```python
   from sportsedge.control_center_capture import CaptureReceipt, EventBinding, preflight, check_checkout

   # Populate receipt from authentic metadata, events from independently checked schedule.
   # Named timestamps must be explicit UTC, never inferred from host time.
   receipt = CaptureReceipt(sport, "DK", sha256, byte_count, row_count,
                            capture_start_utc, capture_end_utc, posted_utc,
                            "HOME_SPREAD_HOME_FIRST_TOTAL_OVER_FIRST")
   events = [EventBinding(official_event_id, exact_away_label, exact_home_label, kickoff_utc)]
   report = preflight(original_bytes, receipt, events, asof_utc)
   ```

   Recognizes the seven core Muse CSV fields (`game,market,team,player,line,
   over_price,under_price`); extra columns are retained in the unchanged
   original file. Optional `captured_utc` must fall in the receipt interval.
   With legacy CT-only/no UTC per-row data, the independently verified
   receipt end is a conservative upper bound for timing **only**, never
   stamped onto a row as its actual capture time. If a receipt was not
   posted before an event's start, or the event has started at preflight,
   the row is held. Unknown or ambiguous identity fails closed.

4. Check the dispositions: READY_FOR_NATIVE_CHECKS means raw structural/
   receipt timing consistency **only**. ONE_SIDED_NATIVE_REVIEW preserves
   incomplete/rung offers without making up the other price. Native owner
   scope, eligibility, injury/QB/source clock, team totals/orientation,
   market coverage, line/EV and independent release gates still apply.
   Duplicate primary slots (including moved lines) hold all eligible copies;
   explicit CBB alternate spread/total rows are held under the existing
   owner rule. Unsupported or special families still need native adapter
   checks; this module does not decide they are priceable.

5. Existing private worker only: make the verified native normalized board
   using the existing runner contract, keep raw-vs-derived hashes distinct
   and retain every held row/reason. The raw Muse digest is not automatically
   the digest of the native runner's board. Preserve original inputs and
   verified output receipts, bind the latter with
   `control_center_pipeline.accept_attempt` only after its existing checks.
   Report counts and exact artifact hashes privately; no bet placement or
   live promotion. After kickoff use historical replay and settlement only.

The returned hash/count/disposition report contains no team/market/player
strings or prices. It does not authenticate the receipt author, source
capture, schedule or user approval, and it does not launch or normalize a
card. Native conversion is still a separate private worker operation.

## Verification

```sh
python -m unittest sportsedge.test_control_center_capture -v
```

Synthetic tests use no network, no private board, and a disposable local Git
repository. Capture receipt and private worker access remain required. No
source or release certification is inferred from synthetic success.

## NFL retained capture to R2 replay

`sportsedge.control_center_nfl_board.build_nfl_replay_board` takes the original
CSV bytes, a verified-by-operator receipt and exact single-game schedule
binding, and a declared historical pregame cutoff. It returns a **private**
native board plus a complete row disposition report. Hash/store the board as
`board.raw` and the report separately. The worker's existing pinned manifest
binds the derived board digest; the report connects that digest to the raw
capture and schedule binding. The worker does not independently authenticate
the underlying receipt.

Only full-game and first-half spread, total and moneyline enter this R2
adapter. All six two-sided main pairs are required by this current native
path. Never treat alternates, team totals or props as substitutes. Unmapped,
malformed, late, duplicate and one-sided rows keep explicit reasons. A
historical replay is not a pregame release, a registered pick, a live source
check, or settlement. Do not send either private artifact to public GitHub.
