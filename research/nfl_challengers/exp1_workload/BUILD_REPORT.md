# NFL Workload & Role-State Challenger — Build Report

**Experiment 1 of 3** (Isaac, Dec 8, 2026). Standalone challenger package at
`~/workspace/nfl_workload_v2_20261208/`. The incumbent UPE tree
(`~/workspace/unified_projection_engine_20261206/`) was read as reference
only and **not modified**; no frozen model was touched. Spec source:
`~/workspace/repair_program_20261207/NFL_BACKFIELD_AUDIT.md` §4.

**Bottom line:** the challenger is built, the Seattle fixture defect is
repaired on every headline dimension, and on untouched 2025 the challenger
beats a faithful replica of the incumbent workload estimator on the
pre-registered primary comparison (paired carries log score, game-clustered)
by **+0.52 per player-game, 95% CI [0.43, 0.62]** — the kill criterion is
**not triggered**. Calibration is good but not perfect; the imperfections
are named in §6–§7, not smoothed over.

---

## 1. Data inventory (what was on disk, what was used)

No acquisition was needed — the panel was already in the workspace:

| Source | Path | Used for |
|---|---|---|
| nflverse weekly player stats 2018–2026 | `~/workspace/ngs_challenger_20261206/data/splayer_week_*.parquet` | fit + validation outcomes (carries / attempts / targets, `game_id`) |
| Depth-chart chain snapshots 2018–2026 | same dir, `depth_*.parquet` | PIT depth rank per team-week |
| Injury reports 2018–2026 | same dir, `injuries_*.parquet` | pre-game designation buckets |
| Games (scores, closing spread, QB ids) | same dir, `games.csv` | margin distribution; spread sign verified empirically (expected home margin = +spread_line, residual SD 12.84 vs 17.99 for the other sign) |
| Play-by-play 2020–2024 | `~/workspace/nfl_first_td_20261028/data/play_by_play_*.csv.gz` | team volume means + volume dispersion fit (PBP basis) |
| Play-by-play 2025–2026 | `~/workspace/sportsedge/nfl_projection_layer_20261203/data/` | PIT team volume means in validation / fixture |

Not used: PFR snap counts (`~/workspace/sportsedge/exports/item_e_inputs_staging/`,
2019–2024, PFR id space) — the stat-row panel was sufficient for every
estimand in the audit design; snap shares remain an available refinement.

**Schema finding (incumbent):** in the chain depth files, `depth_position`
holds the position label ("RB") and `depth_team` holds the rank ("1","2","3").
The incumbent `roles.py` regex expects the digit inside `depth_position`
("RB1"), so its weekly-depth path reads almost nothing (9 keys over
2018–2024). The challenger reads the fields as they are. FBs take rank +20
in both schemas so they never outrank RB slots.

## 2. Architecture — how each audit defect is repaired

- **D1 — disjoint share windows → class-matched contemporaneous windows.**
  Every past team game is labeled by its realized role state relative to the
  *current* top player (top share < 0.12 → `out`; top − runner-up ≥ group gap
  {RB .12, WR .05, TE .08} → `lead`; else `committee`) and lands in exactly
  one window. Spot-start games inform **only** the `out` state. The top
  player's own out-state games are excluded; if he missed a team game inside
  the window and returned, base windows are trimmed to his current stint
  (the spot window deliberately keeps the full recent set — the absence
  games *are* the spot evidence). Ramp/trend projection (OLS slope
  > 0.015/game on his lead-state share series, clipped [0.05, 0.80]) applies
  **only** in the lead state.
- **D2 — depth chart decorative → role-state mixture driven by it.** Each
  sim draws a role state from fitted P(state | top player's designation
  bucket, previous game state) — a first-order transition table fitted on
  2018–2024 (marginal table as fallback). RB, no designation, previous game
  lead: lead .808 / committee .161 / out .031 (vs marginal .668 / .248 /
  .084). WR/TE target shares get the same three-state treatment. QB attempts
  port the incumbent's starter/backup mixture pattern with per-sim starter
  draws from the pi vector.
