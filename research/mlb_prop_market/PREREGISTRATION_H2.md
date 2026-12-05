# Preregistration — H2, MLB batter hits with opportunity, opposing starter and park. PAPER / 0u / NON_COUNTED.

Committed after fitting on TRAINING seasons only and before any H2 probability is computed on the PropLine window
(2026-09-15 to 09-27). No frozen model touched; nothing promoted. Follows owner direction (#57): investigate
lineup position / expected PA, opposing pitcher and park using independent training data.

## What is new vs H1 (batter hit rate is H1's, unchanged)
- Opportunity: PA pmf (1..7) from the batter's lineup slot in his PREVIOUS appearance (1-9, or bench) x home/away.
  The realized slot of the game being priced is never used (it is hindsight). Empirical table, 2023-2025.
- Opposing starter: the DK-listed `pitcher_strikeouts` player of the event whose quote opened before the hits
  quote's time and whose last fielding team in the state is the batter's opponent (exactly one, else no starter
  term; counted). His H/PA allowed is shrunk to his previous season (300 PA), shrunk to league, with M_P PA;
  p = w * log5(p_bat, p_sp, L) + (1 - w) * p_bat.
- Park: home-park H/PA over league, regressed 50%, 2023-2025.
- Batter team: his last team in the state; must be one of the event's teams, else pooled PA, no starter, no park
  (counted).
- Point in time: the same cutoff as H1 amendment A1-PIT (state known strictly before closing_at / opening_at).

## Fitted on training only (h2_params_fit_2023_2025.json)
Grid on the 2025 season (48,735 batter-games; PA/park tables from 2023-2024; actual starters), loss = log loss of
P(hits >= 1): M_P = 200, w = 0.6 (log loss 0.67341 vs 0.67420 with no starter term). Final PA/park tables: 2023-2025.

## Tests (k = 3, alpha = 0.05/3 each; event-clustered bootstrap, 2,000 reps, seed 20261205; identical rows to H1)
- B1: Brier(H2) - Brier(DK close). PASS iff interval < 0.
- B2: Brier(H2) - Brier(H1). PASS iff interval < 0 (the new information improves accuracy).
- B3: b_h2 in move = a + b_rev (0.5 - p_open) + b_h2 (p_H2 - p_open), open-close subset. PASS iff interval > 0.
Descriptive: log loss; ablations (pooled PA, no starter, no park) on rows with a resolved team; signed moves;
disagreement subset. Same dates and events as H1 and K1: not an independent sample.
