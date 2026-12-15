# Control Center — private native artifact intake

This is an inactive local integration slice on the Control Center core branch.
It does not start a model or provider, issue a public bridge comment, write a
ledger, grade a game, certify a card or publish anything. It accepts a
**PAPER / 0u, source-unverified** receipt only.

## Existing paths inspected

| Sport | Existing intake/card | Existing grading route | Status here |
| --- | --- | --- | --- |
| NFL | `models/nfl/runit_nfl.py`: manifest, complete ledger JSONL, separate experimental card | `models/nfl/runit_grade.py` produces a grading plan; existing `sportsedge.validation.espn_paper_grade_bridge` executes independent-source grading | private native artifacts checked; grade not run |
| CBB | `models/cbb/cbb_run_it.py`: card JSON, receipts, markdown | `models/cbb/cbbd_paper_ledger.py` (original CBBD + ESPN evidence) | private native artifacts checked; grade not run |
| CFB | `models/cfb/cfb_run_it.py`: combined card/projections JSON and rechecked markdown | `models/cfb/cfb_run_it_grade.py` (existing frozen paper ledger) | private native artifacts checked; grade not run |
| MLB | `models/mlb/shared_inning_run.py` (research only) | `sportsedge/validation/mlb_statsapi_grader.py` (StatsAPI and ESPN identity/settlement) | NO_CANONICAL_CARD; no fabricated artifact |
| PGA | `models/pga/tournament_sim.py` (unvalidated simulation) | `models/pga/forward_eval.py` (research evaluator, not official settlement) | NO_CANONICAL_CARD; no fabricated artifact |

Neither the public issue #583 bridge nor any hosted private data runner is
invoked here. Its price-bearing issue-comment example conflicts with the
stricter private-only rules. Use existing authorized private execution.
The current NFL artifact contract does not absorb experimental D2/U1/DFS;
CBB sidecars and CFB challenger research remain separate.

## Worker handoff, no external side effects

Use an existing owner-only private root, outside GitHub and the checkout.
Each claim has an isolated directory `ROOT/<run_id>/<generation>/`, with
`inputs/` and `outputs/`; dirs 0700, files 0600. The worker retains exact
native source bytes (flattened uniquely into direct filenames), exact model
source bytes, and native output files; never rewrite originals. Never pass
private input or output bytes through this interface's logs.

Before submitting `RunSpec`, SHA-256 hash the exact bytes of its private
`inputs/manifest.json`. Example schema (illustrative values, not evidence):

```json
{"schema":1,"model":{"file":"model.raw","sha256":"<model SHA256>"},"files":[{"source":"board","file":"board.raw","sha256":"<board SHA256>"},{"source":"history","file":"history.raw","sha256":"<history SHA256>"}]}
```

Use native runner source names: NFL `board` and `history` (R2), all additional
native input manifest entries; CBB `dk_board`, `cbbd_ratings_adjusted`,
`cbbd_games`, `cbbd_games_teams`, `espn_scoreboard`, all supplemental receipts;
CFB `operator_lines` plus the complete CFBD endpoint receipt set (advanced
may use the documented full conference split), any weather/injury receipts.
The snapshot pin is the exact original board digest and model pin the exact
native model source digest. Verify cutoffs/receipt clocks and pin the actual
runner checkout separately; the native outputs do not attest the Git SHA.
If a runner adds a source first observed after its declared cutoff (e.g.
CFB weather), intake refuses it; do not backdate observations or repair
historical output. Resolve the native source clock contract prospectively.
A missing native receipt is not a zero-market finding.

`verify_attempt(spec, attempt)` checks retained input/model bytes and the
native manifest/receipt census and paper/card structure. It returns only
metadata. `accept_attempt(registry, claim, root)` creates a private
`verified.json` receipt and completes the existing fence with its digest.
`read_accepted_receipt(registry, run_id, root)` rechecks all accepted bytes
against that digest, refuses drift, and returns metadata only. The registry's
DONE means accepted byte-consistency receipt, NOT source authentication,
official bet eligibility, or grade completion. Do not send card content
based on that status. These checks assume a trusted single-user private
filesystem; a separate process can still alter files, so never rely on a
previous inspection as enduring authorization.

Native card Markdown is hashed, not re-rendered and compared; full offered
slate denominator and provider-original authentication require the existing
runner evidence audit. Actual checkout attestation, immutable artifact
promotion, native worker invocation and native grader orchestration remain
unbound. The grade route inventory does not launch them. No API key, network
or cost is introduced; no frozen model file or release gate was edited.

For a final-card delivery the trusted owner adapter must select the explicit
run of record and call `deliver_final_owner_card` with both the accepted
receipt SHA-256 and exact output SHA-256. The adapter must not collect these
pins from an agent request, public note, capture receipt or earlier summary.
A missing or different pin fails before upload or dispatch. This helper
does not mark artifacts final, choose a run, or authorize live delivery.

## Verify

```sh
python -m unittest sportsedge.test_control_center_pipeline -v
python -m unittest discover -s tests -p test_control_center.py -v
```