- **D3 — silent over-claim rescale → hierarchical priors + HALT.** Shares
  are Dirichlet posteriors: fitted state×rank prior + state-matched window
  counts, one fitted concentration per state. Rank-2 players with a proven
  spot record (≥3 spot games, spot share ≥ 0.30) use the fitted
  `rank2_proven_mean` prior (RB lead 0.133 vs base rank-2 0.119; committee
  0.390 vs 0.344). If state-matched empirical shares sum > 1.05, or
  posterior means sum > 1.02, the run **halts** — it never rescales.
  (Two engineering notes: windows are built over a *common* team-game set
  with zero rows for absent players — with per-player game subsets the
  shares can exceed 1 on clean data and the halt fires spuriously; and the
  NB dispersion φ is fitted on script-removed residuals so the script term
  is not double-counted.)
- **D4 — constant team volume → script-conditioned distribution.** Team
  carries / attempts / targets are negative-binomial draws (var = φ·mean)
  around the input mean, the mean shifted per sim by fitted script_beta ×
  the sim's own margin draw. Fitted: carries φ 1.65, β +0.266; attempts
  φ 1.81, β −0.141; targets φ 1.83, β −0.136 (carries/attempts on the PBP
  basis, n = 2,590 team-games; targets on trailing stats, n = 3,582).
  Margin SD fitted 12.84.
- **D5 — DIRICHLET_KAPPA = 60 unfitted → fitted concentrations.** Per-state
  Dirichlet caps from a variance decomposition of realized shares:
  RB pooled 11.6 (lead 15.1, committee 31.2, out 5.0); WR 38.6 (lead and
  committee at the 120 guardrail clip, out 13.4); TE 58.0 (lead/committee
  120, out 19.4). WR/TE shares given state+team are genuinely stable; the
  clip is a documented guardrail, and validation coverage (§6) arbitrates.
- **D6 — no cross-checks → build-time gates in every manifest:** sim means
  by depth rank with an ordering check, P(RB2 out-volumes RB1), sim deciles
  for the top two, volume mean/SD, and exact conservation error.
- **Volume conservation:** allocation is multinomial over the sim's team
  volume with an explicit residual category; measured conservation error
  is 0.0. QB attempts conserve exactly (starter share ~ fitted Beta —
  clean starter games only: mean 0.990, conc 10.44; remainder split by
  fitted cameo lambdas, rank 2: 4.76, rank 3: 5.45 attempts).
- **Documented deviation:** the schedule-QB listing bump is excluded from
  qb_pi in backtests — `games.csv` QB ids record who actually started, so
  using them would leak the realized starter into the input.

Package: `workload_v2/{data, inputs, fit, model, baseline, pbp, project,
validate}.py`; fitted parameters in `params.json` (fit window 2018–2024).

## 3. Incumbent replica (the comparison benchmark)

`baseline.py` replicates the incumbent workload estimator: role-gated
last-8 current-season shares (w = 0.88^ago × similarity), silent
proportional over-claim rescale, Dirichlet-multinomial κ = 60 over a
**constant** team total, full-stat universe with team-total denominators.
Fidelity against the audit's measured incumbent on the Seattle fixture:
raw shares Wilson .553 (audit .553), Charbonnet .511 (audit .511);
P(Wilson > Charbonnet) .525 (audit .526); team carries SD 0.00 (audit
0.01); means 10.18 / 11.03 vs audit 10.70 / 11.60. The one delta: raw
share sum 1.554 vs audit 1.479 — the replica's universe includes
J. Price (raw .319 from cameo games), whom the incumbent's priced
universe excluded. Reported, not chased.

## 4. Seattle fixture — 2026 Week 13, DAL @ SEA (diagnostic, NOT validation)

