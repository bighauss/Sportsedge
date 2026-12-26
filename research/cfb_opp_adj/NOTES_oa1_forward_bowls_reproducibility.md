# OA-1 forward bowls: reproducibility and chronology notes (post-freeze, documentation only)

Written 2026-12-26 after the 17:00Z freeze, in answer to the static review on #687. The prereg and
`FROZEN_oa1_forward_bowls_20261226.json` (sha256 `1f7d7170418463ed…`) are **not** edited. Nothing here changes
the protocol, the constants or the scoring.

## Input hash keys are machine paths
- `inputs_sha256` is keyed by the paths the run was given, for example `/tmp/…/scratchpad/bench/games_2024.json`.
- A rerun from another directory writes different keys, so its output bytes differ even with identical inputs.
- To reproduce, compare by logical role, never by the key text:
  - games_2024, games_2025 and games_2026 are the saved CFBD regular-season files;
  - the postseason file is the saved CFBD postseason pull of 2026-12-26T00:38:00Z.
- Compare the projection payload separately.
- A future verifier should do the same, and must not rewrite the frozen file.

## Training chronology
- A game is in the training set if three things hold:
  - CFBD's `completed` flag is true;
  - both scores are present;
  - its `startDate` day is before the freeze day.
- The latest training start is 2026-12-25T00:00:00Z. There are 2,775 games.
- No independent completion timestamp is checked. The evidence that these results were known before the freeze is the save time of the saved files: the regular-season files from the Dec 19 bench (local file times 2026-12-19 13:22–13:55Z, not a provider timestamp), and the postseason pull at 00:38Z on Dec 26.
- This research model is not a card input.

## Exclusions
- Owner exclusions (Illinois schools) stay in this research comparison, as the prereg says. They are flagged `owner_excluded`.
- Attrition is reported at scoring time:
  - games listed;
  - games with a pre-kickoff frozen-model card;
  - games scored;
  - the owner-excluded count.