The integration test sits in sportsedge/ so the existing full-suite hosted
pytest matrix actually collects it; no workflow changes. Synthetic cases cover native NFL/CBB/CFB-shaped receipts, input and model
tampering, nonpaper stake, source mismatch, post-cutoff receipts, symlink
refusal, active-generation acceptance, accepted-artifact drift, and explicit
MLB/PGA holds. Not authenticated production replays or model validation.

One integration regression runs the actual canonical NFL R2 runner on a
deterministic synthetic history and board, then verifies its three native
outputs and the accepted receipt (24 ledger rows). It uses the runner's
existing NumPy dependency; the adapter itself remains standard-library only.
No actual pregame board or official result is part of this test.

## One-shot NFL replay worker

The local worker consumes an explicitly enqueued NFL `RunSpec` and an
owner-only staging directory containing the schema-1 manifest, model, board
and history bytes. The staging directory and run registry must be outside the
runner checkout. This is an offline, operator-authorized replay, not live
capture authorization. It does not add injury data or invoke a grader.

```sh
python -m sportsedge.control_center_worker --root PRIVATE_RUN_ROOT \
  --checkout CLEAN_PINNED_NFL_CHECKOUT --stage PRIVATE_STAGE --run-id RUN_ID
```

The worker claims that exact run, checks the runner checkout and the full input
digests, stages private create-only copies, then starts the fixed R2 command
with a bounded timeout. It never accepts arbitrary commands or emits native
console output. It rechecks the checkout and accepts only the verified receipt
for that still-active claim. A repeated invocation after restart returns
`ALREADY_ACCEPTED`; consult `read_accepted_receipt` to reverify accepted bytes.
No auto-enrollment, source authentication, publication or settlement is
implied. A timed-out process is quarantined; lease expiration after a worker
crash remains subject to the three-claim recovery cap.

## Private NFL experimental-replay grade receipt

`grade_nfl_replay` in `sportsedge.control_center_nfl_grade` accepts a verified
NFL run ID plus already retained, caller-pinned postgame ESPN and nflverse
original bytes. It rechecks the accepted run, copies verified inputs to a
private temporary directory, and uses the existing two-source grader. Only
the existing experimental game-card stream is in scope, never the entire
ledger, an independently registered cohort, or player props. Invalid or
disagreeing evidence is not a settled pick. Each evidence-set identity gets
one create-only metadata receipt; a different evidence snapshot has a new
identity and does not overwrite the original. Nothing is transmitted to a
book or public destination. No live results retrieval or scheduling is wired.

The grade receipt uses the original evidence digests, accepted-run digest,
and grade-plan-builder fingerprint for its identity. Re-presenting identical
source bytes with different observation clocks cannot create a second receipt:
it conflicts with the first receipt if those clocks differ. The first receipt
retains the original clocks. A corrected grade-plan implementation receives a
new versioned identity without overwriting an older receipt. Schedule dates are
interpreted in Eastern Time; an evening pregame cutoff after UTC midnight still
matches that day's game. Pregame timestamps and settlement evidence clocks
continue to be compared as instants.

## CBB offline canonical replay worker

`python -m sportsedge.control_center_cbb_worker --root PRIVATE_RUN_ROOT
--checkout CLEAN_PINNED_CHECKOUT --stage PRIVATE_STAGE --run-id RUN_ID`
takes a pre-enqueued CBB `RunSpec`. The staged manifest pins the frozen
CBBD model, the exact private DK board and six sources: `dk_board`,
`cbbd_ratings_adjusted`, `cbbd_games`, `cbbd_games_teams`,
`espn_scoreboard`, `cbb_context`. No source is fetched in this worker.
`cbb_context` contains `season`, `totals_order_verified`, the original
`ratings_receipt`, and an `observed` map of explicit UTC timestamps for
the five original source inputs. Those timestamps must not be after
freeze; no synthetic observation clock is assigned to any original.

The subprocess calls the canonical builder with `ledger_path=None` and no
model parameter overrides. It writes a private card and source receipts under
one claim generation, then uses the existing fenced verifier. The smoke test
executes the real builder with synthetic fixtures; no new CBBD secret, live
capture, provider authentication, or settlement is implied. Shared command
admission still holds CBB until the authorized source handoff is verified.

### CBB two-source full-game replay settlement

`grade_cbb_replay` re-verifies the accepted CBB card, binds one exact card
game to an operator-reviewed CBBD/ESPN event and team crosswalk, and takes
the retained CBBD games original with its manifest plus the hash-pinned ESPN
final summary. Both source clocks must be post-tip and no later than the
grade clock. Matching checks use the exact ESPN event, home/away IDs and tip;
a similar score in a nearby game cannot substitute for the bound original.
The existing ledger grader computes the full-game outcomes. The adapter
creates one private metadata receipt per source-byte set and does not advance
a live ledger or grade first half, player props, or prospective cohorts.
The current verification uses synthetic originals only; authenticated CBBD
evidence and CBB command admission remain separate release gates.

