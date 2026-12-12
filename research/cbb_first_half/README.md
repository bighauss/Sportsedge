# CBB first half (C1H): build and backtest. PAPER / 0u

- `fit_1h.py`: fits the constants on 2025–26 Torvik pre-game projections joined to ESPN half scores. Inputs stay local; the output is `fit_2025_26.json`.
- `cbb_1h.py`: prices and grades DK 1H spread, total and team-total lines, anchored on DK's own FG main lines.
  - Exploratory mode: no receipt log.
  - Forward mode: a date list plus the comment-receipt log.
  - Only aggregates are written. Raw captures and prices stay local.
- `exploratory_dk_20261205_11.json`: shows no edge (see the prereg).
- `PREREG_cbb_1h.md`: the frozen forward test.
- `test_cbb_1h.py`: a synthetic end-to-end check. It needs `TORVIK_FORWARD_DIR` pointing at `research/torvik_pace_forward` on branch claude/torvik-pace-forward-20261205.

**CFB first half:** 1H spread and total are already priced by the frozen CFB engine (H1_SHARE 0.5, not refitted). DK posted no CFB 1H team totals in the Dec 5–11 captures, so that family is NO_PRICE. A CFB 1H refit would need CFB half scores; that has not started.
