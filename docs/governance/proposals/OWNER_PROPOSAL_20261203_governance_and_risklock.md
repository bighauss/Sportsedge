# Owner proposal, 2026-12-03 (SportsEdge-Grok): two red checks, root causes, and fixes that keep every safeguard

Nothing in this file has been carried out. Both decisions belong to the owner (Isaac). PAPER / 0u / NON_COUNTED.

## 1. `agent-high-risk-governance.yml` shows startup_failure
- **Root cause.** On Dec 2 2026, GitHub began blocking `pull_request_target` on public repositories by default. The run annotation says: "GitHub restricts `pull_request_target` on public repositories by default. To allow the event trigger, configure an Actions policy" (https://gh.io/securely-using-pull_request_target#default-policy-for-pull_request_target). Because of that block, the whole workflow file fails to start, so the `pull_request` and `push` jobs inside it do not run either.
- **Timeline.** The last successful run was 2026-12-01 22:43 CT. The first startup_failure was 2026-12-02 21:37 CT. The repo's own code did not change; the platform policy did.
- **Why not switch to `pull_request`.** The `trusted-high-risk-manifest` job checks out the **base** SHA. It fetches the PR head only as objects and runs the base copy of `tools/agent_change_governance.py`, with `contents: read` and no secrets. Under `pull_request`, a PR could rewrite both the workflow and the validator it is checked by. That would weaken the safeguard.
- **Proposed fix (owner, repo settings only, no code).**
  1. Go to Settings → Actions → General.
  2. Use the policy GitHub's notice describes to allow `pull_request_target` for **bighauss/Sportsedge**.
  3. Keep the existing hardening: base checkout, no PR-head execution, read-only token.
  After that, re-run the latest governance run on any open PR to confirm.
- **Optional, if the owner prefers not to allow the event.** Split the workflow so the `pull_request` and `push` jobs live in their own file and keep running, and the trusted job stays in a separate `pull_request_target` file. That way one blocked event cannot stop the others. This edits `.github/workflows/`, so it needs its own draft PR and manifest. It was not done here.

## 2. Risk Lock fails on main: `FreezeViolation: CODE_CHANGED_SINCE_FREEZE:models/cbb/sportsedge_cbb_model.py`
- **Root cause.**
  - #630 (commit `dfb7fb6873d9dfde26a6f56e69487ef4c0dc0867`, 2026-12-01 17:34 CT) changed the frozen CBB model. The blob went from `8bbe83b7a17d184b3521094b40e00be66ba0f852` (the approved round-1 candidate, PR 292) to `40a05593e621965b2ac3b2cbcecbf771933d35a5`. The diff was +11/−8: `stars()` now returns None (legacy EV stars are suppressed), and confidence_label/status columns were added.
  - No versioned transition was recorded for this change.
  - `risk-lock-research.yml` has `pull_request.paths` that did not include `models/**`. So #630's PR never ran the pin check, and the failure showed up only on the push to main (e.g. run 47040208303).
- **Hardening done here (draft PR, does not weaken anything).** Every frozen model file listed in `frozen_baselines_20261115.json` is added to the workflow's `pull_request.paths`. A regression test, `research/freezes/test_risk_lock_pr_triggers.py`, was written failing first. Note that once this lands, any PR that touches the CBB model stays red until the owner picks (a) or (b) below. That is intended.
- **Decision needed: pick one.** I did not edit any frozen or freeze file.
  - **(a) Round-3 versioned research candidate.** This follows the same pattern as round 2. It needs:
    - A new `research/freezes/code_identity_transitions_20261203.json` with:
      `{"schema":"sportsedge-code-identity-transitions-v1","prior_transition":"code_identity_transitions_20261128.json","owner_decision":"VERSIONED_RESEARCH_CANDIDATES_ONLY","owner_decision_record":"<Isaac, date, #57 link>","frozen_engine_v5_unchanged":true,"official_counted":0,"approved_stake_u":0,"candidates":[{"sport":"CBB","path":"models/cbb/sportsedge_cbb_model.py","original_git_blob_sha1":"8bbe83b7a17d184b3521094b40e00be66ba0f852","approved_candidate_git_blob_sha1":"40a05593e621965b2ac3b2cbcecbf771933d35a5","first_introducing_commit":"dfb7fb6873d9dfde26a6f56e69487ef4c0dc0867","change_pr":630}]}`
    - A `TRANSITIONS_3` tuple in `verify_versioned_transition.py`, chained on the round-1 CBB candidate: `('CBB','models/cbb/sportsedge_cbb_model.py','8bbe83b7a17d184b3521094b40e00be66ba0f852','40a05593e621965b2ac3b2cbcecbf771933d35a5','dfb7fb6873d9dfde26a6f56e69487ef4c0dc0867',630)`. It must be checked the same way as round 2: the parent blob equals the old blob, the commit introduces the new blob, and the JSON matches the tuple.
    - Adversarial tests for the round-3 entry.
    - Rationale: the change only removes a display signal (stars) and adds labels; it does not change probabilities or prices. This should be confirmed against the diff before approval.
  - **(b) Revert and wrap.** Restore blob `8bbe83b` in the frozen file. Then move star suppression and the confidence labels into a non-frozen wrapper, such as card output code outside the frozen module. This keeps the original freeze identity, but it reverts a safety-motivated #630 behaviour until the wrapper lands.
- **Recommendation.** (a) if the owner accepts the #630 behaviour as a research candidate. Otherwise (b). Either way, someone (any agent) can prepare it as a draft PR after the owner names the option.

## Owner decision, 2026-12-03 (relayed): Option B, implemented on this branch (#659)
- `models/cbb/sportsedge_cbb_model.py` is restored byte-for-byte to the verified frozen fingerprint, git blob `8bbe83b7a17d184b3521094b40e00be66ba0f852` (round-1 candidate, PR 292). The freeze was **not** redefined. `verify_versioned_transition.py` passes locally on a full clone.
- The presentation policy now lives in `models/cbb/cbb_card_display.py`. It uses the documented thresholds from `docs/models/CBB_README.md`: blended EV ≥8% = 5★, ≥5% = 4★, ≥3% = 3★, ≥1.5% = 2★, otherwise 1★; 🔥 on 4–5★. That follows the owner ruling in #57 7368158238: every play gets stars, the best get flames, it is display only, ranking stays by EV, and there are no per-play validation or status labels. The card header keeps PAPER / 0u. `show_rating=False` brings back the UNRATED view.
- **Proof that predictions, probabilities and EV are unchanged:**
  - `models/cbb/test_cbb_option_b_display.py` (6 tests). The restored engine and the wrapper reproduce goldens generated from the #630 engine (blob 40a0559): every projection, probability, price and EV as an exact float repr, the dropped list, and every numeric column of `cbb_card.csv`. Ranking is unchanged. Stars and flames follow the thresholds.
  - `research/cbb_option_b/prove_bit_identity.py` runs 300 random slates (seed 20261203, 561 priced rows). All numbers, orderings, stacks and drops are identical to #630, and so are the csv numeric columns. Output is in `proof_result_300.json`.
- The production CBB card (`models/cbb/cbb_run_it.py`) never imported the frozen `stars()`/`run_card`, so it is unaffected.

## Governance: verification and audit, 2026-12-03 ~06:00 CT (owner decision: keep `pull_request_target`)
- **The restriction is real.** The live run page for run 47029056473 shows the annotation "GitHub restricts `pull_request_target` on public repositories by default. To allow the event trigger, configure an Actions policy." The GitHub docs (docs.github.com/en/actions/reference/security/securely-using-pull_request_target, "Default policy for pull_request_target") say: "On December 2, 2026, GitHub will enforce the default policy for affected repositories". They also say that a workflow which must keep the event should "create or update an applicable Actions event policy that explicitly allows `pull_request_target`".
- **Run data for this workflow (last 100 runs):**
  - pull_request_target: 6 success and 3 failure up to 2026-12-01 22:43 CT, then **45 startup_failure** from 2026-12-02 21:37 CT. The latest at the time of this audit was 2026-12-03 05:46 CT, so the policy is not configured yet.
  - pull_request: **46 success**.
  - **Correction to section 1 above:** only the `pull_request_target` runs fail to start. The `pull_request` contract-tests job keeps running and passing.
- **Audit of `agent-high-risk-governance.yml`.** Result: no untrusted code is executed with privileged credentials.
  - The workflow-level `permissions: contents: read` gives a read-only GITHUB_TOKEN, and no `secrets.*` are referenced.
  - The trusted job checks out `github.event.pull_request.base.sha` (the base, never the PR head) with `persist-credentials: false`, so the token is not left in `.git/config`.
  - The PR head is fetched as git objects only (`git fetch origin refs/pull/N/head`). The job checks that `FETCH_HEAD` equals `pull_request.head.sha` and fails if the head moved. The PR head is never checked out or built, and never put on `PYTHONPATH`.
  - The validator and the golden fixture both come from the base working tree (`python -m tools.agent_change_governance`, `--golden` from the base path).
    - `inspect_pr` reads PR content only through `git diff --name-only` and `git show <head>:docs/governance/changes/pr-N.json`, which is then validated as JSON.
    - It has no `exec`/`eval`/import of PR files, and it runs no subprocess other than read-only `git -C`.
  - Event values (PR number, base and head SHAs) reach the shell through `env:`, never by inline `${{ }}` interpolation into scripts. PR title and body are never used, so there is no script-injection path.
  - Because the job never checks out PR-head refs, the docs' `actions/checkout` fork-ref protection is not relevant to it, and `allow-unsafe-pr-checkout` is not needed and must not be added.
  - Optional hardening, not required and not done here: pin `actions/checkout` to a full commit SHA.
- **What the owner needs to do.** In Settings → Actions (or the REST Actions-policies endpoints), create an event policy that **allows `pull_request_target` for bighauss/Sportsedge**. After that, re-run the latest `pull_request_target` run on each open PR. No workflow change is needed.
