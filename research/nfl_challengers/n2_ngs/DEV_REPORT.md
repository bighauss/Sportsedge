# N2-NGS challenger — build report (Dec 6, 2026)

**Plain English:** The Next Gen Stats data is pulled, hashed, and under a daily
manifest from today forward. I rebuilt the frozen N2 pricing chain in my own code and
it reproduces the frozen model's probabilities on all 200 of today's enrolled rows
exactly — so the challenger is fitted against the real N2, not a guess at it. The
challenger itself is fitted on 2018–2024, and its adjustments are small: it tilts a
projection by about half a percent on average, and it barely moves the training error.
The 2025 test the plan called for cannot honestly be run — the historical NGS file
can't be proven to be what it showed before those games, and there are no 2025
DraftKings prop lines anywhere to test against. So there is no verdict, for or
against: the challenger will be judged on fresh games from today onward, under the
same enrollment gate as N2. Nothing is adopted, and no card changes.

## Pull (Step 1) — DONE

`pull_ngs.py` downloads the three nflverse NGS release parquets and appends to
`ngs_manifest.jsonl`. First pull 2026-12-06T18:02:16Z:

| File | Bytes | Rows | Max | SHA-256 |
|---|---|---|---|---|
| ngs_receiving.parquet | 1186080 | 15665 | 2026 wk 13 | 594b9e899158af82bfd3be810cc692e8f5a4f9fff901df4a74d882ec859f73ab |
| ngs_rushing.parquet | 408376 | 6465 | 2026 wk 13 | 649fc7134c97ecfb2e10dc6f7dfc5ee0a8dc5ff44c62643f7534b48338b11ed2 |
| ngs_passing.parquet | 771273 | 6332 | 2026 wk 13 | 3e401ec070a42bfb143d9089ca64f1c832907492ea33c0ad7816127eb299a201 |

Fail-closed tests (`test_pull_ngs.py`): **7/7 pass** — truncated, empty, garbage,
schema-changed and zero-row files are all rejected with named reasons, and the
manifest hashes match the files on disk. Raw parquets stay local.
NOT yet created: the daily-pull scheduled job (script + manifest format are ready;
creating the schedule is a parent/owner step — see NEXT in the #57 post body).

## Point-in-time audit (Step 2) — DONE, gate outcome: FORWARD-ONLY

Full text in `AUDIT.md`. Headlines: weekly rows exist for 2016–2026 and week-filtered
season-to-date reconstruction is 100% constructible; week-0 aggregates are excluded.
But the release is a single current vintage — strict point-in-time provability for
historical weeks is **0%**, and NGS covers only 48.7% of 2025 player-games with
≥ 3 targets (the rest are NGS_NOT_QUALIFIED, never imputed).

## Reconstruction validation (binding gate in PREREG.md) — PASSED EXACTLY

The frozen chain was re-implemented from its committed code (`my_chain.py`; no repo
code executed) and run on today's noon capture. Census matches the frozen pricer
exactly (200 priced / 12 position-market mismatches / 14 non-unique player IDs), and:

- p_b: 200/200 rows within tolerance — mean |Δp| = 0.00000, max |Δp| = 0.00000
- p_n2: 200/200 rows — mean |Δp| = 0.00000, max |Δp| = 0.00000

(`validation_result.json`.) One documented deviation, TRAIN only: depth ranks for
2018–2024 come from nflverse's weekly depth charts (rank = best offensive depth_team)
because the lane's daily-snapshot CSVs for those seasons are not committed; the
committed m2 coefficients are used unchanged, and the validation above — which uses
the true daily-snapshot path for 2026 — is unaffected.

## Preregistration (Step 3) — DONE before fitting

`PREREG.md`: features, shrinkage k = 4, fit form (N2 projection × f_NGS, OLS on
residuals), TRAIN 2018–2024, DEV 2025 once, markets Receptions / Receiving Yards /
Rushing Yards, adoption bar = beat BOTH frozen N2 AND DK no-vig on log loss/Brier,
one-sided paired, alpha = 0.05/3, low-line (<20) receiving-yards subset reported
separately. Amendment A1 (pre-outcome, from the audit) suspends DEV — see below.

## Fit (Step 4, construction) — DONE; DEV — NOT RUN, two named blockers

f_NGS fitted on 214,456 TRAIN player-game/stat rows (projections from the validated
chain). Qualified (≥1 prior NGS week): receptions/receiving 13,583 of ~75k rows;
rushing 5,404 of 64,863 — the rest get f = 1 (pure N2) by design.

| Market | n | β (features → flag) | TRAIN RMSE before → after |
|---|---|---|---|
| Receptions | 75,251 | sep +0.031, YAC+ +0.045, air −0.006, catch% −0.004, flag +0.203 | 1.194 → 1.192 |
| Receiving Yards | 74,342 | sep −0.037, YAC+ −0.010, air −0.024, catch% −0.006, flag +0.806 | 16.497 → 16.478 |
| Rushing Yards | 64,863 | RYOE/att +0.011, 8-box −0.000, flag +0.050 | 11.389 → 11.369 |

f_NGS distribution: mean ≈ 1.005, 90th percentile ≈ 1.02. These are IN-TRAIN
construction diagnostics, not evidence — the honest read is that NGS tilts are small
and may be worth nothing out of sample. (`fit_result.json`, `fit_ngs.py`.)

**DEV blockers (exact):**
1. **No 2025 DraftKings prop lines exist in any retrievable source.** The only real
   DK lines with outcomes are the PropLine cohort (2026 weeks 2–3; source file in the
   owner's Drive) and Rocky's captures (Nov 29, 2026 onward). The 2023–2025 lines in
   the prop-variance work are labelled PROXY_LINES_NOT_SPORTSBOOK. The market half of
   the adoption bar has nothing to score against for 2025.
2. **NGS historical vintage is unprovable** (audit above): a 2025 DEV would grade
   features that may have been restated after the games.

Per the prompt's own Step 2 rule and PREREG amendment A1, the design is forward-only:
challenger probabilities get computed and enrolled alongside N2 on future captures
under the same gate (freeze < capture < receipt < prediction < kickoff), and the
adoption bar applies to that forward record when it reaches size. Still PAPER / 0u.
The challenger also inherits the Part 1 low-line pricer fault on receiving yards
through the shared table — forward scoring must report the <20 subset separately,
as preregistered.

## Card helper (Step 5) — DONE

`card_helper.py` + `card_helper_output.txt`: NGS season-to-date lines for today's
seven card rows, labelled DESCRIPTIVE / NOT IN PROBABILITY. Five player rows have
NGS lines (Cameron, Jacobs — rushing only, Purdy, Hampton, Fannin); the two team
rows have none by construction. Nothing was imputed and no probability changed.
