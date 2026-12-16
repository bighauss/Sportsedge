# N2 low-receiving-line diagnosis — Dec 6, 2026 (Rocky, owner order)

**Plain English:** The defect is real, and it is not in N2's adjustments — it is in the shared
pricing table N2 and P1R-B both use. That table prices receiving yards from a pooled
distribution in which low-usage players record zero yards about half the time, so any low
yards line gets priced at 3–6% to go over. The same table's receptions numbers for the same
player say zero catches is far less likely — and when a player does catch 2+ passes, he
clears these low yards lines over 92% of the time. The yards numbers on low lines are
simply wrong; the receptions numbers are the believable side.

## Verdict

CONFIRMED internal inconsistency, mechanism identified. The fault sits in the frozen
empirical-ratio pricer (`research/prop_variance/empirical_ratio_pricer.py`, PR #670,
branch `claude/nfl-prop-empirical-pricer`, head `02a9d4715a`) that both P1R-B and N2
price through — proven by the enrolled rows themselves: P1R-B's own probability (p_b)
shows the same broken numbers as N2's (p_n2) on every flagged row, so N2's injury/depth
multipliers are NOT the cause.

## The named rows (enrolled record, commit cbe7ba9c, 200 gate-passed rows)

| Player | P(2+ receptions), line 1.5 | P(over rec-yards line) | Line |
|---|---|---|---|
| Omarion Hampton | 0.461 (p_b 0.461) | **0.044** (p_b 0.044) | 9.5 |
| Jacory Croskey-Merritt | 0.242 (p_b 0.234) | **0.047** (p_b 0.047) | 6.5 |

## Mechanism (from the pricer code, read directly)

1. Each stat is priced from its OWN univariate empirical distribution of the ratio
   R = outcome / forecast, binned by forecast size, fitted on TRAIN 2018–2022
   (`fit_table` / `price` in the pricer). There is no joint model and no cross-stat
   consistency constraint: receiving yards are never conditioned on receptions.
2. Receiving yards use the yardage forecast bins (0, 10, 25, 50, 100, 200, ∞). A
   low-usage player's yards forecast lands in the [0,10) or [10,25) bin. Those bins pool
   every player-game with a small forecast — including the ~45–48% of such games that end
   with zero receiving yards (the known pooled-spread / backup-zero problem). The bin's
   ratio distribution therefore has a huge mass at R = 0 and rises steeply.
3. For a low line, the pricing threshold line/forecast ≈ 0.6–0.95 sits far up that steep
   CDF: CDF ≈ 0.93–0.97, so P(over) = 1 − CDF ≈ 0.03–0.06 — regardless of the player.
4. The receptions table (different, finer bins after the P1R-B split) implies a much
   smaller zero mass for the same player-game. Hampton: receptions imply P(0 catches)
   ≤ 1 − 0.461 = 0.539, while the yards price implies P(≤ 9.5 yards) = 0.956. Zero yards
   and zero catches are the same event (in nflverse 2023–2026 weekly stats, only 23 of
   10,021 player-games with 2+ receptions recorded 0 receiving yards — net-negative
   catches). Both numbers cannot be right; the ground truth below says the yards side is
   the wrong one.

## Ground truth (nflverse weekly player stats 2023–2026, n = 10,021 player-games with 2+ receptions)

- P(yards > 6.5 | 2+ rec) = 0.961 · P(yards > 9.5 | 2+ rec) = 0.925 · P(yards > 19.5 | 2+ rec) = 0.748
- So Hampton's yards-over probability has a floor near 0.461 × 0.925 ≈ 0.43 (before any
  1-catch contribution). The model prints 0.044 — ten times lower.

## Hypotheses tested and ruled out

- **N2's multipliers (m1 injury / m2 depth):** ruled out — p_b (P1R-B, before N2's
  multipliers) is identical to p_n2 on the flagged rows.
- **Line-unit / threshold error:** ruled out — the pricer's threshold math is exact for
  half-point lines with integer outcomes; the whole-line push branch is not involved
  (these are .5 lines).
- **Zero-catch mass mishandled:** CONFIRMED in effect — not a coding slip but a design
  property: the zero-inflated low-forecast yards bins are pooled across all low-usage
  players, and the univariate ratio form cannot express "yards given he catches passes."

## Affected rows — all 200 enrolled rows from Dec 6 (82 receiving-yards, 81 receptions)

Test: for each player-game with a receptions line of 1.5 and a receiving-yards row, the
yards probability must be at least half the floor P(2+ rec) × P(yards > line | 2+ rec)
(empirical rate above). 28 testable pairs:

| Yards-line bucket | Pairs | Flagged inconsistent |
|---|---|---|
| < 10 | 8 | **3** (Croskey-Merritt 6.5, Mitchell 7.5, Hampton 9.5) |
| 10–20 | 17 | **2** (Abdullah 10.5, Carlson 11.5) |
| 20+ | 3 | 0 |

Corroborating pattern: 8 of the 82 enrolled receiving-yards rows price under 10% — every
one at a line of 13.5 or lower (Abdullah 0.029, Carlson 0.034, Rodriguez 0.037,
Singletary 0.038, Hampton 0.044, Croskey-Merritt 0.047, Mitchell 0.051, Vaki 0.058).
Zero of 45 yards rows at lines 20+ price under 10%, and zero of 81 receptions rows do.
The pathology is exactly and only where the lane said: low receiving-yards lines.

## Scope note

N2 is frozen; this is diagnose-and-report only. Nothing here changes any enrolled row —
they grade as they are. Any fix (e.g. conditioning yards on receptions, or a two-part
zero/hurdle form for low lines) is a new construction needing its own owner go and
preregistration. The N2-NGS challenger (Part 2) inherits this fault on low receiving-yards
lines because it adjusts N2's projections through the same pricer; its preregistration
therefore reports the low-line (<20) receiving-yards subset separately, as specified.

Evidence files (this dir): `diagnose_n2.py` (analysis code), `diagnosis_numbers.json`
(row-level numbers), `n2_enroll_2026-12-06_public.json` (enrolled record as retrieved
from commit cbe7ba9c). Pricer read at PR #670 head 02a9d4715a; N2 read at
`research/nfl_prop_baseline/n2_depth.py` on branch claude/nfl-epa-ratings-20261206.
PAPER / 0u. Validated edges: 0.
