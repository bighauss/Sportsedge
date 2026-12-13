# NGS verification — Dec 8, 2026 (for the Thursday Dec 10 primetime run)

Owner order under test: "NGS better be wired and working starting Thursday night."
Verified by Rocky-side inspection, Dec 8, 2026 ~20:30 CT. PAPER / 0u throughout.

## STATUS: WIRED-NOT-CONSUMED

The pull and the archive genuinely work and the data is real and current.
But nothing in the standing run path reads the archive: NGS consumption is
challenger-side only, and the operative runner's own source registry still
declares Next Gen Stats NOT_WIRED. Details and evidence below.

## 1. What the two jobs run

Both saved job bodies execute the same script:

    ~/workspace/tmp/venv-ci/bin/python ~/workspace/ngs_challenger_20261206/pull_ngs.py

- `ngs-daily-pull` — daily 04:47 CT (enabled).
- `ngs-sunday-prekick-pull` — Sundays 10:47 CT (enabled).

`pull_ngs.py` downloads the three nflverse Next Gen Stats release parquets
(passing, rushing, receiving) from the nflverse-data GitHub release, verifies
them fail-closed (size floor, readable parquet, required columns, non-empty,
no week regression vs the previous manifest entry), overwrites the local
parquets in `~/workspace/ngs_challenger_20261206/`, and appends one manifest
line per file to `ngs_manifest.jsonl` (UTC fetch time, sha256, bytes, rows,
max season/week). No credentials; the source is free/keyless.

