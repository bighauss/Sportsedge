# Early-week football capture and reproducible "run it" (PAPER / 0u)

This sets out the owner's workflow from Dec 19 2026. It makes no model change: the runners, the gates and the frozen v5 engine stay as they are.

## Why capture early
Lines posted early in the week move the most before kickoff. They are the cheapest test of whether a model knows anything the market does not. Saturday-morning lines have already absorbed most of the news.

Two caveats:
- An early capture is **not** a validated edge.
- These rows get graded like any other row. No CLV requirement is imposed.

## When to screenshot DK

Capture only from rendered DK pages, never the DK API.

| Sport | First capture | Second capture | Pages |
|---|---|---|---|
| NFL | Tuesday or Wednesday, after the week's lines post | Saturday or Sunday morning | Game lines, 1st Half, and the O/U player-prop tabs: pass, rush, rec yds, receptions, rush+rec |
| CFB (bowls/CFP) | Within a day of the line posting | Game-day morning | Game lines and 1st Half |
| CBB | Morning of the game, as today | — | Unchanged |

Send each set of screenshots with the words "run it". The screenshot time is the capture time of record.

## What a run produces, and how to get the same plays again
Every run is written to a new output directory. The private inputs and outputs go into the owner-only Drive folder `SportsEdge_private_frozen_inputs/run_bundles_<date>/<sport>/`. Each bundle holds:
- `<sport>_<date>_originals.zip`: the screenshots, the parsed boards, and the input snapshots that were read.
- `<sport>_<date>_run_<time>Z*.zip`: one zip per run, with the card, ledger, private frozen inputs and logs.
- `MANIFEST_<sport>_<date>.json`: per-file sha256 and byte size, the git head, the frozen v5 sha, and the exact reproduce command.

Any session, ChatGPT included, can download a bundle and re-run the command in its MANIFEST at that git head, against the bundled `priv/` inputs. The runners use no random seed, so the same inputs at the same commit give the **same rows**. The Dec 19 NFL U1 rerun was byte-identical to the morning run, and the CFB projections matched too. A rerun that refetches live data (CBBD/CFBD) can differ only where the source data changed, and the MANIFEST records the frozen copy that was actually used.

The Drive folder stays owner-only. Do not share it or make it public, and never commit prices to git.

## Forward grading
- **NFL O/U props:** `research/nfl_usage_props/grade_cli.py` grades U1 rows with `models/nfl/runit_prop_grade.grade_two_sided`, which requires nflverse and the ESPN final to agree. It writes the graded rows to a private file and a summary of counts and log-loss (U1 versus DK no-vig, no prices) that can be published.
- **Target:** 300 graded rows across at least 20 games (the U1 forward plan) before any prop can be considered for promotion.
- **CFB QB and opt-out news:** enter it through the CFB runner's `--injuries` file (`models/cfb/injuries/`), with the source and a publication time before kickoff. QB-1 (Dec 19) found that an automated box-score QB flag is not good enough on its own; knowing the actual starter helps.
