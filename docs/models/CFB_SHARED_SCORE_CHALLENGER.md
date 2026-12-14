# CFB shared-score challenger: full-game shadow only

The frozen CFB model's margin, total and team-total widths do not obey
Var(M) + Var(T) = 2 × (Var(H) + Var(A)). This candidate does not alter the
frozen runner, card, approval pin or grading. It keeps the score means as
inputs and treats the existing margin and total widths as latent inputs
to one integer home/away score simulation. Game-specific seeds make the
shadow repeatable. Negative and tied final score draws are rejected and
redrawn; rounding and conditioning change the realized means and widths.
This is not a fitted drive model, overtime model, or key-number model.

Use `models.cfb.cfb_shared_score_challenger.shadow_report` with the
existing private `cfb_run_it.json` dictionary. It returns a separate
research report keyed to the source row index. Each game reuses one draw
hash across its moneylines, signed spreads, totals and team totals.
Exact whole lines get push mass; half lines do not. `fair_decimal`
refunds pushes and is null if no wins were drawn. Book price and the
existing market blend never affect the draws. There is no published
card, ranking, market edge, or official ledger entry in this path.

Unsupported rows, including periods and props, are held. The mathematical
price method can price alternate thresholds from the same draws, but
this does not create or authenticate alternate quotes. The shadow sees
retained card rows, not the full market capture: do not evaluate only
those post-screened rows as though they were an independent slate.

## Before interpreting accuracy

* Compare the shared and frozen forecasts to simple pregame baselines on
  identical events and market quotes with verified pre-kick clocks, actual
  team scores, and exact pushes. Prefer prepared replay history from the
  existing CFB PIT assembler; the NFL discrete-score PIT residual pairing
  module is a reference for moving from latent Normals to prior-only paired
  score errors without copying its NFL-specific schema.
* Verify held/missing denominator and paired code/source hashes. Use
  time-ordered train/validation, one untouched holdout, outcome calibration
  plus margin/total error, and separately compare the DraftKings no-vig
  benchmark at matched markets. Do not rewrite the existing totals
  preregistration or call this candidate a bias correction.
* Add a period/drive challenger only after obtaining retained period and
  possession data, and require each simulated period to sum to the final
  scores under explicit overtime rules. No live admission or promotion
  solely because the structural tests pass.
