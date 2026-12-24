# Step 2 Governance Repair: #782 Diagnosis, Exact-Head Review Verification, PR Limit & Dedupe Plan

**Status:** PAPER / 0u | Merge pause active | Zero families validated | $0 spend  
**Coordination HQ:** https://github.com/bighauss/Sportsedge/issues/687  
**Date:** 2026-12-24  

## 1. PR #782 Trusted Governance Check Failure — Root Cause & Fix

- **Failing job:** `Trusted coding-agent high-risk change contract / trusted-high-risk-manifest` (run `49806210400`, job `153450890661`, PR #782 `build/mobile-docs-20261216`, HEAD `fdd59dc7bb920f6acbec6e8d4f0c6ad5421dec62`).
- **Root cause (verified via `git ls-remote` & attempt-2 rerun on Dec 24):** GitHub's synthetic ref `refs/pull/782/head` is permanently stuck at the previous commit `86abed04a400bd2c58c0fa17e2568d3b7212bc8f`, whereas both `refs/heads/build/mobile-docs-20261216` and `github.event.pull_request.head.sha` are at `fdd59dc7bb920f6acbec6e8d4f0c6ad5421dec62`. Because Step 3 only fetched `refs/pull/782/head` and never fell back to fetching `$EXPECTED_HEAD` directly, even rerunning the job 8 days later (attempt 2) still failed with exit code 2.
- **Local verification of #782:** Against its merge-base `2b11b1d15e592c487553335be970c8b85870cf7a`, #782 modifies only `docs/RUN_IT_OPERATIONS.md`, `tests/test_console_*.py`, and `web/console/*` (zero protected paths) and passes `python -m tools.agent_change_governance` with `PASS_NO_PROTECTED_DIFF`.
- **Fix (no weakening):** Updated Step 3 in `.github/workflows/agent-high-risk-governance.yml` so that when `refs/pull/${PR_NUM}/head` does not match `EXPECTED_HEAD`, it falls back to `git -c protocol.file.allow=never fetch --no-tags origin "${EXPECTED_HEAD}"` (never checking out untrusted PR head) and still strictly enforces `actual == EXPECTED_HEAD` (exit 2 on mismatch).
- **Note on base-drift diffs:** `inspect_pr()` intentionally preserves its 2-dot diff contract (`base_commit..head_commit`) to match existing adversarial unit tests; PRs behind `main` should rebase before merge so `base.sha` equals their merge-base.

## 2. Open PR Limit Enforcement (<= 40)

- Added `MAX_OPEN_PRS = 40` and fail-closed `validate_open_pr_limit()` to `tools/agent_change_governance.py` (offline, deterministic, zero network).
- Wired `--check-open-pr-limit` into `.github/workflows/agent-high-risk-governance.yml` (`pull-requests: read`, `contents: read` — strictly read-only) so any PR run while open PRs exceed 40 fails closed with `OPEN_PR_LIMIT_EXCEEDED`.

## 3. Exact-Head Review Verification Protocol (No Duplication of PR #785)

PR **#785** (`build/sentinel-governance-20261216`) already implements the offline public governance check `tools/governance_sentinel.py` with stable fail-closed codes:
- `MERGED_WITHOUT_EXACT_HEAD_REVIEW` — requires an independent reviewer's approval on the exact `pr.head.sha` (`review.commit_id == pr.head.sha`, reviewer != author).
- `MERGED_DURING_PAUSE` — blocks any merge while `MERGE_PAUSE_ON = True` (`merged_at >= 2026-12-16T05:24:00Z`).
- `SKIP_COUNTED_AS_PASS` — refuses to treat skipped required check runs as passing.

To avoid duplicate implementations, we do **not** create a second sentinel module; Step 2 pairs `agent_change_governance.py` (pre-merge manifest + open-PR cap) with #785's `governance_sentinel.py` (exact-head review, pause, and skipped-check verification).

## 4. Duplicate / Overlapping Implementation Inventory & Dedupe Plan

| Overlapping Path(s) | Open PRs | Dedupe Plan |
|---|---|---|
| `models/cbb/cbb_run_it.py` | #617, #640, #780, #831 | Step 3 (CBB): review #831 first (replay exit code + slate determinism + #333 guard + capture bridge), then rebase #617 (probability lineage) and #640 (shared settlement) sequentially; #780 consumes canonical entry only. |
| `research/nfl_experimental_card/render.py` + `test_render.py` | #770, #772, #817 | Step 4 (NFL): consolidate stacked pair #770 -> #772 into one PR, then rebase #817 (12-point hold policy) on top. |
| `models/nfl/runit_grade.py` + `test_runit_grade.py` | #760, #825 | Step 4 (NFL): #760 adds 1H adapter, #825 fixes ET gameday matching in `_within_days`; merge sequentially or combine after #760 review. |
| `tools/run_it_bridge.py` + `test_run_it_bridge.py` | #761, #780 | Step 8 (Run It): rebase #780 onto `main` first (currently CONFLICTING), then rebase #761 inactive-fixture hook onto #780. |
| `research/nfl_drive_sim/opportunity_trace.py` | #767, #771 | Step 4 (NFL): #771 is stacked on #767 and has failing `full-suite (research)`; fix #771 tests or consolidate into #767 after #767 review. |
| `tools/cbb_private_source_run.py` | #780, #787 | Step 3 (CBB): #787 (READY) is a surgical season-input fix; review #787 first, then rebase #780. |
| `docs/RUN_IT_AGENT.md` / `docs/RUN_IT_BRIDGE.md` | #763, #789 / #780, #817 | Doc-only overlaps; reconcile on rebase before merge. |
| `research/nfl_drive_sim/drive_sim.py` (frozen) | ~~#774~~ vs #816 | **Completed in Step 1:** #774 closed as superseded by #816 (separate experimental version leaving frozen D2 untouched). |
