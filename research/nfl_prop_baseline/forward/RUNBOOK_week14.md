# Week 14 NFL enrollment windows: runbook (user go 2026-12-12; Muse captures). PAPER / 0u.

S=/tmp/claude-0/s/559198753695/scratchpad. Drive folder 12uMlp8ALLRk_pC2YalTuVJHTidSQULHn.

## Windows (kickoffs from nflverse games.csv)
| window | capture file | games | earliest kickoff | push deadline |
|---|---|---|---|---|
| early | nfl_props_20261213*, created after 15:00Z Dec 13 | 9 games | 18:00Z | 17:55Z |
| late | nfl_props_20261213*, the newest one created after 19:00Z | LAC@LV 21:05Z; NYG@SEA and LA@SF 21:25Z | 21:05Z | 21:00Z |
| SNF | nfl_props_20261213*, the newest one created after 23:00Z | BUF@GB | 01:20Z Dec 14 | 01:15Z |
| MNF | nfl_props_20261214*, created after 22:30Z Dec 14 | PIT@JAX | 01:15Z Dec 15 | 01:10Z |

## Rules
- **Capture lookup:** search Drive for the window's capture. If it isn't there, re-check every 10 minutes until 25 minutes before the deadline. Still missing → record `WINDOW_MISSED_NO_CAPTURE <window>` in $S/fwd/week14_log.txt and stop. Never substitute another capture and never backfill.
- **Duplicates:** if two files share a name, use the one posted by meta-muse-ai, by its file id. The other one is not enrolled.

## Steps (in order; N2 comes first)
1. **Download the capture** by id into $S/receipts/files/<id>/. Write $S/fwd/<yyyymmdd>_<window>/meta.json from the Drive metadata: id, name, createdTime, modifiedTime, fileSize, revisions.
   - Write receipt.json with capture_file_sha256, book DraftKings, source dk_rendered_page, capture_date, file_receipt_utc = Drive createdTime, drive_file_id and file_receipt_basis.
2. **Refresh nflverse 2026 data:**
   - injuries_2026.csv and depth_charts_2026.csv into $S/nflinj;
   - stats_player_week_2026.csv into $S/nflstats.
   - All come from github.com/nflverse/nflverse-data/releases/download. Append the UTC download time to $S/nflinj/downloaded_utc_log.txt. A failed download keeps the previous file; note it.
3. **Run the N2 enrollment:**
   ```
   $S/wt/nflb/research/nfl_prop_baseline/run_n2_enroll.sh $S CAPTURE RECEIPT $S/fwd/<yyyymmdd>_<window>
   ```
   - Branch claude/nfl-prop-market-baseline-20261205; pull first.
   - Commit ONLY the public JSON under research/nfl_prop_baseline/forward/ and push. Then run `n2_enroll.py verify`.
4. **Run the N2-R shadow challenger** (PREREG_n2r_recyds.md, frozen at 1df699aa), from $S:
   ```
   python3 -I $S/wt/nflb/research/nfl_prop_baseline/n2r_recyds.py forward --stats-dir nflstats --games nflv/games.csv --inj-dir nflinj --p1 p1src/props_model.py --pricer p1src/empirical_ratio_pricer.py --depth nflinj/depth_charts_2026.csv --params-n1 $S/wt/nflb/research/nfl_prop_baseline/results/n1_params_fit_2018_2024.json --params $S/wt/nflb/research/nfl_prop_baseline/results/n2_params_fit_2025.json --players snaps/players.csv --enrolled <N2 LOCAL json> --capture CAPTURE --receipt RECEIPT --out-local $S/fwd/<dir>/n2r_LOCAL_with_prices.json --out-public $S/wt/nflb/research/nfl_prop_baseline/forward/<yyyymmdd>_<window>_n2r_public.json
   ```
   - Commit the public JSON alone and push before kickoff.
   - The code and preregistration must still hash to the committed versions: n2r_recyds.py and PREREG_n2r_recyds.md at 1df699aa. Never edit them. A failure means record it and stop N2-R; never fix it mid-window.
