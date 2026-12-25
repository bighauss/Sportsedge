# NFL shared simulation audit · 2026-12-25

Offline research overlay for [PR 835](https://github.com/bighauss/Sportsedge/pull/835). PAPER / 0u. This checks consistency under synthetic inputs. No live feed, real settlement evidence, betting authorization, promotion, CI or merge.

## Changes and verification

The previous residual correction is included. Named and unassigned pass attempts, completions, passing touchdowns, receptions, gross yards and offensive touchdowns must add up on every draw. Duplicate player identities across teams are rejected.

Three new negative tests failed before repair. The ledger allowed negative defensive TD counts, accepted excess receiver count rows and let a caller price unassigned residuals. It now rejects these and ambiguous allocation modes. Quarterback, reception and scoring draws use separate seeds per game, team and purpose. Switching the home team from weighted allocations to fixed receiver counts leaves the other team's outputs unchanged.

A new synthetic stress test used 2,048 paired draws with the actual D2 sampler, seed 913, mixed drive outcomes, defensive scores and overtime. Every traced D2 game equaled its unmodified counterpart. All tested budgets and period points reconciled across both teams. The existing D2 convention already includes overtime in fourth quarter and second half. The test also compared a joint probability to the observed frequency of both conditions on the same draw.

The frozen drive engine and parameters matched the two hashes in test_eoh_challenger.py. The following command passed 48 tests from the assembled repository root in Bash.

```bash
python -m unittest research/nfl_usage_props/test_{joint_audit,shared*,qb*}.py research/nfl_drive_sim/test_{gross*,settlement*}.py
```

All eight test functions in research/nfl_drive_sim/test_edge_audit.py also passed when called directly with fresh temporary directories for fixtures. This environment lacked pytest. Full repository coverage was outside this check.

## Remaining limits

The older shared_fixture_prices reception proxy independently samples catches per target. It should stay separate from shared_joint_ledger for joint outcomes. The latter conserves team completions but uses exchangeable catches for receiving touchdowns and a yardage proxy. It does not establish official rushing TD attribution, first scorer order, kickoff roster authenticity, realistic tail behavior, game-script calibration, settlement of parlay pushes or player-level accuracy. No historical edge is inferred.
