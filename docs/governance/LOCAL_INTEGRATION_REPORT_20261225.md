# Local integration report — 2026-12-25

PAPER / 0u. Not pushed. Not a release. No Actions run. No odds pulled. No billing change.

Base: `4145643c` (`origin/main` at the time of this tree).
Branch: `local/integration-20261225`.

## What was integrated

These open PR heads were merged locally, in this order. Main was an ancestor of each. Two paths overlapped.

| PR | Head | Result |
|---|---|---|
| #834 | `c35cd8e` | fast-forward |
| #835 | `b85740e` | merged; README conflict resolved by keeping the 0.12 gap hold and the #835 audit note |
| #836 | `f0305be` | merged clean |
| #831 | `477e7c5` | merged clean |
| #838 | `e202a55` | merged clean |
| #824 | `16fcdf4` | merged clean |
| #837 | `6c3ad72` | merged clean (`cfb_run_it.py` auto-merged with #834) |
| #826 | `1a05b37` | merged clean |
| #832 | `b7e2a24` | merged clean |
| #833 | `39a9312` | merged clean |

Not in this tree: the other 21 open PRs (#830, #822, #818, #792, #789, #788, #787, #786, #785, #784, #783, #782, #781, #780, #779, #768, #765, #735, #669, #640, #617). Open PR count on GitHub at inventory time: 31.

Also on the tree, from the earlier fail-closed repair:

- Half lines use half bounds (total 35–140, team total 10–85, spread within 40). Full-game bounds unchanged.
- U1 refuses a pass market when the share model’s projected attempts are under 15. A projection that does not carry `att` is unchanged. Receiving and rushing are unchanged.

## Tests actually run

| Suite | Result |
|---|---|
| `tools.test_run_it_bridge`, `tools.test_nfl_muse_to_bridge`, `models.cbb.test_cbb_c2h`, `models.cfb.test_cfb_weather_settlement_hostile` | 179 passed |
| usage props, bowl logger, advanced-feed coverage, injury snapshot, CBB props | 56 passed |
| drive sim, PGA wrapper, PGA forward eval, MLB odds guard | 75 passed |
| Earlier same-day bridge + C2H + grade + governance + reciprocal + neutral + card-caps + inactive fixture | included in the 262-test run before the mock-projection fix; re-run of the broken file passed in the 179 |

Not run: the full repository suite, GitHub Actions, any walk-forward against DraftKings, any new historical replay. The freeze-provenance script could not read baseline commit `29c85365` in this shallow clone. Working-tree blob pins did match: CBB `8bbe83b7`, MLB `30c6cb33`, NBA `b353de86`, CFB sha256 `1f24cf1a…35be`.

## Statuses

- **COMPLETE — VERIFIED:** the local merge of the 10 PR heads above, the two fail-closed guards, and the test counts in this note. Nothing else.
- **IMPLEMENTED — AWAITING VALIDATION:** NFL unified sim (#835), NFL warehouse/injury feed (#836), NFL card/grading policy (#834), CBB repairs (#831, #838), CFB weather/settlement/bowl logger (#824, #837), MLB odds guard (#826), PGA hold wrapper (#832), governance retry (#833). Software tests passing is not a market pass.
- **BLOCKED — MISSING DATA:** official consumption of EPA/CPOE/PROE/pressure/OL-front, CBB pace and home-court completion, CFB roster/opt-out strength, MLB Statcast plate-appearance sim, any DraftKings-priced card or bowl log. No pull was made.
- **FAILED — REQUIRES REPAIR:** not re-scored tonight. The already recorded recency-prop result remains a fail. Do not treat this tree as overturning it.
- **HOLD — NOT APPROVED:** merging to `main`, calling any engine official, PGA production, NBA, NHL, CLV, staking. Release is not eligible. CI was not run, on purpose.

0 markets validated. 0 units. Frozen engines not edited.

## Resume — remaining 21 pull requests

All 31 open PR heads are now in this local branch. The second wave merged clean except #780, which conflicted in two files. Resolution:

- CBB coverage keeps the admitted-board count and `coverage_inventory`, and also records `input_board_rows`.
- CFB grading keeps an invalid score as `SCORE_INVALID`, a real tie as `TIED_FINAL_IMPOSSIBLE` (not a push), and invalid odds as `held:INVALID_ODDS` with no grade row. A valid row still grades once a second source agrees.

Repairs after the merge, each with a test:

- Half bounds apply to period `1H` as well as `H1` and `H2`. The bridge rewrites `H1` to `1H` before the check, so a 68.5 half total was still refused.
- Ratings receipts stamped with `Z` now parse on Python 3.10. That clock rejection was already red on main and was withholding the synthetic CBB card.
- The replay guard no longer binds `open` as a method, which had made `Path.read_bytes` crash.
- The CBB report test now treats `card_ev`, `model_prob`, `push`, and `market_novig` as main's fields. The only added diagnostics remain the market-blind pair.
- The NFL replay pin moved from `4c8471f3…` to `b00c24fa…` because the integrated tree's receipt is not the #784 branch receipt. It is still 0 units and the card is empty. Both isolated processes matched.

Tests after these repairs: 105 passed (`test_cbb_run_it`, replay, CFB grade, CFB hostile settlement and weather, ratings capture, CBB reconcile). Frozen blobs unchanged. Still not pushed. Still 0 markets validated.

