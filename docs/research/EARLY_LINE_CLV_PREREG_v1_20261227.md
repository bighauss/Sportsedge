# PREREG EARLY-LINE: do our models beat the DK close when taken at the EARLY line? (PAPER / 0u / UNPROVEN)

**Status:** v1.0, registered 2026-12-27 on the owner's go ("What ever u recommend 1-3", 2026-12-27). Registration is the posting of this file's sha256 to #687, which comes before the first early capture it covers (NFL Week 18, Tue 2026-12-29); rows captured before that post are excluded. Cost is $0. The existing runners and `research/leans/lean2.py` run unchanged at main `4eed9654`; frozen v5 is untouched. Draft sha256 1df28a74ce11818e750c0293fa825e71c7f7d007fb9b736e462f6fb5b500f823; v1.0 differs only in this status line, the CBB-R capture bound and the resolved owner decisions below.

## Why (already measured; not used for fitting)
- `mreg/results.md`: against the **close**, every free model's fitted weight is about 0. The NFL stand-in scores −0.03 (SE 0.09) on test data, nfelo 0.08 (SE 0.14), and CFB models are ≤ 0.
- The same nfelo model against the **open** gives w = 0.45 (SE 0.13) on 2020–26 test data. Sides picked against the open gained +0.82 pts of line value (gap ≥ 1.5 pts, n = 948) and +1.46 pts (gap ≥ 2.9 pts, n = 347).
- **Caveat that motivates a forward test:** nfelo's historical rating includes a QB adjustment that may use starters confirmed after the open. Removing it cuts the open→close move slope from 0.35 to 0.15 (`nfelo_open_check.txt`). So the historical signal is partly hindsight. Only point-in-time snapshots count here.

## Hypothesis
- **H1 (primary):** sides selected by a fixed rule at the EARLY DK capture have mean **CLV > 0** against the DK close.
- **H2 (secondary):** win rate at the early number is above the 52.38% break-even at −110.
- **Control:** the same rule is applied to the existing LATE capture (Sat/Sun or game-day morning). Mean CLV(early) − CLV(late) is reported, with a CI.

## Arms, markets and selection rule (fixed now)
Every arm uses DK full-game lines only. Excluded everywhere: alt lines, prices outside −179..+199 (LEAN-2), and props (the props have their own U1 plan).

| Arm | Early capture | Selection |
|---|---|---|
| **NFL-R** (our runner) | Tue, or Wed by 12:00 CT | `runit_nfl.py` (R2) on the early capture only. Model-only EV must be in [2%, 25%] (`EV_MIN`/`EV_MAX`). No policy hold: >12pp probability gap, NFL points gap > 6, or a dependency hold. Then `lean2.select` limited to the families FG side (spread or ML) and FG total, so at most 2 leans per game. |
| **NFL-N** (nfelo benchmark, spreads) | same capture | nfelo's pre-regression line, from a public-repo snapshot whose commit time precedes the capture. Take the side when 1.5 ≤ \|nfelo line − DK early spread\| ≤ 6 pts. No snapshot for the week means NO_MODEL. |
| **CBB-R** | morning of the game, observed at or before 10:00 CT (later captures are LATE, never early) | `cbb_run_it.py` at its current defaults. Same EV band, holds and LEAN-2 rule as NFL-R. Universe: games tipping in the close window the owner names before the morning run. |
| **CFB-R** (descriptive only) | within 24 h of the line posting (CFP semis and final; 2027 weeks 1–6) | `cfb_run_it.py` (card weight 0.30). Same rule; bowl Overs stay withheld (`BIAS_SUSPECT_431`). Too few games to decide anything. |

- **Point in time:** every input must be published before the early capture time: injuries/QB entries with their source and publication time, ratings and nfelo snapshots. Closing lines and later news are never used.
- **Descriptive strata, never used to decide:** \|model line − early line\| in pts. NFL bands: <1, 1–3, 3–6. CBB/CFB bands: <2, 2–5, >5.

## Metric
- **CLV (primary):** CLV_pp = P_close(pick wins at the early line, no-vig) − p_novig_early(pick).
  - P_close comes from the DK close's two-sided price. When the line moved, the runner's own push-aware pricing (NFL: `game_model_r2/dist.json`) converts it to the early number.
- **Also reported:** CLV in points.
- **CI:** 10,000-resample bootstrap clustered by NFL week or CBB date, **seed 20261227**. The runners are deterministic and use no seed.
- **Close:** the last approved-route DK two-sided price observed in the window [kickoff − 60 min, kickoff).

## Sample size and power (α = 0.05 / 3 decision arms, so z = 2.394; power 80%)
| Arm | CLV SD assumed | Basis | Smallest effect it must detect | n with close (fixed) |
|---|---|---|---|---|
| NFL-R, NFL-N | 2.5 pts (~7.4pp) | nfelo 2020–26 open→close: SD of all moves 1.85 pts; SD of selected sides 2.1–2.75 | +0.75 pts | (3.236 × 2.5 / 0.75)² = 116, **fixed at 120** |
| CBB-R | 3.5pp | value stated in PREREG_LEAN3 (morning→close); not re-verified | +1.0pp | 128, **fixed at 130** |