Both models fed the incumbent ledger's 30.51 SEA team carries; 50,000
sims. DK numbers are no-vig probabilities from the Dec 7 rendered
capture (`runit_nfl_20261207_mnf/priced.csv`). Actual: SEA 36, DAL 10;
Charbonnet 23 att, Wilson 14 att.

| Quantity | Incumbent (audit) | Incumbent replica | Challenger | DK no-vig |
|---|---|---|---|---|
| Charbonnet mean / SD | 10.70 / 3.25 | 10.18 / 3.19 | **18.59 / 8.40** | — |
| Wilson mean / SD | 11.60 / 3.30 | 11.03 / 3.26 | **1.58 / 4.00** | — |
| P(Charbonnet ≤ 18) (line 18.5) | 0.989 | 0.994 | **0.499** | 0.485 |
| P(Wilson ≥ 6) (line 5.5) | 0.973 | 0.963 | **0.081** | 0.519 |
| P(Wilson out-carries Charbonnet) | 0.526 | 0.525 | **0.047** | — |
| Team carries SD | 0.01 | 0.00 | **8.14** | — |

Challenger state probs for the game: lead .808 / committee .161 / out
.031. Conservation max error 0.0; ordering gate PASS (sim means by depth
rank: Charbonnet 18.59, Wilson 1.58, Jones 0.40, Holani 0.37).
Charbonnet's actual 23 sits at the challenger's ~73rd percentile; the
incumbent put it beyond its own 99.9th.

**The honest miss:** Wilson's actual 14 carries lands beyond the
challenger's 95th percentile (deciles 0/0/0/1/8). Two identified drivers,
both structural, neither hidden: (1) Wilson recorded zero carries in the
four games of Charbonnet's current stint, so his base windows are
zero-count and shrink hard toward the rank prior — the model has no
channel for "dressed RB2 in a blowout" (the actual game was 36–10 with
41 team carries; mop-up volume is not script-allocated in v1 — script
shifts team volume, not shares); (2) DK priced that channel (Wilson's
line was 5.5, no-vig P(≥6) = .519) and the challenger, at .081, sits
well under the market on this one number while landing essentially *on*
the market for Charbonnet (.499 vs .485). The incumbent missed both
numbers in the opposite direction by far more (.994 / .963). Whether
the zero-window treatment is systematically too harsh is exactly what
the 2025 validation's log score measures across 497 team-games — see §6.
Full fixture detail: `output/fixture_sea_rb.json`.

## 5. Validation design (pre-registered in the audit, §4.3)

- Fit 2018–2024 only (`params.json`); validate on **untouched 2025**,
  REG weeks 2–18, walk-forward: every input PIT (that week's depth
  chart / latest pre-kickoff injury snapshot, windows over prior games
  only, PBP team rates cut before the week, closing spread for margin
  draws).
- The incumbent replica receives the **same** team volume means and the
  same player universe — the comparison isolates the workload layer.
- Scored universe per team-game: eff_rank ≤ 3 with pi > 0 (RB carries,
  WR/TE targets, QB attempts). 1,000 sims per team-game-group.
- Estimands: paired log score of the predictive count distribution
  (challenger − replica) with a game-clustered bootstrap CI; PIT and
  50/80/95% interval coverage; tail rates beyond the model's own
  10/90 quantiles; RB ordering — predicted P(RB2 > RB1) vs realized
  (Brier); team-carries PIT.
- DK comparison on 2025 is **not possible**: no DK line panel for 2025
  exists on disk, and none was fabricated. The only DK comparison is
  the §4 fixture, where a capture exists.
- QB baseline caveat: the QB incumbent comparison uses a documented
  shape replica of the incumbent mixture (constant volume, pooled φ,
  Poisson cameos) — the least exact of the replicas. Its *direction* is
  informative; its *magnitude* should not be quoted as the incumbent's
  true deficit. The RB/WR/TE baselines use the actual share-estimator
  replica of §3.

