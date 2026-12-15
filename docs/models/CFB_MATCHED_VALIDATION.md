# CFB matched evaluation (research)

`models.cfb.cfb_matched_validation.evaluate` evaluates a SHA-256-pinned
operator-normalized archive. It does not authenticate a capture or final,
fetch new data, derive a historical forecast from today's CFBD response,
or publish a card. Pass the original normalized bytes and expected digest.
Keep the archive, source evidence and per-game results private.

Schema 1 declares `holdout_utc` and a `games` list. Each event has a unique
`game_id` (nonempty, with no surrounding whitespace) and UTC `kickoff_utc`.
The caller must reconcile distinct provider IDs for the same fixture before
building the archive; this schema cannot independently detect those aliases. Finals have integer home/away scores and
`observed_utc` after kickoff. Holdout events also provide `freeze_utc`,
a `forecast` with frozen home/away means, model hash and observation, and
a `board` with completeness flag, expected pair count, and rows copied
from the whole pregame comparison board, not a report of selected plays.
Build that input from verified provider IDs, paired exact DK offers,
retained pregame receipts and matched independent finals. The digest and
timestamp checks here do not establish upstream authenticity, dated
features, upstream completeness or provider independence.

Rows identify the exact normalized market, line, DraftKings label,
capture observation, and both American prices, main/complement. The main
side is home for spread/moneyline and over for game/team totals. Signed
spread lines are from the home perspective. Full-game alternates with
distinct lines remain separate. Unsupported, ambiguous, post-freeze,
malformed and one-sided pairs stay in the denominator. A missing board
is logged as a missing event board, not as zero available quotes.
There is no dependency on whether the original row was selected.

The first-three score comparison uses the same events: frozen score
means, shared draw means, and a prior empirical final-score distribution.
Only development finals observed strictly before both the holdout boundary
and the target freeze can train that baseline. No outcomes from the
holdout are training data. Exact paired DK no-vig percentages are
conditional on no push and are not projected team scores. Pushes are
retained for model push Brier (no invented DK push probability); conditional
decision Brier, log loss and calibration use the same non-push pairs
for all four approaches. Report markets separately from score errors.
These are descriptive diagnostics with no independent significance test,
no payout/edge claim and no release threshold. Predefine clustered
inference and audit real hashes before drawing a promotion conclusion.

The original metrics describe an average quote pair, so a game with many
alternate lines counts more. For an average-game comparison, use each
model's `game_balanced` metrics: average eligible losses within a game
first, then weight each contributing game equally. Decision losses use the
shared conditional cohort; push loss uses only forecasts with a push
probability. Decision and push game counts are reported separately. This
does not imply game independence or supply a significance test.

`family_coverage` reconciles the overall attempted, scored and held counts
across every supported family, including those with no scored pairs.
Unsupported or unreadable market labels and declared slots with no row
are counted under `unattributed`; they are never assigned to a supported
family. Zero attempts means no attributable supplied rows, not proof that
DraftKings did not offer that market.

For an as-of replay, pass `as_of_utc` at or after the holdout boundary.
Holdout final observations at that timestamp are eligible; later finals
are held and remain in coverage. Training still requires observations
strictly before both the holdout boundary and the target freeze. Omitting
`as_of_utc` means archive-wide retrospective evaluation, not an as-of replay.
