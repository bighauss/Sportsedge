# Market adapter and feature inventory: NFL, CBB, CFB (2026-12-26, main 492cad25, PAPER / 0u)

Answers ChatGPT's #687 request (8099064551). It is read from the runner and intake code, not from run results.
"Priced" means the runner computes a fair price when a DK quote is supplied; it says nothing about edge. **Validated
edge: 0 markets in every sport** (see `FIVE_SPORT_INVENTORY_20261226.md` §2, §5).

## Current weights (owner rulings, 2026-12-26)
| Sport | Pricing blend | Card selection |
|---|---|---|
| NFL | R2, frozen through Week 18 | R2 card |
| CBB | `blend_weight_model` 0.25 (`cbb_pricing.py`, reversal #856) | `CARD_EV_WEIGHT_MODEL` 0.0: the card selects 0 plays (pinned by `test_cbb_two_weights.py`) |
| CFB | 0.30 model / 0.70 DK no-vig ("Keep 30") | 0.30; ML plays only −179..+199 (#857); props not priced |

## Market families by runner
| Family | NFL `runit_nfl` / `runit_ledger` | CBB `cbb_run_it` | CFB `cfb_run_it` + `cfb_dk_csv_intake` |
|---|---|---|---|
| FG spread / total / ML | priced | priced | priced |
| 1H spread / total | priced | priced | priced |
| 1H ML | priced | priced | NO_PRICE (no intake column) |
| FG team total | priced (`extra_markets.py`) | priced (TT_HOME/TT_AWAY) | priced |
| 1H team total | priced, experimental | priced | NO_PRICE (no intake column) |
| Alt spread / alt total | priced (R2 pricing) | not in scope | priced (`cfb_alt_lines.py`) |
| 1H alt spread / total | priced | not in scope | NO_PRICE |
| 2H / quarters / combos | NO_PRICE | NOT_SUPPLIED, listed in `coverage_inventory` | NO_PRICE |
| Player props | priced from the DK-implied mean × game-total ratio. **Not an independent model** (`PROP_FORECAST_BASIS`) | NO_PRICE: board props are not read | NO_PRICE: owner rule `OWNER_RULE_NO_CFB_PROPS` |
| Anytime TD | not priced by the runner | n/a | n/a |

## Price sources wired into intake (all DK, the owner/Muse capture wins)
| Source | Sport | Families | Guards on main |
|---|---|---|---|
| Owner / Muse CSV | all | all captured | intake guards; an ambiguous fall-back-hour CT minute is refused (#859) |
| EndzoneAPI (sealed vault) | NFL | FG spread/total/ML, 10 prop markets. **No 1H** | #858, #860, #861 (open) |
| OddsPapi (sealed vault) | CFB, NFL | FG + 1H spread/total, ML, team totals, alts | per-call receipts (#859), identity guards (#860, #861 open) |

## Public features: integrated vs missing
Starts from the keyword evidence in `FIVE_SPORT_INVENTORY_20261226.md` §3, which missed `research/nfl_pbp_features`. That search **wrongly listed success rate, PROE and explosive rates as absent**; they are built and tested (below). "Missing" is a gap unless it lives under another name.

| Sport | Integrated | Missing or thin (free source exists) |
|---|---|---|
| NFL | EPA (PIT ridge), drive sim (research), inactives/injuries, weather (only with a receipt and the owner's roof claim), rest/travel, 1H/quarters. **Built and tested, not adopted:** early-down success rate, PROE, explosive-play rates, red-zone TD rate (`research/nfl_pbp_features`, V1 and V2; the 2026 holdout FAILED: S1 Δ team MAE +0.022 [−0.028, +0.071]) | **Missing:** 4th-down/coaching tendencies. **Thin:** pressure/sacks. CPOE is in the source but unused |
| CBB | Torvik/Haslametrics ratings (Rocky's daily Drive jobs), tempo, HCA, possession sim, minutes, PIT ratings. **Four factors are integrated:** they are half of every frozen projection (`sportsedge_cbb_model.py:152`, `0.5·ratings + 0.5·matchup`), and the matchup leg uses eFG, TOV, ORB, FTR and 3P | **Never fit or ablated:** the four-factor coefficients (0.018 / 0.012 / 0.005 / 0.002) and the 50/50 blend are hand-set, and no study in the tree tests them. **Thin:** efficiency drift E1 (design only, #838 prereg); late-game fouling |
| CFB | PPA, havoc, returning production, opt-outs/injuries (reviewed per run), neutral/bowl, weather (Open-Meteo/NWS), OA-1 (research only, frozen bowl test) | **Thin:** drive simulation (assembler only). CFBD is on quota hold until 2027-01-01, so the bowls run on saved-data replay |

## Captured data vs unavailable data
- **Captured and usable now:**
  - today's sealed Endzone/OddsPapi pulls;
  - the saved CFBD Dec 19 bench and the Dec 26 postseason pull;
  - the graded CBB pool;
  - two NFL prop slates (Nov 29, Dec 3: 405 two-sided rows, already used).
- **Unavailable:**
  - two-sided, pregame-timestamped DK NFL prop history beyond those two slates;
  - DK 1H lines from EndzoneAPI;
  - any CFBD call before 2027-01-01;
  - CFB props, which the owner rules out.

## Prioritized offline repairs (no provider calls)
1. Settle #861 on the Fenway pull's real envelopes, before merging it.
2. Score the OA-1 bowl test as bowls settle; n ≥ 15 is needed.
3. **Do not rebuild** the NFL success-rate/PROE/explosive/red-zone features: V2 failed its 2026 holdout. RESULT_V2 says the effect (about 0.02 points per team score) needs several fresh seasons, or a new margin-only preregistration. That would be a new study, not a retry on 2026.
4. CFB 1H ML and 1H team-total intake columns, only if the owner wants those families. Today they say NO_PRICE.
