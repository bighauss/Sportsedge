# CBB daily job: fresh-session runbook (PAPER / 0u / NON_COUNTED)

Each morning a **new** cloud session runs this. Nothing from earlier days is on its disk. Originals live in the owner's
**private** Google Drive folder (its ID is in the scheduled task's prompt, not here). The public repo gets receipts,
hash-only manifests and aggregates only.

**Cost rule: $0.** No paid service, API, runner or plan. Never touch GitHub billing or settings. Pushes to these
branches only (public repo, standard runners). If a step's cost can't be shown to be zero, skip it and report.

**Never** rebuild a missed pregame snapshot from newer data. **Never** commit Torvik bytes, DK captures, prices,
per-row grade files or `*.LOCAL_with_market.json`. **Never** edit `cbb_1h.py`, `fit_2025_26.json`, `bo1_forward.py`
or `forward.py`.

## 0. Setup
`S` = this session's scratchpad. `D` = today's Central date; `P` = D-1.
```
git fetch origin claude/gracious-dirac-5rd52u claude/torvik-pace-forward-20261205 claude/capture-integrity-check
git worktree add $S/g origin/claude/gracious-dirac-5rd52u        # then: cd $S/g && git checkout -B claude/gracious-dirac-5rd52u
git worktree add $S/t origin/claude/torvik-pace-forward-20261205  # checkout -B claude/torvik-pace-forward-20261205
git worktree add $S/c origin/claude/capture-integrity-check       # checkout -B claude/capture-integrity-check
T=$S/t/research/torvik_pace_forward; FI="python3 -I $S/g/research/cbb_daily/frozen_inputs.py"
mkdir -p $S/tfwd/grades $S/espn $S/c1h $S/bo1 $S/receipts/files; touch $S/receipts/comment_checks.log
```
Check sha256 before use, else record `SHA_MISMATCH` and stop that section:
`cbb_1h.py` e49bfd8908256bae64a3d246650cb4d51e059b4669c9ccdb8dbe7e16e3123fbe,
`bo1_forward.py` 58de19e8c0fa6b9517555ea7fc47c8d7dd8483d7ea985fda455f25ba0059a1a9.

## A1. Snapshot today (before the first ESPN tip)
1. `cd $T && python3 -I forward.py snapshot --out $S/tfwd --date-ct D`. If `pre_tip` is false, record it; never retry
   with later data for a past tip.
2. `$FI manifest --date D --csv <csv> --slate <espn_slate> --receipt <receipt> --out $T/receipts/manifest_D.json`
3. Copy the receipt to `$T/receipts/`, commit receipt + manifest on the torvik branch, push.
4. Upload the CSV, ESPN slate and receipt to the private folder (Drive `create_file`, `disableConversionToGoogleType`
   true, file reference `sha256:<hex>:<path>`). Download the CSV back and check its sha256 matches.

## A2. Grade yesterday (P)
1. Search the private folder for `torvik_receipt_P_*`. None → `SNAPSHOT_MISSED P` (sections A2 and E). Never grade
   from another source.
2. Download its CSV, slate and receipt into `$S/tfwd/`. Verify:
   `$FI verify-snapshot --date P --csv .. --slate .. --receipt .. --repo-dir $S/t --commit $(git -C $S/t log -1
   --format=%H -- research/torvik_pace_forward/receipts/manifest_P.json) --receipt-path
   research/torvik_pace_forward/receipts/<receipt name> --manifest-path research/torvik_pace_forward/receipts/manifest_P.json
   --repo bighauss/Sportsedge --branch claude/torvik-pace-forward-20261205`. `FAIL` → record and do not grade P.
3. ESPN finals for P (forward.py `ESPN_URL`, `curl --compressed`) → `$S/espn/cbb_P_final_raw.json`. Run
   `$FI verify-fixtures --slate <slate> --final $S/espn/cbb_P_final_raw.json`. `FAIL` → record and do not grade P.
   Then (amendment R1, slates from 2026-12-19 on) run `$FI reorient-finals --slate <slate> --final
   $S/espn/cbb_P_final_raw.json --out $S/espn/cbb_P_final.json`. Every scorer below (A2.7, D, E) reads
   `$S/espn/cbb_P_final.json` (`cbb_1h.py` reads exactly that path). Report `reoriented_event_ids`.
4. Morning capture: in the owner's capture folder (ID in the prompt), find `cbb_lines_<YYYYMMDD>_morning.csv` for P.
   Download it to `$S/receipts/files/<drive_id>/<name>`. None → every game `NO_DK_TOTAL` for A2 (counted); D and E
   are not graded for P.
5. Receipt: find Muse's comment on #687 whose body names the file (page through
   `issues/687/comments?since=<P>T00:00:00Z`). Run `$S/c/research/capture_check/comment_receipt.py check --comment
   bighauss/Sportsedge#687:<id> --file <capture> --drive-id <id> --before <P first ESPN tip> --author bighauss
   --app meta-muse-ai`. Append `name<TAB>id<TAB>STATUS<TAB>posted<TAB>reasons` to `$S/receipts/comment_checks.log`;
   no comment → `NO_HASH_POST`.
