# Splits lane: forward-only capture of DraftKings betting splits (PAPER / 0u)

**Status:** capture approved 2026-12-12. Test plan deferred until data exists. Nothing here prices, picks or grades.

- **Source:** DK Network's public, server-rendered betting-splits page (`dknetwork.draftkings.com`), read as HTML. No hidden endpoints.
  - Each game shows Moneyline / Spread / Total.
  - Each side shows DK odds, % of handle and % of bets.
- **Capture:** `dk_splits.py capture`, run by `.github/workflows/dk-splits-capture.yml` three times a day (~9:17, ~14:43, ~18:13 CT) for CBB, NFL and CFB.
  - Original page bytes get a sha256 receipt.
  - Rows carry DK odds, so everything is encrypted with the archive key. The public summary shows counts only.
  - Scheduled workflows run from `main` only, so capture starts when this lands.
- **Checks:**
  - A side that doesn't parse is listed as `SPLITS_SIDE_UNPARSED`, never guessed.
  - Handle and bets pairs that don't sum to 100 are flagged.
  - First live run (2026-12-12 21:51Z, CBB): 4 pages, 32 games, 190 sides, 0 unparsed, 0 flags.
- **Lane question, for the later test plan:** does the frozen model do better when it agrees with the money side (handle % − bets % large)? There is no history, so this can only be tested forward. Expect a modest result: most of that information is usually already in the price.
