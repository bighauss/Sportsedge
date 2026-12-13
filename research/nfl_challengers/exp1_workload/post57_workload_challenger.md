## Experiment 1 of 3 — NFL workload & role-state challenger: BUILD COMPLETE; pre-registered 2025 validation RUN (Dec 8, 2026)

Isolated challenger under the owner's three-experiment limit. Frozen incumbent untouched; nothing promoted. Full report: ~/workspace/nfl_workload_v2_20261208/BUILD_REPORT.md (18,499 B).

WHAT WAS BUILT (the backfield audit's repair spec, implemented): per-sim role-state mixture {lead, committee, out} driven by depth rank + designation, with a fitted first-order state-transition table (RB, no designation, prev-game lead -> lead .808 / committee .161 / out .031); class-matched contemporaneous windows (spot-start games inform ONLY the out state; stint trimming for a returning starter; trend projection only in the lead state); hierarchical state x rank Dirichlet priors with fitted concentrations replacing kappa=60 (RB caps: lead 15.1 / committee 31.2 / out 5.0); script-conditioned negative-binomial team volume (carries phi 1.65, beta +0.266; attempts phi 1.81, beta -0.141; targets phi 1.83, beta -0.136); exact per-sim conservation (measured error 0.0); over-claim HALTS instead of silent rescale; manifest gates (ordering vs depth chart, P(RB2>RB1), deciles) on every run. Fit window 2018-2024. Two build bugs found and fixed en route (volume phi now fitted on script-removed residuals; windows built over a common team-game set).

BONUS INCUMBENT FINDING: the chain depth files store rank in depth_team, not inside depth_position — the incumbent roles.py weekly-depth path therefore reads almost nothing (9 keys, 2018-2024). Recorded as an incumbent defect in its own right.

SEATTLE FIXTURE (2026 Wk 13 DAL@SEA — DIAGNOSTIC ONLY; actual Charbonnet 23 carries, Wilson 14, SEA 36-10):
- Charbonnet mean/SD: incumbent 10.70/3.25 -> challenger 18.59/8.40.
- Wilson mean/SD: incumbent 11.60/3.30 -> challenger 1.58/4.00.
- P(Charbonnet <= 18): incumbent 0.989 -> challenger 0.499; DK no-vig 0.485.
- P(Wilson >= 6): incumbent 0.973 -> challenger 0.081; DK no-vig 0.519.
- P(Wilson out-carries Charbonnet): incumbent 0.526 -> challenger 0.047.
- Team carries SD: incumbent 0.01 -> challenger 8.14.
Replica fidelity vs the audit is near-exact (raw shares .553/.511; P = .525 vs .526). HONEST MISS, named: Wilson's actual 14 lands beyond the challenger's 95th percentile — he had zero carries in Charbonnet's 4-game stint (zero-count windows shrink hard) and v1 has no blowout/mop-up allocation channel; DK priced that channel, the challenger did not. Charbonnet's 23 sits at the challenger's ~73rd percentile vs beyond the incumbent's support.

VALIDATION — RUN IN FULL (the panel was on disk; nothing fabricated): untouched 2025, weeks 2-18, walk-forward PIT, incumbent replica given identical volume means and universe. 5,684 player-games, K = 256, ESS(rho=1) ~251-255 per family, largest cluster 0.4% — Ruling 08-01 floors cleared by an order of magnitude. Paired log score (challenger - replica, game-clustered 95% CI): RB +0.523 [0.430, 0.620]; WR +0.167 [0.103, 0.231]; TE +0.151 [0.084, 0.224] — all intervals exclude zero. QB +2.646 directional only (the QB baseline is a documented shape replica). Calibration: RB cov95 .955, cov80 .868, PIT mean .539; team-carries PIT approximately uniform (SD .294 vs .289). NAMED IMPERFECTIONS: TE over-wide (cov80 .927); RB right tail hot (above-q90 .112, below-q10 .020); RB ordering overstates upsets (.192 predicted vs .107 realised — Brier still beats the replica, .0958 vs .1032); 15 halts (0.75% of team-group sims), all RB lead-state in two-back rooms (PIT x6, ATL x5, DET x2, CIN/MIN/MIA) — excluded from scoring and listed in output/validation_2025.json. DK comparison exists ONLY for the fixture (no 2025 DK panel on disk; none fabricated) — price-survival testing needs forward 2026 captures and is stated as such.

KILL-CRITERION STATE: NOT triggered — the challenger SURVIVES. It beats the incumbent replica on the pre-registered primary comparison with clustered intervals excluding the null, and no calibration floor is breached. Under the owner's validation law the market prong is still open (fixture only), so this earns FORWARD TESTING on 2026 captures — it is NOT a promotion. The frozen incumbent remains the engine of record; promotion requires independent validation plus the owner's sign-off.

DONE: Experiment 1 built and validated per its pre-registration. ALL THREE authorized experiments are now built (1: workload challenger — survives, forward-testing earned; 2: score-level recalibration — development-only, mixed; 3: shooting-luck — development-positive).
STATE: the three-experiment build phase is complete; the active queue stays closed until these validate or retire, per the owner's limit.
NEXT: forward testing of the workload challenger on 2026 captures (price-survival vs DK); PR-CAL-1 enrollment for Experiments 2/3's forward reads; Agent 2 adjudication of ARCH AUDIT 1 with this package.
BLOCKED: none.