4b. **Run the N3 shadow challenger** (PREREG_n3_props.md, frozen at c5384120). It covers Passing TDs, Pass Attempts, Completions, Rush + Rec Yards and Anytime TD, and runs on the same window capture and receipt. From $S:
   ```
   python3 -I $S/wt/nflb/research/nfl_prop_baseline/n3_props.py forward --stats-dir nflstats --p1 p1src/props_model.py --pricer p1src/empirical_ratio_pricer.py --games nflv/games.csv --players snaps/players.csv --capture CAPTURE --receipt RECEIPT --out-local $S/fwd/<dir>/n3_LOCAL_with_prices.json --out-public $S/wt/nflb/research/nfl_prop_baseline/forward/<yyyymmdd>_<window>_n3_public.json
   ```
   - Commit the public JSON alone and push before kickoff.
   - **N3 capture rule** (fixed Dec 12, before any N3 data): use the window's N2 capture if it holds N3 family rows. Otherwise use the newest meta-muse-ai `nfl_props_<date>*` file that:
     - was created inside the same window (the time bounds in the Windows table);
     - holds N3 family rows;
     - has its own receipt.json, built as in step 1.
     If neither exists, record `N3_NO_FAMILIES_IN_CAPTURE` and skip. Never use a file from another window, and never backfill.
   - n3_props.py and PREREG_n3_props.md must hash to their c5384120 versions. Never edit them; a failure means record it and stop N3.
4c. **Run the D1 shadow challenger** for team totals and alt spreads (research/nfl_market_derivatives/PREREG_d1.md, frozen at 840fb516 + amendment A1).
   - **Input** (PREREG_d1.md amendment A1):
     1. the newest meta-muse-ai `nfl_lines_<date>*` capture created inside the window that holds Alt Spread, Alt Total or Team Total / Alt Team Total rows plus main Spread and Total, with its own receipt.json built as in step 1;
     2. otherwise the window's N2 props capture from step 1, if it holds those rows.
     - Never use a file from another window.
   - **Run:**
     ```
     python3 -I $S/wt/nflb/research/nfl_market_derivatives/d1.py forward --games nflv/games.csv --capture LINES_CAPTURE --receipt LINES_RECEIPT --out-local $S/fwd/<dir>/d1_LOCAL_with_prices.json --out-public $S/wt/nflb/research/nfl_market_derivatives/forward/<yyyymmdd>_<window>_d1_public.json
     ```
   - Commit the public JSON alone and push before kickoff.
   - If neither file holds those rows, record `D1_NO_LINES_CAPTURE`.
   - `TRAIN_FINGERPRINT_MISMATCH` means record it and stop D1. Never edit d1.py.
5. **Optional, only with time left before the deadline:** the frozen L1 and MC1 steps exactly as in earlier windows. If skipped, record L1_SKIPPED_TIME / MC1_SKIPPED_TIME.
6. **Log:** append one line to $S/fwd/week14_log.txt with window, capture id, ENROLLED / NOT counts, N2-R paired and low-line counts, N3 PRICED_SHADOW / NOT_PRICED counts, D1 PRICED_SHADOW / NOT_COUNTED counts, commit SHAs and push times.
   - Post a short window summary to issue #687 (successor to the capped #57). Never post to #57.
   - Muse's capture hash posts now land on #687. For comment-receipt checks, search #687 comments, not #57.
   - Nothing is a play. Raw captures and prices never go into the repo.

## If the container was reclaimed (scratch space empty)
Rebuild, then run the window. Any input that doesn't reproduce makes the frozen-manifest check refuse with MODEL_FINGERPRINT_MISMATCH: that's fail-closed by design. Record it and stop; never edit the manifest.

1. **Worktree:** `git clone` bighauss/Sportsedge, then `git worktree add $S/wt/nflb origin/claude/nfl-prop-market-baseline-20261205`.
2. **$S/p1src** (both pinned in results/n2_frozen_manifest.json):
   - `empirical_ratio_pricer.py` = `git show 92169a08:research/prop_variance/empirical_ratio_pricer.py`;
   - `props_model.py` = `git show 19172e7e:models/nfl/props_p1/props_model.py`.
3. **nflverse-data releases** (github.com/nflverse/nflverse-data/releases/download/...):
   - `stats_player/stats_player_week_{2018..2026}.csv` into $S/nflstats (2018–25 are pinned by the manifest);
   - `injuries/injuries_{2018..2026}.csv` and `depth_charts/depth_charts_{2025,2026}.csv` into $S/nflinj;
   - `players/players.csv` into $S/snaps.
4. **$S/nflv/games.csv:** nflverse/nfldata `data/games.csv`. If raw.githubusercontent / github.com raw access is refused, attach nflverse/nfldata read-only with add_repo.
5. **Check before enrolling:** run the N2, N2-R, N3 and D1 test suites; all must pass.
6. Allow about 20 minutes. If the rebuild can't finish before the window's push deadline, record `WINDOW_MISSED_REBUILD` and never backfill.