- **ATS power:** 57% vs 52.38%, one-sided, 80% power, needs about **720** decided bets. W/L therefore cannot validate any arm in this window. It is reported with a Wilson CI only.
- **Supply estimate:** NFL has about 29 games left in 2026–27 (Week 18 plus playoffs), which is about 30–50 NFL-R leans. The remainder comes from the 2027 season, roughly through Week 6. CBB reaches 130 within about 2–4 weeks.
- **Shared rows:** CBB-R overlaps LEAN-3 whenever the morning card is also the latest card. The shared rows are reported once, and no validation is claimed twice.

## Outcome sources (two independent, hash-pinned before grading)
- **NFL:** nflverse `games.csv` (release asset sha256) plus the ESPN final (`sportsedge/validation/espn_final_evidence.py`). They must agree, as in `runit_prop_grade.grade_two_sided`.
- **CBB/CFB:** CBBD/CFBD `/games` plus the second source in `models/common/second_source.py`.
- The bytes and sha256 of each source are saved before grading. If the two sources disagree, the row is UNGRADED until a third source resolves it. This affects W/L only, not CLV.

## Partial-failure rules (every row stays in a denominator)
- **NO_CLOSE:** no approved DK close in the window. The row is counted and reported, never imputed in the primary analysis.
  - VALIDATED also requires the CLV CI lower bound > 0 with NO_CLOSE rows set to 0.
- **Other codes:** NO_EARLY (game missing from the early capture), NO_PRICE (off the board or outside the band), NOT_PROJECTED (runner failed), NO_MODEL (no nfelo snapshot) and VOID (postponed). Each stays in the slate denominator, and every report shows the counts.
- **Capture-failure suspension:** if NO_CLOSE exceeds 25% of an arm's leans at any look, the arm is suspended as INCONCLUSIVE_CAPTURE, not retired, until the close route is fixed.

## Looks, kill criteria and decisions
- **Interim looks:** at n = 40 and n = 80 leans with closes. They check for harm only; there is no early pass. An arm is killed (RETIRED) at a look if its CLV upper 95% bound is < 0.
- **VALIDATED_EARLY_CLV** (research label only), at the fixed n. All three must hold:
  - the CLV lower bound at 98.33% is > 0, both on closes only and with NO_CLOSE set to 0;
  - mean CLV(early) > CLV(late) on the same games;
  - for NFL-R, it beats NFL-N or is no worse within its CI.
- **RETIRED:** the upper bound at 98.33% is < 0 at the fixed n, or the arm was killed at a look.
- **UNPROVEN:** anything else, including not reaching n by the hard stop (CBB: end of the 2026–27 season; NFL: end of 2027 Week 12).
- **What VALIDATED does not do:** it does **not** lift PAPER/0u and does not satisfy Issue #10 gate D, which needs ≥ 200 matched settled CLV triples plus gates A–E and signed promotion. It means only "worth a betting-timing test".
- **Fixed after registration:** no threshold, window, n or SD assumption moves after results. Any amendment carries its exact diff and a timestamp before the slates it covers.

## What the owner captures, and when (minimal)
1. **NFL, Tue (or Wed by 12:00 CT):** one DK Game Lines screenshot set covering the full slate (spread, total and ML, both sides). Send it with "run it early NFL wk N".
   - Same format as now: `player,team,game,market,line,over_price,under_price,capture_time_ct,observed_utc`, where the first price is the away side and the screenshot time is the time of record. It is already the step-1 capture in `docs/operations/EARLY_WEEK_FOOTBALL_CAPTURE.md`.
2. **NFL, Sat/Sun morning:** the existing LATE capture. No change.
3. **CBB, morning:** the existing capture, plus one line naming tonight's close window (e.g. "close window 7–9 pm ET").
4. **Closes (choose one, owner decision):**
   - **(a)** A one-time "close pulls OK" message. It counts as the owner's ask under the no-nightly-pulls rule and authorizes one OddsPapi or EndzoneAPI DK game-line pull per kickoff window at about T−30 min. OddsPapi is free and carries NFL and CFB; whether either carries CBB DK lines must be checked first.
   - **(b)** A DK screenshot within 60 min before each kickoff window.
   - Without (a), NFL alone needs about 3–5 screenshots a week.
5. **CFB:** a screenshot within 24 h of each CFP line posting, plus a game-day morning capture.

The agent side does three things. It snapshots nfelo (commit SHA plus sha256) at each Tuesday capture. It writes private bundles under `run_bundles_<date>/` with a MANIFEST. It posts only aggregate CLV and W/L counts to #687, never prices.

## Owner decisions (resolved 2026-12-27)
- (i) Text approved as v1.0.
- (ii) Close route **(a)**: one free-plan OddsPapi or EndzoneAPI DK game-line pull per kickoff window at about T-30 min. Free plans only: no card on file, no paid tier, no extra credits; any quota, billing or upgrade prompt stops the pull. Whether either carries CBB DK lines is checked first. Where (a) is unavailable, route (b), a DK screenshot within 60 min before the window, applies. Pull bytes stay private; only aggregate CLV goes public.
- (iii) NFL-N is an external benchmark, not a model of ours: it uses no experiment slot.
- CFB lines captured more than 36 h before kickoff are diagnostics only; they never select or grade a CFB-R row.
