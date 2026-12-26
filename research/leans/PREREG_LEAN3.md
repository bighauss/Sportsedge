# PREREG LEAN-3: slate card that always lists its best-ranked leans (PAPER / 0u / UNVALIDATED)

Locked 2026-12-26 ~19:45Z, before any LEAN-3 card result. Authority: the owner order of 2026-12-26 (via Rocky), which gives Claude full authority over weights, blends, guards and formulas. It keeps PAPER / 0u, approved board routes only, and honest labels. Frozen v5 stays the yardstick.

## What changed and why
- **Card construction only.** `slate_card.py` lists the LEAN-2 selection (`lean2.py`, 776e371a) for **every** priced game: price, number, reason, model p, DK no-vig p, model EV and weighted EV. A game with no lean is still listed, with its reason. A card is never silently empty.
- **Tier A** means weighted EV > 0 at the sport's existing card weight (CFB 0.30, NFL experimental 0.25). **Tier B** means only model EV > 0. The ranking is A first, then model EV.
- **Not changed, by choice:**
  - Model weights (CFB 0.30, CBB 0.25 / 0.0, NFL frozen) stay.
  - EV floors and the disagreement guards (gap > 12pp, outlier EV > 25%, BIAS_SUSPECT_431, cross-market dependency) stay.
  - Reason: the out-of-sample evidence on file says raising model weight or removing these guards would add paper EV that is not real. NFL R2 walk-forward 2021–25 chose model weight 0.0, and the close beat the model (margin MAE 9.76 vs 10.24). CFB bowl totals run high vs DK (#431).
  - Revisit: a guard or weight is changed only after a chronological test shows it costs CLV.
- Frozen v5, `research/experimental_card/card.py` and the frozen preregs are untouched.

## Chronological out-of-sample test
- **Unit:** each LEAN-3 lean in the latest card written to private Drive before that game's kickoff. Earlier cards are superseded.
- **Primary metric: CLV.** CLV = DK closing no-vig probability of the pick − no-vig probability implied by the pick's price at selection. The close is the last approved-route DK price observed before kickoff: an owner capture, or an on-request Endzone/OddsPapi pull.
  - A lean with no close is counted as **NO_CLOSE**. It stays in the denominator and is reported, not imputed.
- **Secondary:** result (W/L/P from two independent public final-score sources) and ROI at 0.25u flat. Reported with a bootstrap 95% CI (10,000 resamples, seed 20261226).
- **Power / feasibility:** per-lean CLV SD is about 3.5pp. To detect a +1.5pp mean at 95% two-sided needs about 21 leans with closes. ROI needs about 1,500 leans to detect +5%, so ROI cannot validate anything this season. CLV is the deciding metric.
- **Decision:**
  - VALIDATED for a sport/market family when n ≥ 50 leans with closes and the CLV 95% CI lower bound is > 0. It must also beat the frozen v5 card's CLV on the same slates where v5 priced.
  - RETIRED when n ≥ 50 and the CLV CI upper bound is < 0.
  - Otherwise UNPROVEN. Tiers A and B are scored separately and together.
- **Per-row saving:** every card JSON is kept privately: `card.json`, the input row files and their sha256s. Only aggregate CLV/ROI is posted to #687, never prices.
- **Outcome hash-pinning:** final-score source bytes are saved with sha256 before grading.
- **Partial-failure rule:** a game the runner could not project is listed NO LEAN ("not projected") and is outside the lean denominator, but it is counted in the slate denominator. A grading-source disagreement leaves the lean UNGRADED until a third source resolves it.
- **No threshold moves after results.** Any amendment carries its exact diff and its timestamp before the slates it applies to.