6. Record the capture's hash on the capture-integrity branch
   (`sha_receipt.py record --file <path>=<drive_id>:<name>:<drive createdTime>`), commit, push.
7. `cd $T && python3 -I forward.py grade --snapshot .. --receipt .. --morning .. --espn $S/espn/cbb_P_final.json --out $S/tfwd/grades/grade_P.json`
8. `$FI torvik-aggregate --rows $S/tfwd/grades/grade_P.json --out $T/results/grade_P_aggregate.json`; commit, push.
   Upload `grade_P.json` to the private folder as `torvik_grade_rows_P.json`.
9. From 5 graded dates: download every `torvik_grade_rows_*.json`, check each sha256 against its committed
   aggregate's `rows_file_sha256`, run `forward.py summary`, commit `results/summary_latest.json`.

## B, C
Props pricing is stopped (owner scope). The board is skipped: note `BOARD_SKIPPED_OWNER_SCOPE` in the report.

## D. C1H (P on or after 2026-12-13, capture present)
`cd $S/g && python3 -I research/cbb_first_half/cbb_1h.py research/cbb_first_half/fit_2025_26.json $S $T
$S/c1h/c1h_P.json <YYYYMMDD> $S/receipts/comment_checks.log` → commit `research/cbb_first_half/forward/c1h_P.json`.
Stopping: 800 rows from at least 250 games, or Mar 8, 2027. Futility: at 400 rows, the point estimate is worse than DK
by more than 0.01.

## E. BO1 (P within Dec 13–31, 2026; verified snapshot)
1. `python3 -I research/cbb_blowout/bo1_forward.py $T <csv> <receipt> <capture> $S/espn/cbb_P_final.json
   $S/bo1/bo1_P.json $S/receipts/comment_checks.log`
2. Check `bo1_P.json` has no `p_dk`, price or `_rows_local`, then commit it to `research/cbb_blowout/forward/`.
3. Upload `bo1_P.LOCAL_with_market.json` to the private folder. Commit its sha256 as
   `research/cbb_blowout/forward/bo1_P.local_sha256.txt` (hash only).
4. On the run that grades Dec 31: download every `bo1_*.LOCAL_with_market.json`, check each sha256 against its
   committed `.local_sha256.txt`, then run `research/cbb_blowout/bo1_primary_test.py OUT LOCAL...`. Commit OUT
   (aggregates only) and post it once to #687.

## Report
Post to #687 (never #57) only on: a failure (missed snapshot, `FAIL`, `SHA_MISMATCH`, missing capture or receipt),
Mondays (counts and CIs), C1H futility or stop, or the BO1 final read. No prices or per-game market values. End with
the Claude Code footer. Nothing is a play.