Cron history (from the parent agent's check): the daily job's Dec 7 and
Dec 8 runs both finished succeeded, and the manifest confirms the Dec 8
04:47 CT run landed (fetched 2026-12-08T10:47:50Z).

## 2. The archive on disk

Location: `~/workspace/ngs_challenger_20261206/` — `ngs_passing.parquet`,
`ngs_rushing.parquet`, `ngs_receiving.parquet`, plus `ngs_manifest.jsonl`.

- Pull history in the manifest: Dec 6 18:02Z (initial), Dec 6 22:56Z
  (identical hashes — no upstream change), Dec 7 10:47Z, Dec 8 10:47Z, and
  Dec 8 20:26 CT (02:26Z Dec 9) — a manual refresh run during this
  verification, authorized as the cheap fix; it succeeded and appended
  normally. 15 manifest lines total.
- Latest vintage: Dec 8, 2026 20:26 CT. On-disk sha256 of all three
  parquets MATCHES the latest manifest entry for each file (verified by
  independent recomputation before the refresh, and the refresh appended
  its own entries).
- Coverage: seasons 2016–2026 in all three files. 2026: weeks 0 (season
  aggregate) and 1–13. Row counts (latest): passing 6,358 total / 425 in
  2026; rushing 6,494 / 435; receiving 15,732 / 1,001. Week 13 (2026) rows:
  passing 27, rushing 29, receiving 60.
- Content: genuine NGS advanced stats — passing carries avg_time_to_throw,
  completion_percentage_above_expectation, expected_completion_percentage,
  aggressiveness, air-yards fields; rushing carries
  rush_yards_over_expected_per_att and percent_attempts_gte_eight_defenders;
  receiving carries avg_separation, avg_cushion, avg_yac_above_expectation.
- PIT sealing model (honest limitation): the parquets are overwritten in
  place each pull; point-in-time provability comes from the append-only
  manifest (fetch time + sha256 per pull), not from retained per-vintage
  files. Superseded bytes are not kept — only their hashes survive.

## 3. Week numbering — the "missing Week 14" is a false alarm

The task premise called the Dec 6–7 games "Week 14". In the actual 2026
calendar both ESPN and NGS label them Week 13: ESPN's scoreboard week field
is 12 for Nov 29 and 13 for Dec 6. Thursday Dec 10 (MIN@NE) is the Week 14
opener. The archive is therefore current through the most recent completed
week — there is no Week 14 data anywhere to wait for yet, and a Thursday
game's NGS features (built from weeks < game week) need exactly the
through-Week-13 data that is present and verified.

Upstream is still revising Week 13 rows: file hashes changed slightly on
every pull from Dec 7 onward while max week stayed 13 (passing rows
6,357 → 6,358). That is normal nflverse revision flow, recorded per pull
in the manifest.

## 4. Spot-check evidence (NGS vs ESPN public box scores)

Three independent lines, all EXACT matches on attempts/completions/yards/
TD/INT:

- Kirk Cousins (MIN), Week 13 vs CAR, Dec 6 — NGS: 42 att, 28 comp,
  382 yds, 2 TD, 1 INT, rating 101.49. ESPN summary (event 401873106):
  28/42, 382, 2 TD, 1 INT, RTG 101.5. ✓
- Bryce Young (CAR), same game — NGS: 38 att, 23 comp, 255 yds, 2 TD,
  0 INT. ESPN: 23/38, 255, 2, 0. ✓
- Dak Prescott (DAL), Week 13 at SEA, Dec 7 — NGS: 24 att, 16 comp,
  193 yds, 1 TD, 2 INT. ESPN summary (event 401873108): 16/24, 193, 1, 2. ✓
- Zach Charbonnet (SEA) rushing, Week 13 vs DAL — NGS: 23 att, 111 yds,
  2 TD — matches the independently graded MNF ground truth (23/111/2). ✓
- Cross-check of the week labels: NGS Week 12 Cousins (29/19/186/1/1)
  matches ESPN's Nov 29 ATL@MIN box score exactly, confirming NGS and
  ESPN week numbering agree.

Known upstream gap (fails safe): Sam Darnold has NO Week 13 passing row —
SEA is the only team absent from Week 13 passing — despite going 10/14 for
137 yds vs DAL on ESPN. His weekly rows are also missing weeks 1, 2, 9, 10,
11, and his week-0 aggregate (252 att) exceeds the sum of his weekly rows
(236 att), so the upstream file itself is incomplete for him. The
challenger design treats a missing player as NGS_NOT_QUALIFIED (never
imputed), so the gap cannot silently distort a price; it is an nflverse
data-quality note, not a wiring break.

## 5. Who reads the archive — classification: CHALLENGER INPUT ONLY

Grep of the operative trees for the archive path, the parquet names, and
NGS loaders:

- Standing run path: NO reader. `~/workspace/sportsedge/artifacts/run_it_full.py`
  declares `"next_gen": "NOT_WIRED"` (line 270) and `"next_gen": UNWIRED`
  (line 289) in its own source-status registry. The live tree has no
  `nflverse_ngs.py` loader (that module exists only in the Nov 2 review
  clones under `reviews_20261102/`, which are not the operative tree).
  No file in the live tree references the `ngs_challenger_20261206` path
  except the Dec 6 run directories below.
- Thursday primetime job (`nfl-primetime-weekly`, Thu 18:45 CT): a DK
  lines CAPTURE job only — it prices nothing and reads no NGS.
- Challenger-side readers (all inside `~/workspace/ngs_challenger_20261206/`):
  `fit_ngs.py` / `refit_feature_stage.py` (N2-NGS challenger fit,
  preregistered Dec 6; challenger = N2 projection × f_NGS, judged on fresh
  games under N2's enrollment gate; NOT adopted, changes no card) and
  `card_helper.py` (prints NGS season-to-date lines next to card rows —
  header states DESCRIPTIVE ONLY / NOT IN PROBABILITY; run manually).
- One-off run directories: the Dec 6 SNF pipeline runs
  (`pipeline_run_20261206_nfl_snf/` and `pipeline_run_20261206_nfl_snf_close/`) imported
  `my_chain` from the challenger dir and recomputed NGS qualification from
  the raw parquets to append the N2-NGS challenger (p_n2ngs) to that
  night's scorecard. That was a per-run manual pattern, not a standing
  reader — no cron or runner repeats it automatically.

## 6. Fixes applied during this verification

- Ran `pull_ngs.py` once (Dec 8, 20:26 CT): succeeded, manifest appended,
  archive refreshed to the newest upstream revision of Week 13. That was
  the only staleness present, and it was upstream-revision lag, not a
  broken pull.
- No model or runner change was made, and none was invented: consumption
  wiring is a model decision, documented below instead.

## 7. Thursday-night readiness verdict

DATA SIDE: READY. The daily job fires Thursday Dec 10 at 04:47 CT — after
NGS's nightly post window (~3–5 AM ET) — so Thursday night's freshest
possible NGS vintage lands automatically that morning. The archive already
holds complete, ESPN-verified data through Week 13, which is precisely
the input a Week 14 Thursday game consumes (features use weeks < 14).

CONSUMPTION SIDE: NOT WIRED — and Thursday night will not change that by
itself. If "working" means NGS actually features in the Thursday run,
exactly one of these must be done by a human decision (none is automatic):

1. Run the N2-NGS challenger chain for MIN@NE alongside the frozen chain
   (the Dec 6 SNF pattern: per-run build + scorecard append using
   `my_chain.py` / the harness in `~/workspace/repairs_20261206/harness`),
   so the challenger keeps accruing forward evidence under its
   preregistration; and/or run `card_helper.py` on the Thursday picks CSV
   for descriptive NGS lines on the card (never in probability).
2. Only after the challenger earns it under its own gates would any
   production wiring be proposed — and `run_it_full.py`'s NOT_WIRED label
   should stay until a real consumer exists; flipping the label alone
   would be fabrication.

Optional belt-and-braces (needs a scheduling decision; NOT created here):
a Thursday ~17:00 CT pre-kick NGS pull mirroring the Sunday 10:47 job, to
catch any same-day upstream revisions before the 18:45 capture. The
04:47 CT daily pull already guarantees a same-day vintage, so this is
insurance, not a requirement.

BOTTOM LINE: WIRED-NOT-CONSUMED. The feed works, the data is real,
current, hashed, and point-in-time provable from Dec 6 forward — ready
for Thursday night as a data source. It does not yet feed any standing
run; making it do so is the challenger-accrual step in §7, not a repair.