Unattended CBB grading must call `grade_cbb_replay_pinned`, not the trusted
manual primitive. It reads `cbb-crosswalks/<run-id>.json` (owner-only and
16 KiB maximum) and checks it against a trusted SHA-256 pin. The crosswalk
binds the exact accepted run receipt, CBBD game and both team IDs, ESPN event
and both team IDs, exact tip, and an operator review clock before tip. Wrong
orientation, changed bytes, or review at/after tip fail before grading. The
crosswalk digest persists in the private grade receipt. The pin verifies
bytes, not the operator's identity or provider timestamps.

## CFB offline native worker

`python -m sportsedge.control_center_cfb_worker --root PRIVATE_RUN_ROOT
--checkout CLEAN_PINNED_CHECKOUT --stage PRIVATE_STAGE --run-id RUN_ID`
uses the frozen native CFB runner from an explicitly enqueued CFB RunSpec.
Pin the full regular-season CFBD endpoint inputs (including the unsplit
advanced file), the operator JSON tagged DK, and `cfb_context` containing an
`observed` map of all original source clocks. No clock may follow the replay
cutoff. Nonempty injury adjustments require a pre-cutoff review timestamp.

The worker never fetches weather. A verified dome needs none. For an outdoor
game, the operator may include an `open_meteo` array in the hashed
`cfb_context`. Each entry must contain the exact CFBD `game_id` and `venue_id`,
`kickoff_utc`, original `observed_utc`, the existing native Open-Meteo request
`url` for that venue, `sha256` of the original response bytes, and those
bytes encoded as `original_b64`. The worker checks the fixture, freeze,
UTC units, and all four consecutive kickoff-window hours. It runs the
existing forecast parser only after these checks. Missing, ambiguous,
late or invalid evidence holds the affected game. Derived weather receipts
are checked against their pinned originals when accepting or rereading a run.
Existing dome-only bundles still work.

These pins check byte integrity and consistency, not who captured the response
or whether the declared observation time is authentic. Do not fetch today's
forecast for a historical replay. NWS input, live validation and postseason
opt-outs are not covered. CFB command admission remains gated on an authorized
source replay. All results are private, PAPER / 0u.

### CFB replay settlement

The owner-local `grade_cfb_replay` function takes one accepted run and exact
CFBD game ID, a crosswalk digest, and two existing `Evidence` inputs (original
CFBD final games list and ESPN event summary, with SHA-256 and observation
clocks). The owner-only file `cfb-crosswalks/RUN_ID-CFBD_GAME_ID.json` contains
schema 1, `run_id`, `run_receipt_sha256`, and `reviewed_binding`: CFBD
`cfbd_game_id`, `cfbd_home_id`, `cfbd_away_id`; ESPN `espn_event_id`,
`espn_home_id`, `espn_away_id`; `kickoff_utc` and `reviewed_utc`.
IDs in the crosswalk are strings and the stated review precedes kickoff.

The adapter rehashes the accepted card and retained schedule, verifies exact
provider event/team orientation and kickoff, and requires both sources' final
scores to agree. First-half rows additionally need matching first-half
period scores. It reuses the native row grader. Props remain held. A private
immutable receipt records every selected card row's disposition without
writing a ledger; concurrent retries of the same bytes and mapping reuse one
receipt. Changing only an observation or review timestamp cannot create
another receipt. Genuine revised evidence can create another candidate
receipt; canonical revision selection and source/clock authentication are
still outside this integration. No command or live settlement is enabled.

### MLB research runner coverage

The existing `models.mlb.shared_inning_run` remains a private research
replay, not a canonical card. Its census counts every supplied game-offer
row and both slots in each prop-offer row. Missing, malformed, unmatched
or duplicate fixture IDs leave the corresponding offers in a separate
unmatched census, without simulating or benchmarking them. A duplicate
fixture is not simulated once per duplicate, and its offers are counted
only once in the attempted denominator. Private detail preserves the source
table and one-based input row; `--summary` omits matched and unmatched
offer details. This is coverage accounting, not source authentication, a
market benchmark, a certified model, or MLB command admission.

`sportsedge.control_center_mlb_intake.run_mlb_research` is an owner-local
adapter for an explicit MLB RunSpec. It requires a clean exact checkout,
owner-only staging and output directories outside the repository, and the
existing schema-1 pinned input manifest. The model is
`models/mlb/shared_inning_sim.py`. Pin all nine native CSVs listed by
`load_inputs`, and use the original `odds` CSV digest as the snapshot pin.
The complete input manifest independently binds the prop-offer CSV and the
other source bytes. The `mlb_context` JSON provides an `observed` UTC clock
for each native input; each game row has an explicit `first_pitch_utc`.
Post-cutoff inputs, starts at or before cutoff, malformed CSVs and any
non-DraftKings offer labels are refused before simulation.

The adapter invokes the existing simulator with fixed research controls
and verifies the complete offered-side census before writing one immutable
private report per run ID. The returned summary carries the report digest
and counts, not offers. It does not fetch or authenticate data, prove the
declared clocks, register an accepted card, or enable `Run it MLB`. All
output remains PAPER / 0u. MLB final settlement is a separate integration.
