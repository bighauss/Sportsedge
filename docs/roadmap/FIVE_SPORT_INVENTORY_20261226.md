# Five-sport inventory and offline integration, 2026-12-26 (PAPER / 0u, local only)

Roadmap steps 1–2: inventory and deduplicate the existing work, and integrate the open drafts in an offline test tree.

- **Branch:** local `local/integ-all-20261226`, not pushed (zero-cost hold).
- **No** model weight, card, workflow run, billing or frozen-artifact change. The frozen v5 sha256 `72ccaad7…` is unchanged.

## 1. Offline integration tree
Base: main `4145643c` (current main; it includes the Dec 21 merges `aa96f195` and `1d4a30c5`), then the merges below.

| Order | PR | Head | Sport | Merge | Notes |
|---|---|---|---|---|---|
| 1 | #834 | c35cd8eb | NFL pricing, 1H grading, inactive guards | clean | |
| 2 | #835 | b85740ee | NFL unified sim and validation | 1 README conflict | Kept main's 0.12 gap text |
| 3 | #836 | f0305be6 | NFL warehouse and feeds | clean | |
| — | Dec 25 bundle patch | 16 files | NFL MC repairs | applies cleanly | Plus a missing `__init__.py` fix |
| — | WL1 | — | NFL props test | — | Plan, scorer and result (FAIL) |
| 4 | #831 | 477e7c55 | CBB capture, replay, quote guard | clean | |
| 5 | #832 | b7e2a24e | PGA determinism and tie design | clean | PGA stays on HOLD |
| 6 | #833 | 39a93124 | Governance fetch fallback, PR cap | clean | Touches a workflow file. Not run; nothing pushed. |
| 7 | #837 | 6c3ad720 | CFB weather and settlement hardening, bowl logger | clean | |
| 8 | #838 | e202a558 | CBB CP1 guards, projection pin, challenger prereg | clean | |

Suites on the combined tree (Python 3.13, run per directory as CI does):

| Suite | Passed | Skipped | Main alone (for comparison) |
|---|---|---|---|
| models | 1643 | 1 | 1526 passed (Dec 21) |
| sportsedge | 1330 | 2 | |
| research | 1441 | 12 | |
| tools | 322 | 0 | 296 passed (Dec 21) |

`ledger` gives 1 collection error (`test_cross_pr_acceptance.py`: no module `run_nfl`). It is **pre-existing**: main alone gives the same error.

The PRs' own reported counts (548, 1,395, 1,346, 517, 110, 27, 389 and 753 tests) overlap. The single combined run above is the one of record.

## 2. The four completion levels by sport
Status uses these definitions:
- **Data:** inputs present and connected.
- **Engineering:** runs end to end.
- **Validated:** out-of-sample value against DK.
- **Approved:** governance passed.