## 6. Validation results — 2025, weeks 2–18

5,684 player-games scored over 256 games. Ruling 08-01 reporting per
family: K = 256 clusters, largest cluster 0.4% of rows, ESS(ρ=1)
≈ 251–255 — the confirmatory floors (ESS ≥ 30, K ≥ 30, no cluster
> 10%) are cleared by an order of magnitude in every family.

**Paired log score (challenger − incumbent replica; positive = challenger
better; game-clustered bootstrap 95% CI):**

| Family | n player-games | Paired diff | 95% CI |
|---|---|---|---|
| RB carries | 1,442 | **+0.523** | [0.430, 0.620] |
| WR targets | 1,443 | **+0.167** | [0.103, 0.231] |
| TE targets | 1,464 | **+0.151** | [0.084, 0.224] |
| QB attempts | 1,335 | **+2.646** | [2.545, 2.747] (see §5 caveat) |
| All | 5,684 | **+0.835** | [0.798, 0.874] |

Every family's CI excludes 0. Mean absolute error also favors the
challenger in RB (3.27 vs 3.41), WR (2.35 vs 2.41), QB (5.27 vs 7.43);
TE is a wash (1.415 vs 1.407).

**Calibration (challenger; nominal in parentheses):**

| Family | PIT mean | Cov 50 | Cov 80 | Cov 95 | Realized > q90 (0.10) | Realized < q10 (0.10) |
|---|---|---|---|---|---|---|
| RB | .539 | .658 (.50) | .868 (.80) | .955 (.95) | .112 | .020 |
| WR | .528 | .611 | .871 | .969 | .086 | .043 |
| TE | .543 | .755 | .927 | .986 | .070 | .003 |
| QB | .508 | .751 | .875 | .975 | .099 | .026 |

Reads: intervals are mildly conservative overall (coverage above
nominal at 50/80), near-exact at 95 for RB. Named imperfections:
**TE is over-wide** (80% intervals cover 92.7%; the fitted TE
concentration is too loose — a recalibration candidate, not a silent
fix); **RB has a hot right tail and a cold left tail** (realized
exceeds q90 11.2% of the time but falls below q10 only 2.0% — RB
distributions sit slightly high with a slightly thin right tail);
QB PIT has a mid-range spike (0.53 of mass in the 0.4–0.5 decile) —
an artifact of scoring zero-attempt backups whose distributions put
large mass at exactly 0; QB coverage and log score are the meaningful
reads there. The incumbent replica's calibration is far worse where it
matters (RB cov80 .620, above-q90 rate .275; QB below-q10 rate .598).

**Ordering (RB, 497 team-games):** realized P(RB2 out-carries RB1)
frequency .107. Challenger mean predicted .192 — it *overstates* the
upset rate ~1.8× (committee/out state mass) — yet still beats the
replica on Brier (.0958 vs .1032; replica mean predicted .111, better
calibrated in the mean but less discriminating). Both facts reported;
the overstatement is a known v1 bias to attack via the state model,
not a hidden one.

**Team volume (carries, 497 team-games):** PIT mean .538, PIT SD .294
(uniform ≈ .289), 4.8% below .05 and 6.8% above .95 (nominal 5%) —
the script-conditioned NB volume distribution is well calibrated.
Mean simulated team-carries SD 7.37 (incumbent: 0.01).

**Over-claim halts:** 15 of ~1,990 team-group simulations (0.75%), all
RB lead-state, all posterior-level (means 1.03–1.08), concentrated in
genuine two-back systems — PIT ×6, ATL ×5, DET ×2, CIN, MIN, MIA ×1.
Those team-games were excluded from scoring and are listed in
`output/validation_2025.json`. The halt did its job (loud, never a
silent rescale); the concentration in committee-heavy backfields is a
named limitation — in those rooms both backs' lead windows plus priors
stack above 1, and v1 refuses rather than arbitrates.

