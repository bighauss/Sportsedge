# WalrusQuant bayesRatings NFL — execution HOLD (2026-11-29)
PAPER / 0u / NON_COUNTED. No score, no replacement model, no test predictions.

Upstream: https://github.com/WalrusQuant/bayesratings-models (AGPL-3.0; LICENSE blob be3f7b28e564e7dd05eaf59d64adba1a4065ac0e). Do not vendor into frozen v5; keep upstream separate, respect license and data terms.

Actual shell attempts:
- `git ls-remote https://github.com/WalrusQuant/bayesratings-models.git HEAD`: fatal: unable to access ... Could not resolve host: github.com.
- `python --version`: Python 3.13.5; `command -v python3.12` returned no path.
- `python -c 'import cmdstanpy; print(cmdstanpy.cmdstan_path())'`: ModuleNotFoundError: No module named 'cmdstanpy'.
- `python -m pip install --retries 0 --timeout 5 cmdstanpy==1.3.0`: No matching distribution found for cmdstanpy==1.3.0.
- pyarrow also unavailable.

Upstream README requires Python 3.12, pinned requirements and CmdStan installation. Upstream bayesratings/nfl_team_hist.py is NOT an eligible shortcut: it performs SciPy MAP daily fits and exports home-win probabilities only, stopping before 2025-09-04. It neither samples Stan nor provides the requested team score/margin/total forecasts. Do not substitute.

R2 reference: https://github.com/bighauss/Sportsedge/pull/601 at 29322c39f00230d151f6187626ec3e870085e659; evaluate.py and nfl_game_model.py read. R2 groups (season,week), fits only games with gameday strictly earlier than first slate day, and limits history to season >= target season - 3. Match conservative day cutoff, record earliest kickoff UTC from nflverse gameday/gametime Eastern, and preserve exact R2 game IDs. Use 2018–2020 only to select model settings and freeze config before a single 2021–2025 export (expected 1,424 test games, independently verify IDs). Never use test scores in fitting for that week, tuning, or selecting a configuration; previous weeks' outcomes are legitimate history. No market inputs. No scoring by this agent. Expected output path nfl/research/bayesratings_walkforward_2021_2025.csv, fields game_id,season,week,home_team,away_team,pred_home_pts,pred_away_pts,pred_margin,pred_total,margin_sd,fit_cutoff_utc. Leave margin_sd empty if genuinely unavailable. No output CSV was created because no actual Stan fit executed. No accuracy claim.

A network-enabled environment with Python 3.12 and free CmdStan is required. Inspect the upstream team forecast pipeline and adapt weekly cutoffs there; do not confuse the MAP probability-only historical script with the requested Stan model. No merge.