| Sport | Data | Engineering | Validated | Approved |
|---|---|---|---|---|
| NFL | Partial (§3) | R2 runner, card, grader: yes. Unified sim (#835): research only, not wired to the card | **0 markets.** CAL-1: 49.1% ATS / 48.4% O/U vs close. WL1 props: FAIL. N1/P1R-B props: FAIL. | Card PAPER/0u. R2 frozen through Week 18 |
| CBB | Torvik/CBBD ratings, pace, HCA, possessions, minutes | Runner, paper card, grading, replay | **0.** Model spread/total error exceeds DK's. *Corrected later on 2026-12-26: the pricing blend is 0.25 (#856); the card selection weight is 0.0* | PAPER/0u |
| CFB | CFBD PPA, havoc, returning production, weather, neutral | Runner, grading, alt lines, bowl logger (#837) | **0.** *Corrected later on 2026-12-26: the card weight is 0.30 ("Keep 30")* | PAPER/0u |
| MLB | Retrosheet 2023–25, Chadwick, Savant fields in samples | Shared inning sim; K1 pitcher-strikeout pricer | **0 validated.** K1 passed a market-move (CLV) test (`ff136dca`, `0de8075e`) but still loses to the close on Brier. Not adopted. | Maintenance only |
| PGA | No permitted free strokes-gained history (Data Golf is paid) | Sim, wrapper, forward eval (#832) | 0 | HOLD |

## 3. Roadmap items: keyword evidence in the tree
This is a **keyword search** of the sport's model, research and data paths, not a behaviour check. "Absent" means no match was found, so the item is a true gap unless it lives under other names.

**NFL**
- **Present:**
  - EPA (`epa_ridge_pit.py`, `epa_shadow.py`)
  - Drive sim (`bridge_engine.py`, `research/nfl_drive_sim`)
  - Inactives and injuries
  - Weather and wind
  - Rest and travel
  - 1H and quarters
  - Anytime TD
  - Joint/SGP ledger
  - Calibration
  - Holm/FDR (`research/nfl_validation`)
  - Routes and air yards, but only in source data
- **Thin:**
  - Red zone (1 file)
  - Pressure and sacks (1 research file)
  - CPOE (source data only, no model use)
- **Absent:**
  - Fourth-down and coaching tendencies
- *Corrected later on 2026-12-26:* success rate, PROE and explosive-play rates were listed here as absent, but they are built and tested in `research/nfl_pbp_features`. V2 failed its 2026 holdout and was not adopted.

**CBB**
- **Present:**
  - Adjusted efficiency
  - Tempo and pace
  - HCA (including `cbb_hca_h1`)
  - Possession sim (`cbb_shared_possessions.py`)
  - Minutes and props (CP1)
  - Point-in-time ratings
- **Thin:**
  - Four factors (3 files). *Corrected later on 2026-12-26: four factors are half of every frozen CBB projection (`sportsedge_cbb_model.py:152`); what is thin is any fit or ablation of their hand-set coefficients.*
  - Efficiency drift E1 (design only)
  - Late-game fouling (audit note only)

**CFB**
- **Present:**
  - PPA
  - Havoc
  - Returning production
  - Opt-out input
  - Neutral and bowl handling
  - Garbage time
  - Weather
  - Alt lines
  - Prop intake
- **Thin:** drive simulation (assembler only)

**MLB**
- **Present:** an inning sim that has plate-appearance logic.
- **Thin:** Statcast and bullpen (sample builder only)
- **Absent:** park factors

**PGA**
- **Present:**
  - Strokes-gained fields, behind the Data Golf receipt gate
  - Dead-heat logic
- **Absent:** cut modelling, by name

## 4. Duplicates: do not rebuild
- **NFL personnel and usage:** built and tested twice.
  - Grok's 823-game backtest: every adjustment made team-score error worse.
  - Dec 25 replay and WL1: recency weighting improves accuracy but adds nothing beyond DK.
  - Don't rebuild these; the open question is the DK comparison, not the feature.
- **No-vig method:** the DV-2 six-method screen found nothing beating proportional normalization after correction. Keep proportional.
- **NFL Monte Carlo:** use #835 plus the Dec 25 repairs; don't start a new simulator.

## 5. What blocks "validated" (not engineering)
| Sport | Blocker |
|---|---|
| NFL props | No two-sided, pregame-timestamped DK prop history beyond the Nov 29 and Dec 3 slates (405 rows, already used) |
| NFL game lines | Only one private Dec 20 slate links forecasts, quotes and settlements, and it needs the private CSV |
| CBB / CFB | Model error exceeds DK's on the existing graded pool. The open preregistered forward tests (rating stretch, line-miss, 1H) need new slates |
| MLB | Offseason until the 2027 season |
| PGA | Data licence |

## 6. Next offline steps (no cost, no push)
1. NFL Week 17: freeze model projections before kickoff on the owner's two-sided DK screenshots. That gives a fresh out-of-sample prop slate for WL1 receiving and rushing, with QB markets excluded because of the share defect.
2. NFL warehouse gaps: success rate, PROE, explosive rates and red-zone rates from nflverse play-by-play. Test each by ablation against the R2 game model and the props on the Dec 25 harness. Promotion needs a holdout and owner approval. *Done later on 2026-12-26 (`research/nfl_pbp_features` V2): FAILED the 2026 holdout, not adopted.*
3. CBB: build the E1 drift challenger as preregistered in #838, scored on the existing graded pool with chronological holdout.
4. CFB: score the bowl forward logger (#837) on bowl results as they settle.
5. MLB / PGA: requirement packages only; the holds stay.