## 7. Isaac's four evaluation questions

1. **Accuracy of workload distributions?** Yes, measurably better than
   the incumbent construction: paired log score up in every family
   (CIs exclude 0), MAE down in RB/WR/QB, team-volume PIT ≈ uniform.
2. **Calibration (PIT/coverage)?** Good, not perfect: coverage mildly
   conservative at 50/80, near-nominal at 95 for the headline RB
   family; TE over-wide; RB right tail slightly hot (§6). No family
   shows the incumbent's failure mode (RB cov80 .620, tail rate .275).
3. **Comparison vs DK prop lines where captures exist?** Only the
   Seattle fixture has a capture: challenger essentially on DK's
   no-vig number for Charbonnet (P(≤18) .499 vs .485) and well under
   DK for Wilson (P(≥6) .081 vs .519) — the incumbent was at .994 /
   .963, i.e., the challenger is far closer to the market on both,
   exact on one, short on the other for an identified structural
   reason (§4). No 2025 DK panel exists; no broader DK claim is made.
4. **Survival under offered prices and dependence adjustments?** Not
   yet testable: this package prices no bets. The dependence machinery
   the question points at is in place (joint per-sim state + volume +
   allocation; exact conservation), but a price-survival test requires
   a captured DK prop panel against challenger distributions — that is
   forward work on 2026 captures, not something this build invents
   retroactively.

## 8. Kill-criterion state

Pre-registered (audit §4.3): the challenger is retired if, on untouched
2025, it fails to beat the incumbent replica on paired
carries-distribution log score (game-clustered CI) or fails the
calibration floors. **Neither trigger fired.** RB paired diff +0.523,
CI [0.430, 0.620] excludes the null; Ruling 08-01 floors (ESS ≥ 30,
K ≥ 30, largest cluster ≤ 10%) pass in every family by an order of
magnitude. **Verdict: the challenger SURVIVES its pre-registered kill
criterion and earns forward testing.** It is not promoted — promotion
requires independent validation and Isaac's sign-off under the standing
gates; the frozen incumbent remains the engine of record.

## 9. Known limitations / next steps

- No script-dependent *allocation* (mop-up channel): script shifts
  volume only. The Wilson fixture tail and the RB above-q90 rate
  (.112) both point here. Candidate v2 repair, to be fitted on
  2018–2024 and re-validated forward, never tuned on 2025.
- TE over-width and the RB ordering overstatement (.192 predicted vs
  .107 realized) are recalibration candidates under the same rule:
  new fit window, frozen, hashed, judged on fresh games.
- Halt concentration in two-back systems (PIT/ATL/DET): a principled
  arbitration (e.g., a fitted two-back lead prior) is future work;
  v1's refusal is the intended behavior, at a 0.75% coverage cost.
- Downstream pricing (receptions/yardage/TDs/alt lines/SGP) is out of
  scope for this experiment's build; the challenger exposes per-sim
  player volumes, which are the input those layers consume.
- QB magnitude comparisons rest on a shape replica (§5) — treat the
  QB log-score gap as directional.

## 10. Files

- `workload_v2/` — package (data, inputs, fit, model, baseline, pbp,
  project, validate).
- `params.json` — fitted parameters (2018–2024), the challenger's
  frozen artifact for this validation.
- `output/fixture_sea_rb.json` — Seattle fixture, both models, DK
  no-vig comparison, manifest gates.
- `output/validation_2025.json` — merged 2025 summary + halt list;
  `output/val_part_*.json` — per-week-range scored rows (5,684).
- Reproduce: `python -m workload_v2.project` (fixture);
  `python -m workload_v2.validate <wk_from> <wk_to> 1000` per range,
  then `python -m workload_v2.validate merge`.
  Python: `~/workspace/tmp/venv-ci/bin/python`.

DONE — challenger built, fixture repaired, 2025 validation run,
kill criterion not triggered.
