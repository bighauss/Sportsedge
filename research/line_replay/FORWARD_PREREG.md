# FORWARD preregistration: frozen line-replay challengers. PAPER / 0u

**Freeze:** the commit that adds this file. **Eligible rows:** DK two-sided full-game lines whose kickoff is
strictly after that commit's UTC time and whose last snapshot is before kickoff. Nothing here changes a
card, ledger, frozen model or official weight. A pass earns a further owner decision only.

## What is frozen (unchanged from the retrospective test; all 12 failed or were INSUFFICIENT_N there)
| Sport | Params (sha256) | Row builder |
|---|---|---|
| NFL_PROPS | `params_NFL_PROPS.json` `fcc54ed7d1a4d1e19ae9c1affe84647e6387ba2d8da23a0a8fd65adbc5b51f1d` | `build_nfl_props.py` (frozen WL3, outs none) |
| NFL_GAME | `params_NFL_GAME.json` `f61d67a6711cc3f763ee7433ca48ed215f4efea7257ccf724a0057f04a349f0f` | `build_nfl_games.py` (R2) |
| CBB | `params_CBB.json` `e346abc03185885bc5011d764726681011cb5923f956e3b8a8b0dcf3b733c44a` | `build_college.py cbb_timed_rows` |
| CFB | `params_CFB.json` `ef6fc29a22decf49adadaa9e6195d18d40c88915bb43584f39298c0ffa75f395` | `build_college.py` CFB-R |

Challengers per sport: BLEND, MISS, PLATT (definitions in `PREREG.md`). Code is the code at the freeze commit.

## Data path (no automation)
DK lines come only from the owner's own screenshots and captures, transcribed as today. There are no
automated DK or ESPN pulls, no Odds API, and no CFBD/CBBD calls. Outcomes come from nflverse release assets
(NFL) or box scores already obtained by a permitted route. Rows timed only by file time are excluded.

## Rule (unchanged)
Δ = log loss(challenger) − log loss(DK no-vig). Game-clustered bootstrap, 10,000 resamples, seed 20261226,
one-sided p, Holm across the sport's 3 challengers at α = 0.05. **PASS** iff Holm rejects, the upper 95% bound
is < 0, and n ≥ 300.

## When each sport is scored (once)
At the first scoring date on which that sport has ≥ 300 eligible graded rows, or at its stop date, whichever
comes first. Stop dates: NFL after Week 18 finals; CBB 2027-03-15. At a stop date with n < 300 the verdict
is INSUFFICIENT_N.
- **NFL props / NFL game:** Weeks 16–18 captures. NFL game lines reach at most about 3 markets × 48 games,
  so INSUFFICIENT_N is likely unless captures continue into the postseason. Postseason games are not
  eligible: the builders read REG games only.
- **CBB:** the replica needs box scores from a permitted source. If none is available, CBB is NO_DATA rather
  than scored.
- **CFB:** the regular season is over. Bowl lines would need CFBD archive lines or owner captures joined to
  game data, and CFBD calls are barred. Expected NO_DATA / INSUFFICIENT_N. This entry exists so the result
  cannot be chosen later.

Run: `python -m research.line_replay.run forward --rows R_LOCAL.json --sport S --params params_S.json
--prereg research/line_replay/PREREG.md --min-kickoff <freeze commit UTC ISO> --out forward_S.json`.
