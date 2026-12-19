# CBB feature lineage registry, source to output (PAPER / 0u). Dec 19 2026
**Engine of record for the card:** `models/cbb/cbb_run_it.py` → `cbbd_paper_card` → `cbbd_native_score_model.project`, priced through `cbb_pricing.patched_card`.

**Evidence columns:**
- **Perturbation:** `research/audit/lineage/test_cbb_perturbation.py`, 9 tests passing.
- **Ablation:** `research/audit/lineage/cbb_ablation.py` → `cbb_ablation_20261219.json`. These are RETRO results with in-sample Dec 19 ratings, 1,334 games.
- Ablation gain is the paired MAE gain of the full model over the model with that feature removed. Positive means the feature helps.

| # | feature | source → retrieval | transform / calc | freshness / missing data | influence (actual) | markets | regression tests | validation | class |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Adjusted off/def ratings | CBBD `/ratings/adjusted` → `cbb_run_it` capture, `parse_ratings` | `eh = off_H + def_A − lg`; points = eff·poss/100 | Snapshot at freeze; an unmapped team → `UNMAPPED_CBBD_TEAM_ID` PASS | **1 rating pt → poss/100 pts** (about 0.68) on margin and total (perturbation) | all FG | end-to-end tests + perturbation | Ablation: margin **+4.71** [4.04, 5.49], total +1.36 (in-sample, flattered) | ACTIVE BUT UNVALIDATED (no PIT test) |
| 2 | League mean ORtg | mean of rating `off` | subtracted once per team | Recomputed at freeze | +1 → total −2·poss/100; margin unchanged (perturbation) | all FG | perturbation | — | IMPLEMENTED AND ACTIVE |
| 3 | Team pace | CBBD `/games/teams` boxes → `prior_games` (D1 windowed capture) | mean of prior possessions; `poss = pH·pA/league` | `min_pace_games 3`, else `MISSING_PACE_HISTORY` PASS | Product formula verified (perturbation) | total, TT, all via poss | perturbation | Ablation: total **+0.86** [0.20, 1.48]; margin −0.01 (none). **Biased +1.28 poss** (D3) | ACTIVE BUT UNVALIDATED; **biased** |
| 4 | League pace | same | mean of prior possessions | `min_league_games 30` | divisor in the pace product | total | perturbation | — | IMPLEMENTED AND ACTIVE |
| 5 | HCA | prior non-neutral finals | mean residual given actual possessions | `min_hca_games 50`, else PASS | +h → margin +h, total unchanged (perturbation) | spread, ML, TT | perturbation | Ablation: margin **+0.36** [0.08, 0.62]. **Confounded slope** (D2): HCA-J is EXPERIMENTAL, forward enrolled Dec 19 | ACTIVE; INCORRECTLY SPECIFIED (D2) |
| 6 | Neutral flag | CBBD `neutralSite` | `neutral=True` → HCA 0 | Unknown → `NEUTRAL_SITE_UNKNOWN` PASS | verified (perturbation) | spread, ML, TT | perturbation + end-to-end | — | IMPLEMENTED AND ACTIVE |
| 7 | SD margin 12.5 | config constant (`cbb_pricing.DEFAULT_CONFIG`) | Normal CDF | constant | wider → toward 0.5 (perturbation) | spread, ML | `test_cbb_end_to_end_fixes` | Retro cov80 0.872 (too wide?) but retro understates error, so **not established** | ACTIVE BUT UNVALIDATED |
| 8 | SD total 17.0 | config constant | Normal CDF | constant | — | total | end-to-end | Retro realized 16.7, cov80 0.816 | ACTIVE; roughly calibrated (retro) |
| 9 | Team-total SD factor 1/√2 | config constant | sd_total × factor | constant | 12.02 | TT FG/1H | perturbation (pins the value) | **Residual ρ = 0.433**, so the consistent value is about 10.1 against 9.87 realized (D14) | INCORRECTLY WIRED (independence assumption) |
| 10 | Fitted `ctx.sd` | prior finals | in-sample residual SD | `min_sd_games 30` | **none on the card**: overwritten by constants in `patched_card` | — | — | V1 screen vs this path only | IMPLEMENTED BUT UNUSED (for pricing) |
| 11 | ML market anchor | DK no-vig + model | logit(k0) + gap_pts/7.8 | — | moves toward the model, never to it (perturbation) | ML | `test_cbb_ml_anchor` + perturbation | none | ACTIVE BUT UNVALIDATED |
| 12 | Blend weight 0.25 | config | w·model + (1−w)·market | — | **display only**: card selection uses `paper_ev_per_1u_at_price` from `model_prob` (`cbb_run_it.py:803`) | display | perturbation | candidate grid untested | IMPLEMENTED BUT UNUSED (for selection) |
| 13 | Blowout exclusion (\|spread\| > 15) | config | flag | — | excludes rows | spread | end-to-end | none | ACTIVE BUT UNVALIDATED |
| 14 | Owner price scope / exclusions | `models.common.owner_price_scope` | filter | — | removes rows | all | scope tests | owner rule | IMPLEMENTED AND ACTIVE (policy) |
| 15 | No-vig | `no_vig` (proportional) | p/Σp | — | market-relative display / anchor | all | `test_devig_consistency` | DV-2: proportional official | IMPLEMENTED AND ACTIVE |
| 16 | 1H model (`cbb_1h.py`, C1H shadow) | ESPN halves | frozen fit | separate | shadow only | 1H | its own tests | C1H forward (runbook) | RESEARCH ONLY |
| 17 | Torvik pace forward | Torvik snapshots | frozen arm | daily job | shadow | total | its own tests | forward running | RESEARCH ONLY |
| 18 | T1 / HCA-J / TT-ρ | as above | `research/cbb_combined/shadow.py` | freeze inputs | shadow | FG | — | forward enrolled Dec 19 | RESEARCH ONLY |
| 19 | Injuries / availability | — | — | owner HOLD | none | — | — | — | MISSING (held) |
| 20 | Endgame fouling, overtime treatment | — | — | — | not modelled: OT possessions are inside the pace means; no OT mass in the distribution | total, TT | — | — | MISSING |
| 21 | Player props engine (`research/cbb_player_props`) | ESPN participation | minutes × rates | — | experimental | props | its own tests | not graded vs DK | RESEARCH ONLY |
| 22 | Fitted 2H / joint distribution | — | — | — | the card treats team scores as independent for TT (#9) | TT, alt | — | ρ = 0.43 measured | MISSING |

## Findings from this audit
- **Wired but unused:** fitted `ctx.sd` (#10) and the blend weight (#12).
- **Incorrectly specified:** HCA slope confounding (#5, D2) and the team-total independence assumption (#9, D14).
- **Biased:** pace (#3, D3).
- **No point-in-time validation exists for any active feature.** Every ablation above uses in-sample ratings. The Dec 19 forward enrollment is the first clean test.
