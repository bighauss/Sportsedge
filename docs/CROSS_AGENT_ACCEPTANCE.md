# Cross-agent acceptance test (owner spec, 2026-12-17). PAPER / 0u

**Goal:** two independently authenticated agents get the same DraftKings screenshots and the command "Run it CBB". Both return the same canonical card and the same execution receipt. The real test uses the owner's private screenshots. The synthetic tests listed below check only the comparison mechanics and do not stand in for it.

## What each run produces
Every receipt from `sportsedge/runit/dispatch.py` carries an `acceptance` block (`sportsedge/runit/acceptance.py`). It holds one sha256 per section of the owner's list:

extracted markets, canonical capture, event/team mapping, data snapshots, model/policy versions, simulation config, projected scores, projected spreads/totals, market probabilities, fair odds, expected value, rankings, approved units, held/excluded markets, final card hash, receipt ID.

The block holds hashes only, never a line, price or probability, so it can be posted publicly. A section a sport's engine does not produce reads `NOT_PRODUCED` and fails acceptance. CBB has card extractors today; NFL, CFB, MLB and PGA get theirs when each card shape is pinned.

Compare two runs:
```
python3 -m sportsedge.runit.acceptance AGENT_A_receipt.json AGENT_B_receipt.json
```
The exit code is 0 only when every section is EQUAL.

## Procedure
1. Both agents check out the same #780 commit and confirm `code_sha256` and `commit_sha` match.
2. Each agent transcribes the screenshots independently into `inputs.board_lane`, attaches the screenshot (`screenshot_b64` and `screenshot_sha256`) and submits "Run it CBB" through `dispatch`.
3. Each agent posts only its `acceptance` block and hold reasons to #687.
4. Anyone runs the comparison above. Prices stay in each agent's private store.

## Owner's edge cases and where each is enforced

| case | expected | enforced by |
|---|---|---|
| second identical request | returns the stored receipt, `duplicate: true`, no new card | `test_second_agent_reuses_the_first_receipt`, `test_every_receipt_carries_the_acceptance_block_and_a_repeat_returns_it` |
| simultaneous submissions | one executes, one waits on the lock or reads the stored receipt | `_lock`, `_claim_pending` in `dispatch.py` |
| different screenshot ordering / transcription layout | same board sha256 | converter canonicalization; `test_dispatch_cbb_board_lane.py` |
| different transcription results | `CBB_TRANSCRIPTIONS_DISAGREE` with `board_lane_check`, or DIFFERENT sections | `test_second_transcription_that_disagrees_holds_without_pricing` |
| changed odds | DIFFERENT on markets, probabilities, EV and card hash | `test_changed_odds_fail_on_markets_probability_inputs_and_value` |
| ambiguous team orientation | rows held `HELD_ORIENTATION_UNVERIFIED`, never priced | `test_unverifiable_orientation_rides_in_as_held_rows` |
| missing markets | named in held/excluded; family reads `NO_DATA`/`NO_PRICE`/`NO_MODEL` | `missing_families`, market registry |
| unauthorized model override | `ENGINE_NOT_CANONICAL`, no reroute | `test_each_sport_has_one_canonical_engine_and_no_silent_fallback` |
| invalid credentials | `UNAUTHORIZED_AGENT` or a token failure, nothing executes | `test_unauthorized_agent_does_not_execute`, `test_shared_agent_token_is_refused` |
| service unavailable | `ANCHOR_UNAVAILABLE`, nothing executes | `_service_layout` |

## Open before the real test can run
- **No shared service host exists.** `dispatch` runs only where an operator has created the private registry and anchor and set the receipt key and agent tokens. It never creates them. A second agent on another machine has its own store, so it cannot read the first agent's stored receipt. Two separate stores can still prove identical results section by section, but not shared retrieval.
- **Authorized dispatch agents today:** `grok-build`, `muse`, `chatgpt`, `grok-bot`, `rocky`, `claude` (owner, Dec 17: Claude runs one side of this test). Dot is audit-only; adding it to `AUTHORIZED` needs the owner's word and its own execution token, separate from its audit token.
- **Receipt ID across agents** matches only when both submit byte-identical inputs. Equivalent but differently formatted transcriptions give the same board and card hashes but a different `request_key`.

## Running one side (any agent)
1. Check out the #780 commit named in #687, clean (the dispatcher refuses a dirty pinned tree).
2. Operator setup on that machine: `~/.local/share/sportsedge/runit/{registry,anchor}` created 0700,
   `SPORTSEDGE_RECEIPT_KEY`, the agent's token in `SPORTSEDGE_AGENT_TOKENS` (operator) and
   `SPORTSEDGE_AGENT_TOKEN` (the agent's own shell).
3. Data: the same decrypted bundle from one owner run of `cbb-private-source.yml`, captured
   within 3 hours before the board time and on the same Central date.
4. Board time: read off the DraftKings screenshot clock. Both agents pass the same value.
5. Run `python3 -m sportsedge.runit.submit_cbb --agent <id> --bundle <bundle> --season <yr>
   --board-utc <time> --lane <lane.json> --screenshot <png> ... --out <private dir>`.
   Screenshots are hashed into an order-independent odds snapshot and never leave the machine.
6. Post only the printed summary (acceptance sections, hold reasons, commit) to #687.
7. Anyone compares: `python3 -m sportsedge.runit.acceptance A.json B.json [C.json ...]`; with more
   than two agents every run is compared with the first.
